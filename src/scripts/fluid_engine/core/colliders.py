"""Colliders: the containers that hold the fluid."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Type

import numpy as np

from .geometry import joined, ring, square


class Collider(ABC):
    """An open-topped container with a flat floor.

    ``center`` is the middle of the floor. Walls continue invisibly above the
    rim, so that splashes fall back in rather than escaping.
    """

    def __init__(self, center, radius: float, top_radius: float, height: float):
        self.center = np.asarray(center, dtype=float)
        self.radius = float(radius)
        self.top_radius = float(top_radius)
        self.height = float(height)

    @abstractmethod
    def volume_below(self, height: float) -> float:
        """Volume up to ``height`` above the floor; infinite without walls."""

    @property
    def volume(self) -> float:
        """Volume up to the rim."""
        return self.volume_below(self.height)

    def level(self, volume: float) -> float:
        """Height above the floor that ``volume`` of settled fluid reaches."""
        if volume >= self.volume:
            return self.height
        low, high = 0.0, self.height
        for _ in range(30):
            middle = 0.5 * (low + high)
            if self.volume_below(middle) < volume:
                low = middle
            else:
                high = middle
        return low

    @abstractmethod
    def contains(self, points: np.ndarray) -> np.ndarray:
        """Mask of the points that are above the floor and between the walls."""

    @abstractmethod
    def outline(self) -> list:
        """Polylines that draw the container in the viewport."""

    @abstractmethod
    def _collide_walls(self, positions, velocities, margin, bounciness) -> None:
        """Move particles back inside the walls, in place."""

    def collide(self, positions, velocities, margin: float, bounciness: float) -> None:
        """Keep particles at least ``margin`` from every surface, in place."""
        self._collide_walls(positions, velocities, margin, bounciness)
        floor = self.center[1] + margin
        below = np.flatnonzero(positions[:, 1] < floor)
        positions[below, 1] = floor
        self._bounce(velocities, below, np.array([0.0, 1.0, 0.0]), bounciness)

    @staticmethod
    def _bounce(velocities, hit, normal, bounciness) -> None:
        """Reflect the velocity component that points into the surface."""
        inward = np.minimum((velocities[hit] * normal).sum(axis=1), 0.0)
        velocities[hit] -= ((1.0 + bounciness) * inward)[:, None] * normal


class OpenFloor(Collider):
    """An endless floor without walls."""

    def volume_below(self, height):
        return float("inf") if height > 0.0 else 0.0

    def level(self, volume):
        return 0.0

    def contains(self, points):
        return points[:, 1] >= self.center[1]

    def outline(self):
        return [square(self.center, 3.0, 0.0)]

    def _collide_walls(self, positions, velocities, margin, bounciness):
        pass


class BoxCollider(Collider):
    """A square tank with straight walls. ``radius`` is half its width."""

    def volume_below(self, height):
        return 4.0 * self.radius**2 * height

    def contains(self, points):
        local = points - self.center
        between = np.abs(local[:, [0, 2]]).max(axis=1) <= self.radius
        return between & (local[:, 1] >= 0.0)

    def outline(self):
        lower = square(self.center, self.radius, 0.0)
        return joined(lower, square(self.center, self.radius, self.height), step=1)

    def _collide_walls(self, positions, velocities, margin, bounciness):
        limit = max(self.radius - margin, 0.0)
        for axis in (0, 2):
            local = positions[:, axis] - self.center[axis]
            for side in (-1.0, 1.0):
                hit = np.flatnonzero(side * local > limit)
                positions[hit, axis] = self.center[axis] + side * limit
                normal = np.zeros(3)
                normal[axis] = -side
                self._bounce(velocities, hit, normal, bounciness)


class CupCollider(Collider):
    """A round container that may widen or narrow towards the rim."""

    def volume_below(self, height):
        low, high = self.radius, self._radius_at(height)
        return np.pi * height / 3.0 * (low * low + low * high + high * high)

    def _radius_at(self, local_y):
        blend = np.clip(local_y / self.height, 0.0, 1.0)
        return self.radius + (self.top_radius - self.radius) * blend

    def contains(self, points):
        local = points - self.center
        between = np.hypot(local[:, 0], local[:, 2]) <= self._radius_at(local[:, 1])
        return between & (local[:, 1] >= 0.0)

    def outline(self):
        lower = ring(self.center, self.radius, 0.0)
        return joined(lower, ring(self.center, self.top_radius, self.height), step=8)

    def _collide_walls(self, positions, velocities, margin, bounciness):
        local = positions - self.center
        distance = np.hypot(local[:, 0], local[:, 2])
        limit = np.maximum(self._radius_at(local[:, 1]) - margin, 0.0)
        hit = np.flatnonzero(distance > limit)
        if not len(hit):
            return
        outward = local[hit][:, [0, 2]] / distance[hit, None]
        positions[hit, 0] = self.center[0] + outward[:, 0] * limit[hit]
        positions[hit, 2] = self.center[2] + outward[:, 1] * limit[hit]

        # The wall leans outwards by this much per unit of height.
        lean = (self.top_radius - self.radius) / self.height
        slope = np.where(local[hit, 1] < self.height, lean, 0.0)
        normal = np.column_stack((-outward[:, 0], slope, -outward[:, 1]))
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        self._bounce(velocities, hit, normal, bounciness)


COLLIDERS: Dict[str, Type[Collider]] = {
    "Cup": CupCollider,
    "Box": BoxCollider,
    "Floor only": OpenFloor,
}
