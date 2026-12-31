"""Forces acting on the fluid. Add a behaviour by subclassing one of these."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from .kernels import CohesionKernel, SpikyGradientKernel, ViscosityLaplacianKernel
from .neighbours import NeighbourPairs


@dataclass
class ParticleState:
    """The current state of every particle."""

    positions: np.ndarray
    velocities: np.ndarray
    densities: np.ndarray
    mass: float
    rest_density: float


class BodyForce(ABC):
    """A force that acts on each particle on its own."""

    @abstractmethod
    def acceleration(self, state: ParticleState) -> np.ndarray:
        """Acceleration of every particle, shape (n, 3) or (3,)."""


class PairForce(ABC):
    """An equal and opposite force between two neighbouring particles."""

    @abstractmethod
    def pair_acceleration(
        self, state: ParticleState, pairs: NeighbourPairs
    ) -> np.ndarray:
        """Acceleration of the first particle in each pair, shape (pairs, 3).

        The solver applies the negative to the second particle, which
        conserves momentum.
        """


class Gravity(BodyForce):
    def __init__(self, gravity):
        self.gravity = np.asarray(gravity, dtype=float)

    def acceleration(self, state):
        return self.gravity


class Buoyancy(BodyForce):
    """Lifts sparse particles against gravity, like vapour leaving a surface.

    At a strength of 1 an isolated particle becomes weightless.
    """

    def __init__(self, strength: float, gravity):
        self.strength = float(strength)
        self.gravity = np.asarray(gravity, dtype=float)

    def acceleration(self, state):
        deficit = np.minimum(state.densities / state.rest_density - 1.0, 0.0)
        return self.strength * deficit[:, None] * self.gravity


class Pressure(PairForce):
    """Pushes particles from crowded regions to sparse ones."""

    def __init__(self, radius: float, sound_speed: float):
        self.kernel = SpikyGradientKernel(radius)
        self.sound_speed = float(sound_speed)

    def pair_acceleration(self, state, pairs):
        # Negative pressure is discarded, as it makes particles clump together.
        pressure = self.sound_speed**2 * np.maximum(
            state.densities - state.rest_density, 0.0
        )
        term = pressure / state.densities**2
        strength = term[pairs.first] + term[pairs.second]
        slope = self.kernel.evaluate(pairs.distance)
        return (-state.mass * strength * slope)[:, None] * pairs.direction


class Viscosity(PairForce):
    """Evens out velocity differences between neighbours."""

    def __init__(self, radius: float, coefficient: float):
        self.kernel = ViscosityLaplacianKernel(radius)
        self.coefficient = float(coefficient)

    def pair_acceleration(self, state, pairs):
        difference = state.velocities[pairs.second] - state.velocities[pairs.first]
        product = state.densities[pairs.first] * state.densities[pairs.second]
        weight = self.kernel.evaluate(pairs.distance) / product
        return (self.coefficient * state.mass * weight)[:, None] * difference


class SurfaceTension(PairForce):
    """Cohesion between particles, which pulls the fluid into droplets."""

    def __init__(self, radius: float, coefficient: float):
        self.kernel = CohesionKernel(radius)
        self.coefficient = float(coefficient)

    def pair_acceleration(self, state, pairs):
        weight = self.kernel.evaluate(pairs.distance)
        return (-self.coefficient * state.mass * weight)[:, None] * pairs.direction
