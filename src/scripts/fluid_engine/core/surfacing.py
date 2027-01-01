"""Surfacers: wrap particles in one continuous skin of polygons."""
from __future__ import annotations

from abc import ABC, abstractmethod
from functools import lru_cache
from typing import NamedTuple, Optional

import numpy as np

from .splatting import NumpySplatter, Splatter


class Surface(NamedTuple):
    points: np.ndarray  # (n, 3)
    quads: np.ndarray  # (m, 4), wound to face outwards
    normals: np.ndarray  # (n, 3), unit length
    tints: Optional[np.ndarray] = None  # (n,), if the particles have any


@lru_cache(maxsize=1)
def best_splatter() -> Splatter:
    """The compiled splatter if Numba works in this Python."""
    try:
        from .turbo import TurboSplatter
    except Exception:  # A mismatched Numba can fail in many ways.
        return NumpySplatter()
    return TurboSplatter()


class Surfacer(ABC):
    """Builds a surface around particles that are ``spacing`` apart."""

    @abstractmethod
    def build(
        self, centres: np.ndarray, spacing: float, tints: np.ndarray = None
    ) -> Surface:
        """The surface; it has no points if there is nothing to wrap.

        Each point gets the average of the ``tints`` of the particles near it.
        """


class _Bricks:
    """The parts of an endless grid that are within reach of a particle.

    The grid is cut into cubes of ``size`` cells. Only those near a particle exist,
    so the work depends on the amount of fluid and not on how far it spreads.
    Cubes include the first grid points of the next ones, so that each can be
    worked on by itself.
    """

    BATCH = 500000  # Cells that are worked on, and in memory, at a time.
    CROWDED = 50  # Particles per brick.

    def __init__(self, centres: np.ndarray, reach: float, size: int):
        """``centres`` are in grid cells, and further than ``reach`` from 0."""
        self.centres, self.reach, self.size = centres, reach, size
        first = (np.ceil(centres - reach).astype(np.int64) - 1) // self.size
        last = np.floor(centres + reach).astype(np.int64) // self.size
        codes, owners = [], []
        for step in np.ndindex(*((last - first).max(axis=0) + 1)):
            brick = first + step
            reached = np.flatnonzero((brick <= last).all(axis=1))
            codes.append(pack(brick[reached]))
            owners.append(reached)
        codes = np.concatenate(codes)
        order = np.argsort(codes, kind="stable")
        codes = codes[order]
        # Particles by brick. One can be in several, as blobs overlap the edges.
        self.particles = np.concatenate(owners)[order]
        begins = np.flatnonzero(np.append(True, codes[1:] != codes[:-1]))
        self.corners = unpack(codes[begins]) * self.size
        self.starts = np.append(begins, len(codes))

    @classmethod
    def fitting(cls, centres, reach) -> "_Bricks":
        """Large bricks overlap less, but are mostly empty around droplets."""
        bricks = cls(centres, reach, 16)
        if len(bricks.particles) < cls.CROWDED * len(bricks.corners):
            bricks = cls(centres, reach, 8)
        return bricks

    def batches(self):
        """Yield corners, starts, particles and their centres in the brick."""
        count = max(self.BATCH // self.size**3, 1)
        for begin in range(0, len(self.corners), count):
            corners = self.corners[begin : begin + count]
            starts = self.starts[begin : begin + len(corners) + 1]
            particles = self.particles[starts[0] : starts[-1]]
            home = np.repeat(corners, np.diff(starts), axis=0)
            yield corners, starts - starts[0], particles, (
                self.centres[particles] - home
            )


# Three grid coordinates fit in one integer, with 21 bits for each.
_BITS = 21


def pack(cells: np.ndarray) -> np.ndarray:
    return (cells[:, 0] << 2 * _BITS) | (cells[:, 1] << _BITS) | cells[:, 2]


def unpack(codes: np.ndarray) -> np.ndarray:
    mask = (1 << _BITS) - 1
    return np.column_stack(
        [codes >> 2 * _BITS, (codes >> _BITS) & mask, codes & mask]
    )


class SurfaceNets(Surfacer):
    """Finds where a field of soft blobs crosses a threshold.

    Every grid cell that the surface passes through gets one vertex, which
    makes for even quads rather than the slivers of marching cubes.
    """

    REACH = 2.0  # Radius of a blob, in particle spacings.
    THRESHOLD = 0.65  # Gives a lone droplet a radius of 0.7 spacings.
    MAX_WIDTH = 2000000  # In cells. Strays further out are left out.

    def __init__(self, detail: float = 1.5, smoothing: int = 2, splatter=None):
        self.detail = detail  # Grid cells per particle spacing.
        self.smoothing = smoothing
        self.splatter = splatter or best_splatter()

    def build(self, centres, spacing, tints=None):
        centres = np.asarray(centres, dtype=float)
        cell = spacing / self.detail
        if len(centres):
            away = np.abs(centres - np.median(centres, axis=0)).max(axis=1)
            near = away < 0.5 * self.MAX_WIDTH * cell
            centres = centres[near]
            tints = None if tints is None else np.asarray(tints, dtype=float)[near]
        if not len(centres):
            return Surface(np.empty((0, 3)), np.empty((0, 4), int), np.empty((0, 3)))
        reach = self.REACH * self.detail
        border = reach + 2.0
        origin = centres.min(axis=0) - border * cell
        bricks = _Bricks.fitting((centres - origin) / cell, reach)
        points, quads, tints = self._extract(bricks, self._weights(bricks), tints)
        for _ in range(self.smoothing):
            points = self._relax(points, quads)
        points = points * cell + origin
        return Surface(points, quads, self._normals(points, quads), tints)

    def _weights(self, bricks):
        """Crowded particles count for less. Otherwise the surface of a large
        body would bulge out through the walls of its container."""
        crowding = np.ones(len(bricks.centres))
        for _, starts, particles, local in bricks.batches():
            ones = np.ones(len(local))
            field = self.splatter.splat(
                starts, local, ones, bricks.reach, bricks.size + 1
            )
            nearest = np.rint(local).astype(np.int64)
            # The nearest grid point belongs to just one of the bricks.
            own = ((nearest >= 0) & (nearest < bricks.size)).all(axis=1)
            brick = np.repeat(np.arange(len(field)), np.diff(starts))
            index = (brick[own],) + tuple(nearest[own].T)
            crowding[particles[own]] = field[index]
        return 1.0 / np.maximum(crowding, 1.0)

    def _extract(self, bricks, weights, tints):
        points, codes, quads, missing, averages = [], [], [], [], []
        vertices = faces = 0
        for corners, starts, particles, local in bricks.batches():
            field = self.splatter.splat(
                starts, local, weights[particles], bricks.reach, bricks.size + 1
            )
            inside = field > self.THRESHOLD
            cells, positions = self._vertices(field - self.THRESHOLD, inside)
            if tints is not None:
                tinted = self.splatter.splat(
                    starts,
                    local,
                    weights[particles] * tints[particles],
                    bricks.reach,
                    bricks.size + 1,
                )
                averages.append(self._corners(tinted, cells) / self._corners(field, cells))
            ids = np.full((len(field),) + (bricks.size,) * 3, -1, dtype=np.int64)
            ids[tuple(cells.T)] = np.arange(len(cells)) + vertices
            corner = corners[cells[:, 0]]
            points.append(positions + corner)
            codes.append(pack(cells[:, 1:] + corner))
            vertices += len(cells)

            quad, face, side, outside = self._faces(inside, ids)
            quads.append(quad)
            code = pack(outside[:, 1:] + corners[outside[:, 0]])
            missing.append((face + faces, side, code))
            faces += len(quad)

        points, quads = np.concatenate(points), np.concatenate(quads)
        # Join the bricks: look up the vertices that belong to another one.
        codes = np.concatenate(codes)
        order = np.argsort(codes)
        face, side, code = (np.concatenate(parts) for parts in zip(*missing))
        if len(code):
            quads[face, side] = order[np.searchsorted(codes, code, sorter=order)]
        return points, quads, np.concatenate(averages) if averages else None

    @staticmethod
    def _corners(field, cells):
        """Sum of the field at the eight corners of each cell."""
        brick, x, y, z = cells.T
        return sum(field[brick, x + i, y + j, z + k] for i, j, k in np.ndindex(2, 2, 2))

    @staticmethod
    def _vertices(field, inside):
        """Cells with a vertex, as (brick, x, y, z), and where in the brick."""
        # Count the inside corners of every cell.
        corners = inside.astype(np.int8)
        for axis in (1, 2, 3):
            size = corners.shape[axis]
            corners = corners.take(range(size - 1), axis) + corners.take(
                range(1, size), axis
            )
        cells = np.argwhere((corners > 0) & (corners < 8))

        # A cell's vertex is the average of the crossings on its twelve edges.
        total, count = np.zeros((len(cells), 3)), np.zeros(len(cells))
        for axis in (1, 2, 3):
            others = [a for a in (1, 2, 3) if a != axis]
            for corner in ((0, 0), (0, 1), (1, 0), (1, 1)):
                start = cells.copy()
                start[:, others] += corner
                end = start.copy()
                end[:, axis] += 1
                a, b = field[tuple(start.T)], field[tuple(end.T)]
                crossed = np.flatnonzero((a > 0.0) != (b > 0.0))
                position = start[crossed, 1:].astype(float)
                position[:, axis - 1] += a[crossed] / (a[crossed] - b[crossed])
                total[crossed] += position
                count[crossed] += 1
        return cells, total / count[:, None]

    @staticmethod
    def _faces(inside, ids):
        """Quads, and the corners of them that are in a neighbouring brick.

        These are given as face, side of the face, and (brick, x, y, z).
        """
        quads, faces, sides, cells = [], [], [], []
        size, before = ids.shape[1], 0
        # Every grid edge that is crossed joins the four cells around it.
        for axis in (1, 2, 3):
            u, v = axis % 3 + 1, (axis + 1) % 3 + 1
            near = inside[:, :size, :size, :size]
            far = inside.take(range(1, size + 1), axis)
            for other in (u, v):
                far = far.take(range(size), other)
            edges = np.argwhere(near != far)
            leaving = near[tuple(edges.T)]  # The far side of the edge is outside.
            quad = np.empty((len(edges), 4), dtype=np.int64)
            for side, (du, dv) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
                cell = edges.copy()
                cell[:, u] -= du
                cell[:, v] -= dv
                # Reversed for the other direction, so that it faces outwards.
                place = np.where(leaving, side, 3 - side)
                # Index -1 reads something meaningless, which is replaced later.
                quad[np.arange(len(edges)), place] = ids[tuple(cell.T)]
                elsewhere = np.flatnonzero((cell[:, u] < 0) | (cell[:, v] < 0))
                faces.append(elsewhere + before)
                sides.append(place[elsewhere])
                cells.append(cell[elsewhere])
            quads.append(quad)
            before += len(quad)
        return tuple(np.concatenate(parts) for parts in (quads, faces, sides, cells))

    @staticmethod
    def _relax(points, quads):
        """Move every vertex halfway to the average of its neighbours."""
        count = len(points)
        start = np.concatenate([quads[:, i] for i in range(4)] * 2)
        end = np.concatenate(
            [quads[:, (i + 1) % 4] for i in range(4)]
            + [quads[:, (i - 1) % 4] for i in range(4)]
        )
        links = np.maximum(np.bincount(start, minlength=count), 1)
        result = np.empty_like(points)
        for axis in range(3):
            total = np.bincount(start, points[end, axis], count)
            result[:, axis] = 0.5 * points[:, axis] + 0.5 * total / links
        return result

    @staticmethod
    def _normals(points, quads):
        a, b, c, d = (points[quads[:, i]] for i in range(4))
        faces = np.cross(c - a, d - b)  # Length is proportional to the area.
        normals = np.empty_like(points)
        for axis in range(3):
            normals[:, axis] = sum(
                np.bincount(quads[:, i], faces[:, axis], len(points)) for i in range(4)
            )
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        return normals / np.maximum(lengths, 1e-12)
