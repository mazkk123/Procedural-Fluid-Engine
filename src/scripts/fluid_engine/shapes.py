"""The ways to turn particles into a mesh: small shapes, or one surface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Union

import numpy as np

from .surface import SmoothSurface, Surface


class ParticleShape(ABC):
    """A triangulated unit sphere approximation, copied to every particle."""

    def __init__(self):
        self.vertices, self.faces = self._build()

    @abstractmethod
    def _build(self):
        """Unit length vertices (v, 3) and outward facing triangles (f, 3)."""

    def points(self, centres: np.ndarray, radius: float) -> np.ndarray:
        """Vertices of a copy at each centre, shape (n * v, 3)."""
        return (centres[:, None, :] + radius * self.vertices).reshape(-1, 3)

    def triangles(self, count: int) -> np.ndarray:
        """Vertex indices of ``count`` copies, shape (n * f, 3)."""
        offsets = np.arange(count) * len(self.vertices)
        return (offsets[:, None, None] + self.faces).reshape(-1, 3)


class Octahedron(ParticleShape):
    """Eight triangles."""

    def _build(self):
        vertices = [
            (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1),
        ]  # fmt: skip
        faces = [
            (0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
            (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5),
        ]  # fmt: skip
        return np.array(vertices, dtype=float), np.array(faces)


class Icosahedron(ParticleShape):
    """Twenty triangles."""

    def _build(self):
        g = (1.0 + 5.0**0.5) / 2.0
        vertices = np.array(
            [
                (-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0),
                (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g),
                (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1),
            ]
        )  # fmt: skip
        faces = [
            (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
            (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
            (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
            (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
        ]  # fmt: skip
        return vertices / np.linalg.norm(vertices[0]), np.array(faces)


class Icosphere(Icosahedron):
    """Eighty triangles: an icosahedron with every triangle split in four."""

    def _build(self):
        vertices, faces = super()._build()
        vertices = [tuple(v) for v in vertices]
        middles = {}

        def middle(a, b):
            key = (min(a, b), max(a, b))
            if key not in middles:
                point = np.add(vertices[a], vertices[b])
                middles[key] = len(vertices)
                vertices.append(tuple(point / np.linalg.norm(point)))
            return middles[key]

        split = []
        for a, b, c in faces:
            ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
            split += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        return np.array(vertices), np.array(split)


# The order is stored in Maya scenes as an enum, so only ever add to the end.
PARTICLE_SHAPES: Dict[str, Union[ParticleShape, Surface]] = {
    "Fast": Octahedron(),
    "Smooth": Icosahedron(),
    "Render": Icosphere(),
    "Surface": SmoothSurface(),
}
