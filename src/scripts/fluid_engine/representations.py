"""Representations: the ways in which cached particles become a mesh."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Hashable, Optional

import numpy as np

from .core.surfacing import SurfaceNets
from .shapes import PARTICLE_SHAPES


@dataclass
class DisplayOptions:
    """Everything that affects the mesh, apart from the particles."""

    spacing: float  # distance between particles in the simulation
    radius: float = 0.05
    shape: int = 0
    percent: int = 100
    surface_detail: float = 1.5
    surface_smoothing: int = 2


@dataclass
class MeshData:
    points: np.ndarray  # (n, 3)
    faces: np.ndarray  # (m, 3) or (m, 4)
    normals: np.ndarray  # (n, 3)
    # Meshes with equal keys have the same faces and normals, so these can be
    # reused. None means that they are different on every frame.
    topology_key: Optional[Hashable] = None
    tints: Optional[np.ndarray] = None  # (n,), if there are several liquids


class Representation(ABC):
    """Builds the mesh that is shown for one frame."""

    overlay = False  # whether it is shown along with another one

    def build(self, particles: np.ndarray, options: DisplayOptions) -> MeshData:
        """The mesh for the rows of a cache, which can have a tint column.

        Particles that have not been poured yet are left out.
        """
        particles = self._select(particles, options)
        particles = particles[np.isfinite(particles[:, 0])]
        tints = particles[:, 3] if particles.shape[1] > 3 else None
        if not len(particles):
            return MeshData(np.empty((0, 3)), np.empty((0, 3), int), np.empty((0, 3)))
        return self._build(particles[:, :3], tints, options)

    def _select(self, particles, options) -> np.ndarray:
        return particles

    @abstractmethod
    def _build(self, centres, tints, options) -> MeshData:
        """The mesh for particles at ``centres``, of which there is at least one."""


class ParticleRepresentation(Representation):
    """A small solid for every particle."""

    def __init__(self):
        self._previous = MeshData(np.empty(0), np.empty(0), np.empty(0), None)

    def _select(self, particles, options):
        # An even selection, which is the same on every frame.
        shown = max(len(particles) * options.percent // 100, 1)
        return particles[np.arange(shown) * len(particles) // shown]

    def _build(self, centres, tints, options):
        shape = list(PARTICLE_SHAPES.values())[options.shape]
        key = (options.shape, len(centres))
        if key != self._previous.topology_key:
            self._previous = MeshData(
                np.empty(0),
                shape.triangles(len(centres)),
                np.tile(shape.vertices, (len(centres), 1)),
                key,
            )
        previous = self._previous
        points = shape.points(centres, options.radius)
        if tints is not None:
            tints = np.repeat(tints, len(shape.vertices))
        return MeshData(points, previous.faces, previous.normals, key, tints)


class SurfaceRepresentation(Representation):
    """One continuous skin around all of the particles."""

    def _build(self, centres, tints, options):
        surfacer = SurfaceNets(options.surface_detail, options.surface_smoothing)
        surface = surfacer.build(centres, options.spacing, tints)
        return MeshData(
            surface.points, surface.quads, surface.normals, None, surface.tints
        )


class BubbleRepresentation(Representation):
    """A ball for every bubble. The last column of its cache has their sizes."""

    overlay = True

    def _select(self, particles, options):
        shown = len(particles) * options.percent // 100
        return particles[np.arange(shown) * len(particles) // max(shown, 1)]

    def _build(self, centres, sizes, options):
        ball = PARTICLE_SHAPES["Smooth"]
        radii = options.radius * sizes[:, None, None]
        points = (centres[:, None, :] + radii * ball.vertices).reshape(-1, 3)
        normals = np.tile(ball.vertices, (len(centres), 1))
        return MeshData(points, ball.triangles(len(centres)), normals)


# The order is stored in Maya scenes as an enum, so only ever add to the end.
REPRESENTATIONS: Dict[str, type] = {
    "Particles": ParticleRepresentation,
    "Surface": SurfaceRepresentation,
    "Bubbles": BubbleRepresentation,
}
# Those that show the fluid itself.
SKINS = tuple(name for name, kind in REPRESENTATIONS.items() if not kind.overlay)
