"""Surfacers: wrap particles in one continuous skin of polygons."""
from __future__ import annotations

from abc import ABC, abstractmethod
from functools import lru_cache
from typing import NamedTuple

import numpy as np

from .splatting import NumpySplatter, Splatter


class Surface(NamedTuple):
    points: np.ndarray  # (n, 3)
    quads: np.ndarray  # (m, 4), wound to face outwards
    normals: np.ndarray  # (n, 3), unit length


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
    def build(self, centres: np.ndarray, spacing: float) -> Surface:
        """The surface; it has no points if there is nothing to wrap."""


class SurfaceNets(Surfacer):
    """Finds where a field of soft blobs crosses a threshold.

    Every grid cell that the surface passes through gets one vertex, which
    makes for even quads rather than the slivers of marching cubes.
    """

    REACH = 2.0  # Radius of a blob, in particle spacings.
    THRESHOLD = 0.65  # Gives a lone droplet a radius of 0.7 spacings.
    MAX_CELLS = 30000000

    def __init__(self, detail: float = 1.5, smoothing: int = 2, splatter=None):
        self.detail = detail  # Grid cells per particle spacing.
        self.smoothing = smoothing
        self.splatter = splatter or best_splatter()

    def build(self, centres, spacing):
        if not len(centres):
            return Surface(np.empty((0, 3)), np.empty((0, 4), int), np.empty((0, 3)))
        centres = np.asarray(centres, dtype=float)
        low, extent = centres.min(axis=0), np.ptp(centres, axis=0)
        cell = spacing / self.detail
        while True:
            border = self.REACH * spacing / cell + 2.0
            shape = np.ceil(extent / cell + 2.0 * border).astype(np.int64) + 1
            if shape.astype(float).prod() <= self.MAX_CELLS:
                break
            cell *= 1.2  # Fluid that is spread out wide gets a coarser surface.
        origin = low - border * cell
        local, reach = (centres - origin) / cell, self.REACH * spacing / cell
        crowding = self.splatter.splat(local, np.ones(len(local)), reach, shape)
        # Crowded particles count for less. Otherwise the surface of a large
        # body would bulge out through the walls of its container.
        nearest = np.rint(local).astype(np.int64)
        weights = 1.0 / np.maximum(crowding[tuple(nearest.T)], 1.0)
        field = self.splatter.splat(local, weights, reach, shape)
        points, quads = self._extract(field - self.THRESHOLD)
        for _ in range(self.smoothing):
            points = self._relax(points, quads)
        points = points * cell + origin
        return Surface(points, quads, self._normals(points, quads))

    @staticmethod
    def _extract(field):
        inside = field > 0.0
        # Count the inside corners of every cell.
        corners = inside.astype(np.int8)
        for axis in range(3):
            size = corners.shape[axis]
            corners = corners.take(range(size - 1), axis) + corners.take(
                range(1, size), axis
            )
        cells = np.argwhere((corners > 0) & (corners < 8))
        ids = np.full(corners.shape, -1, dtype=np.int64)
        ids[tuple(cells.T)] = np.arange(len(cells))

        # A cell's vertex is the average of the crossings on its twelve edges.
        total, count = np.zeros((len(cells), 3)), np.zeros(len(cells))
        for axis in range(3):
            others = [a for a in range(3) if a != axis]
            for corner in ((0, 0), (0, 1), (1, 0), (1, 1)):
                start = cells.copy()
                start[:, others] += corner
                end = start.copy()
                end[:, axis] += 1
                a, b = field[tuple(start.T)], field[tuple(end.T)]
                crossed = np.flatnonzero((a > 0.0) != (b > 0.0))
                position = start[crossed].astype(float)
                position[:, axis] += a[crossed] / (a[crossed] - b[crossed])
                total[crossed] += position
                count[crossed] += 1
        points = total / count[:, None]

        # Every grid edge that is crossed joins the four cells around it.
        quads = []
        for axis in range(3):
            u, v = (axis + 1) % 3, (axis + 2) % 3
            size = inside.shape[axis]
            first = inside.take(range(size - 1), axis)
            edges = np.argwhere(first != inside.take(range(1, size), axis))
            around = []
            for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                neighbour = edges.copy()
                neighbour[:, u] -= du
                neighbour[:, v] -= dv
                around.append(ids[tuple(neighbour.T)])
            quad = np.column_stack(around)
            leaving = inside[tuple(edges.T)]  # The far side of the edge is outside.
            quad[~leaving] = quad[~leaving][:, ::-1]
            quads.append(quad)
        return points, np.concatenate(quads)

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
