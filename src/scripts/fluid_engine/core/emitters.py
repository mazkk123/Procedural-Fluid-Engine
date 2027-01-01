"""Emitters: the shape and distribution of the particles at the first frame."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Type

import numpy as np

from .geometry import joined, ring, square


class Distribution(ABC):
    """Turns an evenly spaced lattice into the starting arrangement."""

    @abstractmethod
    def arrange(self, positions: np.ndarray, spacing: float) -> np.ndarray:
        """Return the adjusted positions."""


class UniformDistribution(Distribution):
    def arrange(self, positions, spacing):
        return positions


class RandomDistribution(Distribution):
    """Moves each particle randomly within its own lattice cell.

    Fully random positions would overlap and blow the fluid apart at frame one.
    """

    def __init__(self, amount: float = 0.15, seed: int = 1):
        self.amount = amount
        self.seed = seed

    def arrange(self, positions, spacing):
        limit = self.amount * spacing
        random = np.random.default_rng(self.seed)
        return positions + random.uniform(-limit, limit, positions.shape)


class Emitter(ABC):
    """A solid shape filled with an exact number of particles.

    ``radius`` is the horizontal half-width and ``center`` is the middle of
    the shape. Subclasses only have to describe the shape.
    """

    def __init__(self, center, radius: float, height: float, distribution=None):
        self.center = np.asarray(center, dtype=float)
        self.radius = float(radius)
        self.height = float(height)
        self.distribution = distribution or UniformDistribution()

    @property
    @abstractmethod
    def volume(self) -> float:
        """Volume of the shape."""

    @abstractmethod
    def contains(self, local: np.ndarray) -> np.ndarray:
        """Mask of the points, relative to the centre, that lie in the shape."""

    @abstractmethod
    def outline(self) -> list:
        """Polylines that draw the shape in the viewport."""

    def spacing(self, count: int) -> float:
        """Distance between particles when ``count`` of them fill the shape."""
        return (self.volume / count) ** (1.0 / 3.0)

    def emit(self, count: int) -> np.ndarray:
        """Exactly ``count`` starting positions, shape (count, 3)."""
        spacing = self.spacing(count)
        points = self._lattice(spacing)
        while len(points) < count:
            spacing *= 0.99
            points = self._lattice(spacing)
        # Take any surplus off the edge of the top layer.
        distance = np.hypot(points[:, 0], points[:, 2])
        points = points[np.lexsort((distance, points[:, 1]))][:count]
        points[:, 1] -= points[:, 1].mean()
        points = self.distribution.arrange(points, spacing)
        return points + self.center

    def _lattice(self, spacing: float) -> np.ndarray:
        def axis(half_extent):
            cells = max(1, int(round(2.0 * half_extent / spacing)))
            return (np.arange(cells) - 0.5 * (cells - 1)) * spacing

        flat = axis(self.radius)
        y, x, z = np.meshgrid(axis(0.5 * self.height), flat, flat, indexing="ij")
        points = np.column_stack((x.ravel(), y.ravel(), z.ravel()))
        return points[self.contains(points)]


class BoxEmitter(Emitter):
    @property
    def volume(self):
        return 4.0 * self.radius**2 * self.height

    def contains(self, local):
        return np.ones(len(local), dtype=bool)

    def outline(self):
        half = 0.5 * self.height
        lower = square(self.center, self.radius, -half)
        return joined(lower, square(self.center, self.radius, half), step=1)


class CylinderEmitter(Emitter):
    @property
    def volume(self):
        return np.pi * self.radius**2 * self.height

    def contains(self, local):
        return np.hypot(local[:, 0], local[:, 2]) <= self.radius

    def outline(self):
        half = 0.5 * self.height
        lower = ring(self.center, self.radius, -half)
        return joined(lower, ring(self.center, self.radius, half), step=8)


EMITTERS: Dict[str, Type[Emitter]] = {
    "Cylinder": CylinderEmitter,
    "Box": BoxEmitter,
}
DISTRIBUTIONS: Dict[str, Type[Distribution]] = {
    "Uniform": UniformDistribution,
    "Random": RandomDistribution,
}
