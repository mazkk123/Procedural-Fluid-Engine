"""Splatters: turn particles into a smooth field sampled on small grids."""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class Splatter(ABC):
    """Adds soft blobs to a stack of equally large cubic grids, or bricks."""

    @abstractmethod
    def splat(
        self,
        starts: np.ndarray,
        centres: np.ndarray,
        weights: np.ndarray,
        reach: float,
        side: int,
    ) -> np.ndarray:
        """Fields of shape (bricks, side, side, side).

        Brick ``b`` gets the blobs from ``starts[b]`` up to ``starts[b + 1]``.
        Their centres are in grid cells from its first corner, and ``weights``
        are their values there. Parts of a blob outside the brick are left out.
        """


class NumpySplatter(Splatter):
    def splat(self, starts, centres, weights, reach, side):
        bricks = len(starts) - 1
        field = np.zeros(bricks * side**3)
        brick = np.repeat(np.arange(bricks), np.diff(starts))
        nearest = np.floor(centres).astype(np.int64)
        within = centres - nearest
        steps = np.arange(-int(reach), int(reach) + 2)
        # Narrow down one axis at a time, so that far less is left for the last.
        for x in steps:
            a = nearest[:, 0] + x
            left = 1.0 - (within[:, 0] - x) ** 2 / reach**2
            rows = np.flatnonzero((left > 0.0) & (a >= 0) & (a < side))
            keys, values = [], []
            for y in steps:
                b = nearest[rows, 1] + y
                less = left[rows] - (within[rows, 1] - y) ** 2 / reach**2
                kept = np.flatnonzero((less > 0.0) & (b >= 0) & (b < side))
                row, less = rows[kept], less[kept]
                column = ((brick[row] * side + a[row]) * side + b[kept]) * side
                depth, height = nearest[row, 2], within[row, 2]
                for z in steps:
                    c = depth + z
                    falloff = less - (height - z) ** 2 / reach**2
                    near = np.flatnonzero((falloff > 0.0) & (c >= 0) & (c < side))
                    keys.append(column[near] + c[near])
                    values.append(weights[row[near]] * falloff[near] ** 3)
            keys, values = np.concatenate(keys), np.concatenate(values)
            field += np.bincount(keys, values, len(field))
        return field.reshape(bricks, side, side, side)
