"""Cell layouts: compiled ways to find which particles are near each other.

Space is divided into cubes as wide as the interaction radius, so a particle
only has to look at its own cell and the 26 around it. Both layouts give the
same answer and differ in how they look a cell up.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import NamedTuple

import numba
import numpy as np

# Built into Numba. The alternative, TBB, can clash with Maya's own copy.
numba.config.THREADING_LAYER = "workqueue"


class CellTable(NamedTuple):
    """Particles grouped by cell."""

    order: np.ndarray  # particle indices, sorted by cell
    cell_of: np.ndarray  # occupied cell of each sorted particle
    # For each occupied cell, nine (start, stop) ranges of sorted particles,
    # which together cover the cell and its neighbours. Shape (cells, 9, 2).
    ranges: np.ndarray


class CellLayout(ABC):
    """Groups particles into cells of a given size."""

    def build(self, positions: np.ndarray, size: float) -> CellTable:
        return CellTable(*self._build(positions, float(size)))

    @abstractmethod
    def _build(self, positions, size):
        """The three arrays of a ``CellTable``."""


class DenseGrid(CellLayout):
    """A list of every cell in the bounding box, empty ones included.

    Fastest while the fluid is compact. Memory grows with the space it covers.
    """

    def _build(self, positions, size):
        return _build_dense(positions, size)


class HashGrid(CellLayout):
    """A hash table of the occupied cells only.

    Memory depends on the number of particles and not on how far they spread.
    """

    def _build(self, positions, size):
        order, cell_of, *table = _sort_hashed(positions, size)
        # Call parallel functions from Python only. Older versions of Numba do
        # not start their threads, and crash, if a compiled function that was
        # loaded from the cache is the first to call one.
        return order, cell_of, _hashed_ranges(*table)


class AutomaticLayout(CellLayout):
    """Uses a dense grid until the fluid is spread too thinly for it."""

    # Above this many cells per particle, going through the empty cells takes
    # longer than hashing the occupied ones.
    CELLS_PER_PARTICLE = 30
    ALWAYS_DENSE = 200000

    def __init__(self):
        self.dense, self.hashed = DenseGrid(), HashGrid()

    def choose(self, positions, size) -> CellLayout:
        # Floats, because the count can be too large for an integer.
        cells = np.prod(np.floor(np.ptp(positions, axis=0) / size) + 1.0)
        limit = max(self.ALWAYS_DENSE, self.CELLS_PER_PARTICLE * len(positions))
        return self.dense if cells <= limit else self.hashed

    def _build(self, positions, size):
        return self.choose(positions, size)._build(positions, size)


@numba.njit(cache=True)
def _lowest(positions):
    low = positions[0].copy()
    for i in range(len(positions)):
        for axis in range(3):
            low[axis] = min(low[axis], positions[i, axis])
    return low


@numba.njit(cache=True)
def _build_dense(positions, size):
    count, low = len(positions), _lowest(positions)
    shape = np.ones(3, np.int64)
    cells = np.empty((count, 3), np.int64)
    for i in range(count):
        for axis in range(3):
            cells[i, axis] = int((positions[i, axis] - low[axis]) / size)
            shape[axis] = max(shape[axis], cells[i, axis] + 1)

    keys = np.empty(count, np.int64)
    starts = np.zeros(shape[0] * shape[1] * shape[2] + 1, np.int64)
    for i in range(count):
        keys[i] = (cells[i, 0] * shape[1] + cells[i, 1]) * shape[2] + cells[i, 2]
        starts[keys[i] + 1] += 1
    occupied = 0
    for key in range(1, len(starts)):
        occupied += starts[key] > 0
        starts[key] += starts[key - 1]

    slots = starts[:-1].copy()
    order = np.empty(count, np.int64)
    for i in range(count):
        order[slots[keys[i]]] = i
        slots[keys[i]] += 1

    cell_of = np.empty(count, np.int64)
    ranges = np.zeros((occupied, 9, 2), np.int32)
    cell = -1
    for sorted_index in range(count):
        i = order[sorted_index]
        if sorted_index == starts[keys[i]]:  # The first particle of a new cell.
            cell += 1
            x, y, z = cells[i]
            first, last = max(z - 1, 0), min(z + 2, shape[2])
            for column in range(9):
                nx, ny = x + column // 3 - 1, y + column % 3 - 1
                if 0 <= nx < shape[0] and 0 <= ny < shape[1]:
                    base = (nx * shape[1] + ny) * shape[2]
                    ranges[cell, column, 0] = starts[base + first]
                    ranges[cell, column, 1] = starts[base + last]
        cell_of[sorted_index] = cell
    return order, cell_of, ranges


# A cell's three coordinates are packed into one integer, 21 bits for each.
# Cells are numbered from 2, so that even their neighbours never have code 0,
# which marks a free slot, and stop early enough for these not to wrap around.
_FIRST = 2.0
_LAST = (1 << 21) - 2


@numba.njit(inline="always")
def _pack(x, y, z):
    return (x << 42) | (y << 21) | z


@numba.njit(inline="always")
def _slot(code, table_codes):
    """Where a cell is in the table, or the free slot where it belongs."""
    mask = len(table_codes) - 1
    # Unsigned, because Numba assumes that signed numbers never overflow.
    mixed = np.uint64(code ^ (code >> 31)) * np.uint64(0x1B873593CC9E2D51)
    slot = np.int64(mixed >> np.uint64(29)) & mask
    # Another cell may have taken the slot, in which case the next is tried.
    while table_codes[slot] != 0 and table_codes[slot] != code:
        slot = (slot + 1) & mask
    return slot


@numba.njit(cache=True)
def _sort_hashed(positions, size):
    count, low = len(positions), _lowest(positions)
    table_size = 16
    while table_size < 2 * count:
        table_size *= 2
    table_codes = np.zeros(table_size, np.int64)
    table_cells = np.empty(table_size, np.int64)

    # Number the cells in the order in which they are met.
    found = np.empty(count, np.int64)
    codes = np.empty(count, np.int64)
    sizes = np.zeros(count, np.int64)
    occupied = 0
    for i in range(count):
        # Cells too far out to number share the last one. Particles that are
        # close together stay in neighbouring cells, so none are missed.
        x = int(min((positions[i, 0] - low[0]) / size + _FIRST, _LAST))
        y = int(min((positions[i, 1] - low[1]) / size + _FIRST, _LAST))
        z = int(min((positions[i, 2] - low[2]) / size + _FIRST, _LAST))
        code = _pack(x, y, z)
        slot = _slot(code, table_codes)
        if table_codes[slot] == 0:
            table_codes[slot] = code
            table_cells[slot] = occupied
            codes[occupied] = code
            occupied += 1
        found[i] = table_cells[slot]
        sizes[found[i]] += 1

    # Sort the cells, which puts cells that differ only in z side by side.
    ranking = np.argsort(codes[:occupied])
    rank = np.empty(occupied, np.int64)
    starts = np.zeros(occupied + 1, np.int64)
    for cell in range(occupied):
        rank[ranking[cell]] = cell
        starts[cell + 1] = starts[cell] + sizes[ranking[cell]]

    slots = starts[:-1].copy()
    order, cell_of = np.empty(count, np.int64), np.empty(count, np.int64)
    for i in range(count):
        cell = rank[found[i]]
        order[slots[cell]] = i
        cell_of[slots[cell]] = cell
        slots[cell] += 1

    return order, cell_of, codes[ranking], rank, starts, table_codes, table_cells


@numba.njit(parallel=True, cache=True)
def _hashed_ranges(codes, rank, starts, table_codes, table_cells):
    ranges = np.zeros((len(codes), 9, 2), np.int32)
    for cell in numba.prange(len(codes)):
        for column in range(9):
            middle = codes[cell] + _pack(column // 3 - 1, 0, 0)
            middle += (column % 3 - 1) << 21
            start, stop = 0, 0
            for code in range(middle - 1, middle + 2):
                slot = _slot(code, table_codes)
                if table_codes[slot] == code:
                    neighbour = rank[table_cells[slot]]
                    if stop == 0:
                        start = starts[neighbour]
                    stop = starts[neighbour + 1]
            ranges[cell, column, 0], ranges[cell, column, 1] = start, stop
    return ranges
