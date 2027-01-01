"""Forces acting on the fluid. Add a behaviour by subclassing one of these."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from .kernels import CohesionKernel, SpikyGradientKernel, ViscosityLaplacianKernel
from .liquids import LiquidTable
from .neighbours import NeighbourPairs


@dataclass
class ParticleState:
    """The current state of every particle."""

    positions: np.ndarray
    velocities: np.ndarray
    # Particles per unit of volume. Unlike the mass density, this does not jump
    # where a heavy liquid touches a light one.
    crowding: np.ndarray
    volume: float  # of one undisturbed particle; the same for every liquid
    kinds: np.ndarray  # which of the liquids each particle belongs to
    liquids: LiquidTable

    @property
    def masses(self) -> np.ndarray:
        return self.volume * self.liquids.density[self.kinds]

    @property
    def squeeze(self) -> np.ndarray:
        """Density relative to the undisturbed liquid, which is at 1."""
        return self.volume * self.crowding


class BodyForce(ABC):
    """A force that acts on each particle on its own."""

    @abstractmethod
    def acceleration(self, state: ParticleState) -> np.ndarray:
        """Acceleration of every particle, shape (n, 3) or (3,)."""


class PairForce(ABC):
    """An equal and opposite force between two neighbouring particles."""

    @abstractmethod
    def pair_force(self, state: ParticleState, pairs: NeighbourPairs) -> np.ndarray:
        """Force on the first particle in each pair, shape (pairs, 3).

        The solver applies the negative to the second particle, which
        conserves momentum.
        """


def pair_mean(values, state, pairs) -> np.ndarray:
    """Average of a value of the liquids, for each pair of particles."""
    each = values[state.kinds]
    return 0.5 * (each[pairs.first] + each[pairs.second])


class Gravity(BodyForce):
    def __init__(self, gravity):
        self.gravity = np.asarray(gravity, dtype=float)

    def acceleration(self, state):
        return self.gravity


class Buoyancy(BodyForce):
    """Lifts sparse particles against gravity, like vapour leaving a surface.

    At a strength of 1 an isolated particle becomes weightless. A liquid that
    is lighter than another floats on it without any help from this.
    """

    def __init__(self, gravity):
        self.gravity = np.asarray(gravity, dtype=float)

    def acceleration(self, state):
        strength = state.liquids.buoyancy[state.kinds]
        deficit = np.minimum(state.squeeze - 1.0, 0.0)
        return (strength * deficit)[:, None] * self.gravity


class Pressure(PairForce):
    """Pushes particles from crowded regions to sparse ones."""

    def __init__(self, radius: float):
        self.kernel = SpikyGradientKernel(radius)

    def pair_force(self, state, pairs):
        liquids = state.liquids
        firmness = (liquids.sound_speed**2 * liquids.density)[state.kinds]
        # Negative pressure is discarded, as it makes particles clump together.
        pressure = firmness * np.maximum(state.squeeze - 1.0, 0.0)
        term = pressure / state.crowding**2
        strength = term[pairs.first] + term[pairs.second]
        slope = self.kernel.evaluate(pairs.distance)
        return (-strength * slope)[:, None] * pairs.direction


class Viscosity(PairForce):
    """Evens out velocity differences between neighbours."""

    def __init__(self, radius: float):
        self.kernel = ViscosityLaplacianKernel(radius)

    def pair_force(self, state, pairs):
        difference = state.velocities[pairs.second] - state.velocities[pairs.first]
        product = state.crowding[pairs.first] * state.crowding[pairs.second]
        weight = self.kernel.evaluate(pairs.distance) / product
        weight = weight * pair_mean(state.liquids.viscosity, state, pairs)
        return weight[:, None] * difference


class SurfaceTension(PairForce):
    """Cohesion between particles, which pulls the fluid into droplets."""

    def __init__(self, radius: float):
        self.kernel = CohesionKernel(radius)

    def pair_force(self, state, pairs):
        weight = self.kernel.evaluate(pairs.distance)
        weight = weight * pair_mean(state.liquids.surface_tension, state, pairs)
        masses = state.masses
        weight = weight * masses[pairs.first] * masses[pairs.second]
        return -weight[:, None] * pairs.direction
