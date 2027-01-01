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


class Representation(ABC):
    """Builds the mesh that is shown for one frame."""

    @abstractmethod
    def build(self, centres: np.ndarray, options: DisplayOptions) -> MeshData:
        """The mesh for particles at ``centres``."""


class ParticleRepresentation(Representation):
    """A small solid for every particle."""

    def __init__(self):
        self._previous = MeshData(np.empty(0), np.empty(0), np.empty(0), None)

    def build(self, centres, options):
        shown = max(len(centres) * options.percent // 100, 1)
        if shown < len(centres):
            # An even selection, which is the same on every frame.
            centres = centres[np.arange(shown) * len(centres) // shown]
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
        return MeshData(points, previous.faces, previous.normals, key)


class SurfaceRepresentation(Representation):
    """One continuous skin around all of the particles."""

    def build(self, centres, options):
        surfacer = SurfaceNets(options.surface_detail, options.surface_smoothing)
        return MeshData(*surfacer.build(centres, options.spacing))


# The order is stored in Maya scenes as an enum, so only ever add to the end.
REPRESENTATIONS: Dict[str, type] = {
    "Particles": ParticleRepresentation,
    "Surface": SurfaceRepresentation,
}
