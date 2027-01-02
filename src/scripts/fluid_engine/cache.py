"""Particle caches: one array of shape (frames, particles, 3 or 4) in a .npy file.

The columns are x, y and z and, if there are several liquids, the tint. Particles
that have not been poured yet are filled with NaN.

The file is memory mapped, so only the frames being looked at use memory.
"""
from __future__ import annotations

import os

import numpy as np


def cache_size(frames: int, particles: int, tinted: bool = False) -> int:
    """Size in bytes of a cache on disk."""
    return frames * particles * (4 if tinted else 3) * np.dtype(np.float32).itemsize


class CacheWriter:
    """Creates a cache and fills it one frame at a time."""

    def __init__(self, path: str, frames: int, particles: int, tinted=False):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.path = path
        self._data = np.lib.format.open_memmap(
            path, mode="w+", dtype=np.float32, shape=(frames, particles, 4 if tinted else 3)
        )

    def write(self, index: int, positions, rows=slice(None), tints=None) -> None:
        """Store a frame. ``rows`` says which of the particles are given."""
        frame = np.full(self._data.shape[1:], np.nan, dtype=np.float32)
        frame[rows, :3] = positions
        if frame.shape[1] > 3:
            frame[rows, 3] = tints
        self._data[index] = frame
        self._data.flush()


class CacheReader:
    """Reads positions from a cache, blending between whole frames."""

    def __init__(self, path: str):
        self._data = np.load(path, mmap_mode="r")
        if self._data.ndim != 3 or self._data.shape[2] not in (3, 4):
            raise ValueError("{} is not a particle cache".format(path))

    def __len__(self) -> int:
        return len(self._data)

    def sample(self, frame: float, available: int) -> np.ndarray:
        """Every column at ``frame``, counted from zero.

        Only the first ``available`` frames are used, because the rest have
        not been simulated yet. Frames out of range hold the nearest one.
        """
        last = max(min(available, len(self)) - 1, 0)
        frame = min(max(frame, 0.0), float(last))
        index = int(frame)
        blend = frame - index
        if blend < 1e-4:
            return np.array(self._data[index])
        return self._data[index] * (1.0 - blend) + self._data[index + 1] * blend
