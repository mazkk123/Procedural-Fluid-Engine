"""Neighbour searches: which particles are close enough to interact."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


@dataclass
class NeighbourPairs:
    """Interacting particles, each unordered pair listed once.

    ``direction`` is the unit vector pointing from ``second`` to ``first``.
    """

    first: np.ndarray
    second: np.ndarray
    direction: np.ndarray
    distance: np.ndarray

    def __len__(self) -> int:
        return len(self.first)


class NeighbourSearch(ABC):
    """Finds every pair of particles closer than ``radius``."""

    def __init__(self, radius: float):
        self.radius = float(radius)

    def find(self, positions: np.ndarray) -> NeighbourPairs:
        first, second = self._candidates(positions)
        offset = positions[first] - positions[second]
        squared = np.einsum("ij,ij->i", offset, offset)
        near = np.flatnonzero(squared < self.radius**2)
        distance = np.sqrt(squared[near])
        # Coincident particles get a zero direction rather than a division by zero.
        direction = offset[near] / np.maximum(distance, 1e-9)[:, None]
        return NeighbourPairs(first[near], second[near], direction, distance)

    @abstractmethod
    def _candidates(self, positions: np.ndarray):
        """Index arrays (first, second) covering at least every close pair once."""


class BruteForceSearch(NeighbourSearch):
    """Compares everything with everything. A reference for testing."""

    def _candidates(self, positions):
        return np.triu_indices(len(positions), k=1)


class GridSearch(NeighbourSearch):
    """Sorts particles into cells of size ``radius`` and only looks next door.

    Cost grows linearly with the particle count, not with its square.
    """

    # Neighbouring (x, y) columns still to visit; the opposite ones are
    # covered when the other particle of the pair is the first one.
    _COLUMNS = ((0, 1), (1, -1), (1, 0), (1, 1))

    def _candidates(self, positions):
        cells = np.floor((positions - positions.min(axis=0)) / self.radius)
        cells = cells.astype(np.int64) + 1
        # A border cell on every side stops keys wrapping into the next row.
        _, rows, layers = cells.max(axis=0) + 2
        keys = (cells[:, 0] * rows + cells[:, 1]) * layers + cells[:, 2]
        order = np.argsort(keys, kind="stable")
        keys = keys[order]
        index = np.arange(len(keys))

        # Cells along z have consecutive keys, so three cells are one range.
        starts = [index + 1]
        stops = [np.searchsorted(keys, keys + 1, side="right")]
        for dx, dy in self._COLUMNS:
            column = keys + (dx * rows + dy) * layers
            starts.append(np.searchsorted(keys, column - 1, side="left"))
            stops.append(np.searchsorted(keys, column + 1, side="right"))

        start = np.concatenate(starts)
        count = np.concatenate(stops) - start
        first = np.repeat(np.tile(index, len(starts)), count)
        range_offset = np.repeat(start - (np.cumsum(count) - count), count)
        second = np.arange(len(first)) + range_offset
        return order[first], order[second]
