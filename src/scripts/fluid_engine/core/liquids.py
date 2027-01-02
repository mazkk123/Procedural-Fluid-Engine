"""Liquids: what sets the particles of one fluid apart from those of another."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class Liquid:
    """Physical values in solver units."""

    density: float
    sound_speed: float
    viscosity: float = 0.0
    surface_tension: float = 0.0
    buoyancy: float = 0.0
    # The tint starts at this value and evens out between neighbours. Zero is
    # pure coffee and one is pure milk, for example.
    tint: float = 0.0
    # How readily it blends with others, from 0 (never) to 1.
    mobility: float = 1.0
    # Like viscosity, but it only resists being squashed. Layers can still slide
    # past each other, so it softens impacts without stopping eddies.
    damping: float = 0.0


class LiquidTable:
    """The values of several liquids as arrays, to be indexed by ``kinds``."""

    def __init__(self, liquids: Sequence[Liquid]):
        def column(name):
            return np.array([getattr(liquid, name) for liquid in liquids], dtype=float)

        self.density = column("density")
        self.sound_speed = column("sound_speed")
        self.viscosity = column("viscosity")
        self.damping = column("damping")
        self.surface_tension = column("surface_tension")
        self.buoyancy = column("buoyancy")
        self.tint = column("tint")
        self.mobility = column("mobility")

    def __len__(self) -> int:
        return len(self.density)
