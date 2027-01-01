"""Solvers: advance the particles through time."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator, Sequence

import numpy as np

from .colliders import Collider
from .forces import (
    BodyForce,
    Buoyancy,
    Gravity,
    PairForce,
    ParticleState,
    Pressure,
    SurfaceTension,
    Viscosity,
)
from .kernels import Poly6Kernel
from .neighbours import GridSearch, NeighbourSearch


class FluidSolver(ABC):
    """Moves particles forward by one animation frame at a time.

    A frame is split into as many substeps as stability needs. ``advance``
    pauses after each one, so the caller can keep an interface responsive.
    """

    def __init__(self, positions: np.ndarray, frame_duration: float):
        if frame_duration <= 0.0:
            raise ValueError("The time per frame must be greater than zero.")
        self.positions = np.array(positions, dtype=float)
        self.frame_duration = float(frame_duration)

    def advance(self) -> Iterator[float]:
        """Simulate one frame, yielding the completed fraction of it."""
        elapsed = 0.0
        while elapsed < self.frame_duration:
            remaining = self.frame_duration - elapsed
            step = min(self._stable_step(), remaining)
            self._substep(step)
            if not np.isfinite(self.positions).all():
                raise FloatingPointError(
                    "The simulation became unstable. Lower the stiffness, "
                    "viscosity or surface tension and try again."
                )
            # Finish exactly, rather than leaving a rounding-error sized step.
            elapsed = self.frame_duration if step == remaining else elapsed + step
            yield elapsed / self.frame_duration

    def calibrate_mass(self) -> None:
        """Make the starting arrangement neither compressed nor stretched.

        Otherwise the fluid would swell as soon as it is let go.
        """
        usual = np.percentile(self.measure_density(), 90)
        self.mass *= self.rest_density / usual

    @abstractmethod
    def measure_density(self) -> np.ndarray:
        """Density at every particle, as things are now."""

    @abstractmethod
    def _stable_step(self) -> float:
        """Longest time step that is safe for the current state."""

    @abstractmethod
    def _substep(self, step: float) -> None:
        """Advance ``positions`` by ``step`` seconds."""


def stable_step(velocities, radius, sound_speed, diffusion) -> float:
    """Longest step in which nothing crosses too much of the kernel radius."""
    fastest = np.sqrt(np.einsum("ij,ij->i", velocities, velocities).max())
    step = 0.4 * radius / (sound_speed + fastest)
    if diffusion:
        step = min(step, 0.1 * radius**2 / diffusion)
    return step


class SPHSolver(FluidSolver):
    """Weakly compressible smoothed particle hydrodynamics."""

    VELOCITY_SMOOTHING = 0.1

    def __init__(
        self,
        positions: np.ndarray,
        frame_duration: float,
        spacing: float,
        radius: float,
        rest_density: float,
        sound_speed: float,
        viscosity: float,
        body_forces: Sequence[BodyForce],
        pair_forces: Sequence[PairForce],
        collider: Collider,
        bounciness: float = 0.0,
        initial_velocity=(0.0, 0.0, 0.0),
        search: NeighbourSearch = None,
    ):
        super().__init__(positions, frame_duration)
        count = len(self.positions)
        self.state = ParticleState(
            positions=self.positions,
            velocities=np.tile(np.asarray(initial_velocity, dtype=float), (count, 1)),
            densities=np.full(count, float(rest_density)),
            mass=rest_density * spacing**3,
            rest_density=float(rest_density),
        )
        self.spacing = spacing
        self.radius = radius
        self.sound_speed = sound_speed
        self.viscosity = viscosity
        self.body_forces = list(body_forces)
        self.pair_forces = list(pair_forces)
        self.collider = collider
        self.bounciness = bounciness
        self.search = search or GridSearch(radius)
        self.kernel = Poly6Kernel(radius)

    @classmethod
    def from_physics(
        cls,
        positions,
        frame_duration,
        spacing,
        radius,
        rest_density,
        sound_speed,
        viscosity,
        surface_tension,
        buoyancy,
        gravity,
        collider,
        **options
    ) -> "SPHSolver":
        """Build a solver with the standard set of forces."""
        body_forces = [Gravity(gravity)]
        if buoyancy:
            body_forces.append(Buoyancy(buoyancy, gravity))
        pair_forces = [Pressure(radius, sound_speed)]
        if viscosity:
            pair_forces.append(Viscosity(radius, viscosity))
        if surface_tension:
            pair_forces.append(SurfaceTension(radius, surface_tension))
        return cls(
            positions,
            frame_duration,
            spacing,
            radius,
            rest_density,
            sound_speed,
            viscosity,
            body_forces,
            pair_forces,
            collider,
            **options
        )

    @property
    def rest_density(self):
        return self.state.rest_density

    @property
    def mass(self):
        return self.state.mass

    @mass.setter
    def mass(self, value):
        self.state.mass = float(value)

    def measure_density(self):
        pairs = self.search.find(self.positions)
        return self._density(pairs, self.kernel.evaluate(pairs.distance))

    def _stable_step(self):
        return stable_step(
            self.state.velocities,
            self.radius,
            self.sound_speed,
            self.viscosity / self.state.rest_density,
        )

    def _substep(self, step):
        state = self.state
        pairs = self.search.find(state.positions)
        weight = self.kernel.evaluate(pairs.distance)
        state.densities = self._density(pairs, weight)

        acceleration = np.zeros_like(state.positions)
        if len(pairs):
            total = sum(f.pair_acceleration(state, pairs) for f in self.pair_forces)
            self._scatter(acceleration, pairs, total)
        for force in self.body_forces:
            acceleration += force.acceleration(state)
        state.velocities += step * acceleration

        # XSPH: move with the local average velocity, which keeps flow orderly.
        movement = state.velocities.copy()
        if len(pairs):
            difference = state.velocities[pairs.second] - state.velocities[pairs.first]
            mean = 0.5 * (state.densities[pairs.first] + state.densities[pairs.second])
            blend = self.VELOCITY_SMOOTHING * state.mass * weight / mean
            self._scatter(movement, pairs, blend[:, None] * difference)
        state.positions += step * movement

        self.collider.collide(
            state.positions, state.velocities, 0.5 * self.spacing, self.bounciness
        )

    def _density(self, pairs, weight):
        count = len(self.state.positions)
        total = np.bincount(pairs.first, weight, count)
        total += np.bincount(pairs.second, weight, count)
        return self.state.mass * (total + self.kernel.evaluate(np.zeros(1))[0])

    @staticmethod
    def _scatter(target, pairs, values) -> None:
        """Add ``values`` to the first of each pair and subtract from the second."""
        count = len(target)
        for axis in range(3):
            column = values[:, axis]
            target[:, axis] += np.bincount(pairs.first, column, count)
            target[:, axis] -= np.bincount(pairs.second, column, count)
