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
    densities: np.ndarray  # of each particle, as this evens out in a mixture

    @property
    def masses(self) -> np.ndarray:
        return self.volume * self.densities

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


class SpinForce(ABC):
    """A force that depends on how the fluid turns around each particle."""

    @abstractmethod
    def acceleration(
        self, state: ParticleState, pairs: NeighbourPairs, spin: np.ndarray
    ) -> np.ndarray:
        """Acceleration of every particle, shape (n, 3).

        ``spin`` is the curl of the velocity, as ``measure_spin`` gives it.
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
        firmness = liquids.sound_speed[state.kinds] ** 2 * state.densities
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


class Damping(PairForce):
    """Slows down neighbours that move towards each other, and nothing else."""

    def __init__(self, radius: float):
        self.kernel = ViscosityLaplacianKernel(radius)

    def pair_force(self, state, pairs):
        difference = state.velocities[pairs.second] - state.velocities[pairs.first]
        approach = np.einsum("ij,ij->i", difference, pairs.direction)
        product = state.crowding[pairs.first] * state.crowding[pairs.second]
        weight = self.kernel.evaluate(pairs.distance) / product
        weight = weight * pair_mean(state.liquids.damping, state, pairs)
        return (weight * np.maximum(approach, 0.0))[:, None] * pairs.direction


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


def measure_spin(state: ParticleState, pairs: NeighbourPairs, radius) -> np.ndarray:
    """Curl of the velocity: twice the rate at which the fluid turns."""
    slope = SpikyGradientKernel(radius).evaluate(pairs.distance)
    share = 2.0 * slope / (state.crowding[pairs.first] + state.crowding[pairs.second])
    difference = state.velocities[pairs.second] - state.velocities[pairs.first]
    turn = share[:, None] * np.cross(pairs.direction, difference)
    return _gathered(turn, turn, pairs, len(state.positions))


def measure_shear(state: ParticleState, pairs: NeighbourPairs, radius) -> np.ndarray:
    """How fast neighbours move apart, past or into each other, per second."""
    slope = SpikyGradientKernel(radius).evaluate(pairs.distance)
    share = -2.0 * slope / (state.crowding[pairs.first] + state.crowding[pairs.second])
    difference = state.velocities[pairs.second] - state.velocities[pairs.first]
    # Two thirds makes this the shear rate, for layers that slide evenly.
    rate = share * np.linalg.norm(difference, axis=1) / 1.5
    count = len(state.positions)
    return np.bincount(pairs.first, rate, count) + np.bincount(
        pairs.second, rate, count
    )


def _gathered(first, second, pairs, count) -> np.ndarray:
    """Sum a vector for both particles of every pair."""
    columns = [
        np.bincount(pairs.first, first[:, axis], count)
        + np.bincount(pairs.second, second[:, axis], count)
        for axis in range(3)
    ]
    return np.column_stack(columns)


class Vorticity(SpinForce):
    """Vorticity confinement: gives back the small eddies that are lost.

    Smoothing between particles wears eddies out far too soon. This speeds up
    the flow around the places that spin the most (Fedkiw et al. 2001).
    """

    # Spin at which the force stops growing with its square. Without a limit,
    # it could feed an eddy faster than friction slows it down.
    LIMIT = 10.0

    def __init__(self, radius: float, strength: float):
        self.kernel = SpikyGradientKernel(radius)
        self.radius = float(radius)
        self.strength = float(strength)

    def acceleration(self, state, pairs, spin):
        size = np.linalg.norm(spin, axis=1)
        slope = self.kernel.evaluate(pairs.distance)
        crowding = state.crowding[pairs.first] + state.crowding[pairs.second]
        rise = 2.0 * slope / crowding * (size[pairs.second] - size[pairs.first])
        rise = rise[:, None] * pairs.direction
        # Points at the nearest eddy. Where the spin is even, there is none.
        towards = _gathered(rise, rise, pairs, len(size))
        length = np.linalg.norm(towards, axis=1) + 0.1 * size / self.radius + 1e-9
        gain = self.strength * self.radius * size / (1.0 + size / self.LIMIT)
        return (gain / length)[:, None] * np.cross(towards, spin)
