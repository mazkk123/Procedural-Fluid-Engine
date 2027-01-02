"""Inflows: how and when particles enter the simulation."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Tuple

import numpy as np

from .emitters import Emitter


class Inflow(ABC):
    """Adds a fixed number of particles of one liquid, over time."""

    def __init__(self, kind: int, count: int):
        self.kind = kind  # index of the liquid
        self.count = count
        self.released = 0

    @abstractmethod
    def _due(self, time: float) -> int:
        """How many particles should have been released at ``time``."""

    @abstractmethod
    def _place(
        self, index: np.ndarray, time: float
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Positions and velocities at ``time`` of the particles in ``index``."""

    def release(self, time: float) -> Tuple[np.ndarray, np.ndarray]:
        """Positions and velocities of the particles that are new at ``time``."""
        due = min(max(self._due(time), self.released), self.count)
        index = np.arange(self.released, due)
        self.released = due
        return self._place(index, time)


class Block(Inflow):
    """A solid shape that is there from the start."""

    def __init__(self, kind, count, emitter: Emitter, velocity=(0.0, 0.0, 0.0)):
        super().__init__(kind, count)
        self.emitter = emitter
        self.velocity = np.asarray(velocity, dtype=float)

    def _due(self, time):
        return self.count

    def _place(self, index, time):
        if not len(index):
            return np.empty((0, 3)), np.empty((0, 3))
        positions = self.emitter.emit(self.count)
        return positions, np.tile(self.velocity, (self.count, 1))


class Spouts(Inflow):
    """Round streams that flow from one or more nozzles for a while.

    The speed follows from the number of particles, so that every one of them
    is out at the end.
    """

    def __init__(
        self, kind, count, nozzles, direction, radius, spacing, begin, duration
    ):
        super().__init__(kind, count)
        self.begin = float(begin)
        # One layer of particles, across all of the nozzles.
        cells = max(1, int(round(2.0 * radius / spacing)))
        line = (np.arange(cells) - 0.5 * (cells - 1)) * spacing
        x, z = (values.ravel() for values in np.meshgrid(line, line))
        inside = np.hypot(x, z) <= max(radius, 1e-9)
        disc = np.column_stack((x, np.zeros_like(x), z))[inside]
        if not len(disc):
            disc = np.zeros((1, 3))
        nozzles = np.asarray(nozzles, dtype=float)
        self.layer = (nozzles[:, None] + disc[None]).reshape(-1, 3)
        layers = int(np.ceil(count / len(self.layer)))
        self.interval = float(duration) / max(layers, 1)
        direction = np.asarray(direction, dtype=float)
        direction = direction / np.linalg.norm(direction)
        self.velocity = direction * spacing / self.interval

    def _due(self, time):
        if time < self.begin:
            return 0
        # Allow for rounding, or a layer could be late by one step.
        layers = int((time - self.begin) / self.interval + 1e-6) + 1
        return layers * len(self.layer)

    def _place(self, index, time):
        layer, place = np.divmod(index, len(self.layer))
        age = time - self.begin - layer * self.interval
        positions = self.layer[place] + age[:, None] * self.velocity
        return positions, np.tile(self.velocity, (len(index), 1))
