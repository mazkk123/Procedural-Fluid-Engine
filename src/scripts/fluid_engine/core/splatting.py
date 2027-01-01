"""Splatters: turn particles into a smooth field sampled on a grid."""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class Splatter(ABC):
    """Adds a soft blob to a grid for every particle."""

    @abstractmethod
    def splat(
        self, centres: np.ndarray, weights: np.ndarray, reach: float, shape
    ) -> np.ndarray:
        """Field of the given shape. Units are grid cells, and every blob of
        radius ``reach`` must lie completely inside the grid. ``weights`` are
        the values at the blobs' centres."""


class NumpySplatter(Splatter):
    def splat(self, centres, weights, reach, shape):
        field = np.zeros(int(np.prod(shape)))
        nearest = np.floor(centres).astype(np.int64)
        within = centres - nearest
        steps = np.arange(-int(reach), int(reach) + 2)
        for x in steps:
            for y in steps:
                for z in steps:
                    offset = within - (x, y, z)
                    falloff = 1.0 - (offset * offset).sum(axis=1) / reach**2
                    near = np.flatnonzero(falloff > 0.0)
                    if not len(near):
                        continue
                    cell = nearest[near] + (x, y, z)
                    key = (cell[:, 0] * shape[1] + cell[:, 1]) * shape[2] + cell[:, 2]
                    value = weights[near] * falloff[near] ** 3
                    field += np.bincount(key, value, len(field))
        return field.reshape(shape)
