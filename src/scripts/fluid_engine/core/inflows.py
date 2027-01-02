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
    is out at the end. The particles leave one by one rather than in flat layers,
    which would show up as steps in the stream.
    """

    GOLDEN_ANGLE = np.pi * (3.0 - 5.0**0.5)
    # Share of the radius by which particles are off their place. Without it, they
    # would land exactly on top of each other and pile up into a tower.
    WOBBLE = 0.1

    def __init__(
        self,
        kind,
        count,
        nozzles,
        direction,
        radius,
        spacing,
        begin,
        duration,
        narrowing: float = 0.0,
    ):
        """``narrowing`` is how fast the stream draws together, per second. A
        falling stream speeds up, so it has to get thinner or it would tear."""
        super().__init__(kind, count)
        self.begin = float(begin)
        area = np.pi * max(float(radius), 1e-9) ** 2
        self.wobble = self.WOBBLE * min(radius, spacing)
        disc, moments = self._cross_section(radius - self.wobble, area / spacing**2)
        nozzles = np.asarray(nozzles, dtype=float)
        places = (nozzles[:, None] + disc[None]).reshape(-1, 3)
        moments = np.tile(moments, len(nozzles))
        order = np.argsort(moments, kind="stable")
        self.moments, self.places = moments[order], places[order]
        rounds = int(np.ceil(count / len(self.places)))
        self.interval = float(duration) / max(rounds, 1)
        direction = np.asarray(direction, dtype=float)
        direction = direction / np.linalg.norm(direction)
        flow = len(disc) * spacing**3 / self.interval
        self.velocity = direction * flow / area
        self.inwards = -float(narrowing) * np.tile(disc, (len(nozzles), 1))[order]

    @staticmethod
    def _cross_section(radius, ideal):
        """About ``ideal`` places in a circle, and when in each round they let go.

        They form a honeycomb in which neighbours take turns, so that particles
        fit together like stacked oranges and do not push each other away. Only
        complete rings are used, as a lopsided stream would become lumpy.
        """
        reach = int(np.sqrt(ideal)) + 3
        i, j = (v.ravel() for v in np.mgrid[-reach : reach + 1, -reach : reach + 1])
        best = None
        # Centred on a place, or in between three of them.
        for middle in (0.0, 1.0 / 3.0):
            x = (i - middle) + 0.5 * (j - middle)
            z = np.sqrt(0.75) * (j - middle)
            away = np.round(np.hypot(x, z), 6)
            rings = np.unique(away[away < reach - 1.0])
            counts = np.searchsorted(np.sort(away), rings, side="right")
            misfit = np.abs(np.log(counts / ideal))
            ring = np.argmin(misfit)
            if best is None or misfit[ring] < best[0]:
                chosen = away <= rings[ring]
                # Each gets an equal share of the circle, or they would be squashed
                # together and push the stream apart.
                share = np.pi * radius**2 / counts[ring]
                scale = np.sqrt(share / np.sqrt(0.75))
                if counts[ring] <= 3:
                    # So thin a stream runs smoother if it starts as one thread.
                    scale *= 0.85
                disc = np.column_stack((x, 0.0 * x, z))[chosen] * scale
                best = misfit[ring], disc, ((i - j)[chosen] % 3) / 3.0
        return best[1:]

    def _due(self, time):
        if time < self.begin:
            return 0
        # Allow for rounding, or a particle could be late by one step.
        rounds, moment = divmod((time - self.begin) / self.interval + 1e-6, 1.0)
        started = np.searchsorted(self.moments, moment, side="right")
        return int(rounds) * len(self.places) + int(started)

    def _place(self, index, time):
        rounds, place = np.divmod(index, len(self.places))
        age = time - self.begin - (rounds + self.moments[place]) * self.interval
        velocities = self.velocity + self.inwards[place]
        angle = index * self.GOLDEN_ANGLE
        off = np.column_stack((np.cos(angle), 0.0 * angle, np.sin(angle)))
        start = self.places[place] + self.wobble * off
        return start + age[:, None] * velocities, velocities
