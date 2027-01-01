"""A single liquid surface wrapped around the particles. Needs only NumPy."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import NamedTuple

import numpy as np


class SurfaceMesh(NamedTuple):
    points: np.ndarray  # (v, 3)
    quads: np.ndarray  # (f, 4) vertex indices, anticlockwise from outside
    normals: np.ndarray  # (v, 3) unit length, pointing out of the fluid


class Surface(ABC):
    """Turns particle centres into one closed mesh."""

    @abstractmethod
    def mesh(
        self, centres: np.ndarray, radius: float, smoothing: float, detail: float
    ) -> SurfaceMesh:
        """Wrap particles of ``radius``. The number of vertices varies.

        More ``smoothing`` hides the individual particles, and more ``detail``
        uses smaller faces.
        """


class SmoothSurface(Surface):
    """The distance to the average position of nearby particles (Zhu and
    Bridson 2005), sampled on a grid and meshed with surface nets.

    Unlike a plain density threshold, this keeps single drops visible.
    """

    # Reach of the averaging at a smoothing of 1, in particle radii. A lone
    # particle then becomes a ball of its own radius, and a large body of
    # fluid ends where its volume does.
    REACH = 1.25
    # Mean distance from a flat surface to the fluid behind it, in reaches.
    OFFSET = (2.0 / np.pi) ** 0.5
    # Cells per reach at a detail of 1.
    CELLS = 1.25
    # Far flung drops must not use up the memory, so the grid gets coarser
    # rather than larger than this.
    MAX_CELLS = 8000000

    def mesh(self, centres, radius, smoothing, detail):
        centres = np.asarray(centres, dtype=float)
        if radius <= 0.0 or not len(centres):
            return _EMPTY
        reach = self.REACH * radius * max(smoothing, 0.1)
        cell = reach / (self.CELLS * max(detail, 0.1))
        low, size = centres.min(axis=0), np.ptp(centres, axis=0)
        margin = 3.0 * reach
        while True:
            # Two more cells so that the surface never touches the border.
            pad = margin + 2.0 * cell
            shape = np.ceil((size + 2.0 * pad) / cell).astype(int) + 1
            if np.prod(shape.astype(float)) <= self.MAX_CELLS:
                break
            cell *= 1.1
        # Keep grid points at fixed places in space, so that the surface of
        # fluid at rest does not shimmer when a drop moves the bounds.
        origin = np.floor((low - pad) / cell)
        shape += 1

        places = centres / cell - origin
        field = self._distance(places, tuple(shape), reach / cell)
        points, quads = surface_nets(field)
        if not len(quads):
            return _EMPTY
        normals = vertex_normals(points, quads)
        return SurfaceMesh((points + origin) * cell, quads, normals)

    def _distance(self, places, shape, reach):
        """Signed distance to the surface at every grid point, in cells."""
        corner = np.floor(places).astype(np.int64)
        part = places - corner
        strides = np.array([shape[1] * shape[2], shape[2], 1])
        base = corner @ strides
        offsets = np.array(list(np.ndindex(2, 2, 2)))
        index = (base[:, None] + offsets @ strides).ravel()
        shares = np.prod(
            np.where(offsets, part[:, None], 1.0 - part[:, None]), axis=2
        )
        # Sharing each particle between eight points already blurs a little.
        width = max(reach**2 - 1.0 / 6.0, 0.05) ** 0.5

        def spread(amount):
            """Share a value per particle with the grid points nearby."""
            total = np.bincount(
                index, (shares * amount[:, None]).ravel(), int(np.prod(shape))
            )
            return _blur(total.reshape(shape).astype(np.float32), width)

        weight = spread(np.ones(len(places)))
        near = weight > 1e-5
        weight = np.where(near, weight, 1.0)
        squared = np.zeros(shape, dtype=np.float32)
        for axis in range(3):
            line = np.arange(shape[axis], dtype=np.float32)
            line = line.reshape([-1 if a == axis else 1 for a in range(3)])
            squared += (spread(places[:, axis]) / weight - line) ** 2
        return np.where(near, np.sqrt(squared), 4.0 * reach) - self.OFFSET * reach


_EMPTY = SurfaceMesh(np.zeros((0, 3)), np.zeros((0, 4), dtype=int), np.zeros((0, 3)))


def _blur(field: np.ndarray, width: float) -> np.ndarray:
    """Gaussian blur along every axis, treating the outside as empty."""
    size = int(np.ceil(3.0 * width))
    kernel = np.exp(-0.5 * (np.arange(size + 1) / width) ** 2)
    kernel /= kernel[0] + 2.0 * kernel[1:].sum()
    for axis in range(3):
        source = np.moveaxis(field, axis, 0)
        result = source * np.float32(kernel[0])
        for step in range(1, min(size, len(source) - 1) + 1):
            scale = np.float32(kernel[step])
            result[step:] += scale * source[:-step]
            result[:-step] += scale * source[step:]
        field = np.moveaxis(result, 0, axis)
    return field


def surface_nets(field: np.ndarray):
    """Mesh the zero level of ``field``, which is negative inside.

    Each cell that the surface passes through gets one vertex, in the middle of
    the places where its edges are crossed. Returns points in grid units and
    quads. The border of the grid must be outside.
    """
    inside = field < 0.0
    shape = np.array(field.shape) - 1
    corners = np.array(list(np.ndindex(2, 2, 2)))
    count = np.zeros(shape, dtype=np.int8)
    for x, y, z in corners:
        count += inside[x : x + shape[0], y : y + shape[1], z : z + shape[2]]
    cells = np.argwhere((count > 0) & (count < 8))
    if not len(cells):
        return np.zeros((0, 3)), np.zeros((0, 4), dtype=int)

    values = np.stack([field[tuple((cells + c).T)] for c in corners], axis=1)
    points, crossings = np.zeros((len(cells), 3)), np.zeros(len(cells))
    for a, b in ((a, b) for a in range(8) for b in (a | 1, a | 2, a | 4) if b > a):
        start, end = values[:, a], values[:, b]
        crossed = np.flatnonzero((start < 0.0) != (end < 0.0))
        share = start[crossed] / (start[crossed] - end[crossed])
        points[crossed] += corners[a] + share[:, None] * (corners[b] - corners[a])
        crossings[crossed] += 1
    points = points / crossings[:, None] + cells

    number = np.zeros(shape, dtype=np.int32)
    number[tuple(cells.T)] = np.arange(len(cells))
    quads = []
    for axis in range(3):
        # Every crossed grid edge becomes a quad between the cells around it.
        ahead = np.moveaxis(inside, axis, 0)
        change = ahead[:-1].astype(np.int8) - ahead[1:]
        edges = np.argwhere(np.moveaxis(change, 0, axis))
        leaving = np.moveaxis(change, 0, axis)[tuple(edges.T)] > 0
        u, v = np.eye(3, dtype=int)[[(axis + 1) % 3, (axis + 2) % 3]]
        around = [edges - u - v, edges - v, edges, edges - u]
        quad = np.stack([number[tuple(c.T)] for c in around], axis=1)
        quads.append(np.where(leaving[:, None], quad, quad[:, ::-1]))
    return points, np.concatenate(quads)


def vertex_normals(points: np.ndarray, quads: np.ndarray) -> np.ndarray:
    """Unit normals, averaged over the faces around each vertex."""
    a, b, c, d = (points[quads[:, i]] for i in range(4))
    faces = np.cross(c - a, d - b)
    normals = np.empty_like(points)
    for axis in range(3):
        normals[:, axis] = np.bincount(
            quads.ravel(), np.repeat(faces[:, axis], 4), len(points)
        )
    length = np.linalg.norm(normals, axis=1)
    return normals / np.maximum(length, 1e-12)[:, None]
