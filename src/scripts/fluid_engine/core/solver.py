"""Solvers: advance the particles through time."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator, List, Sequence

import numpy as np

from .colliders import Collider
from .forces import (
    BodyForce,
    Buoyancy,
    Damping,
    Gravity,
    PairForce,
    ParticleState,
    Pressure,
    SpinForce,
    SurfaceTension,
    Viscosity,
    Vorticity,
    measure_shear,
    measure_spin,
)
from .inflows import Inflow
from .kernels import Poly6Kernel
from .liquids import Liquid, LiquidTable
from .neighbours import GridSearch, NeighbourSearch


class FluidSolver(ABC):
    """Moves particles forward by one animation frame at a time.

    It starts out empty, and particles can be added at any time. Every particle
    belongs to one of the ``liquids`` and takes up the same volume, so those of
    a heavier liquid have more mass.

    A frame is split into as many substeps as stability needs. ``advance``
    pauses after each one, so the caller can keep an interface responsive.
    """

    VELOCITY_SMOOTHING = 0.1
    # Liquids blend at this share of the full rate while they are still, and at
    # the full rate where their turbulence is at STIRRED per second.
    CALM_BLENDING = 0.02
    STIRRED = 4.0
    # Seconds in which turbulence drops to about a third.
    CHURNING_TIME = 1.0

    def __init__(
        self,
        liquids: Sequence[Liquid],
        spacing: float,
        radius: float,
        frame_duration: float,
        gravity,
        collider: Collider,
        bounciness: float = 0.0,
        blending: float = 0.0,
        swirl: float = 0.0,
    ):
        """``blending`` is how fast liquids mix where they are stirred, as a rate
        per second. ``swirl`` is the strength of the vorticity confinement."""
        if frame_duration <= 0.0:
            raise ValueError("The time per frame must be greater than zero.")
        self.liquids = LiquidTable(liquids)
        self.spacing = float(spacing)
        self.radius = float(radius)
        self.volume = self.spacing**3
        self.frame_duration = float(frame_duration)
        self.gravity = np.asarray(gravity, dtype=float)
        self.collider = collider
        self.bounciness = float(bounciness)
        self.blending = float(blending)
        self.swirl = float(swirl)
        self.time = 0.0
        self.inflows: List[Inflow] = []
        self.rows = np.empty(0, dtype=np.int64)  # place of each in the cache
        self.positions = np.empty((0, 3))
        self.velocities = np.empty((0, 3))
        self.kinds = np.empty(0, dtype=np.int64)
        self.tints = np.empty(0)
        self.densities = np.empty(0)
        # Eddies that are too small to see, but do most of the mixing. They form
        # where a stream hits the drink, and the liquid takes them along.
        self.turbulence = np.empty(0)

    def pour(self, inflows: Sequence[Inflow]) -> None:
        """Take particles from these from now on, whenever they are due."""
        self.inflows = list(inflows)
        self._release()

    def _release(self) -> None:
        begin = 0
        for inflow in self.inflows:
            first = begin + inflow.released
            positions, velocities = inflow.release(self.time)
            if len(positions):
                self.add(positions, velocities, inflow.kind, first)
                count = len(self.positions)
                inflow.follow(np.arange(count - len(positions), count))
            begin += inflow.count

    def add(self, positions, velocities, kind: int = 0, first_row: int = 0) -> None:
        """Add particles of one of the liquids, after the existing ones."""
        positions = np.asarray(positions, dtype=float)
        velocities = np.broadcast_to(velocities, positions.shape)
        count = len(positions)
        rows = np.arange(first_row, first_row + count)
        self.rows = np.append(self.rows, rows)
        self.positions = np.concatenate([self.positions, positions])
        self.velocities = np.concatenate([self.velocities, velocities])
        self.kinds = np.append(self.kinds, np.full(count, kind, dtype=np.int64))
        self.tints = np.append(self.tints, np.full(count, self.liquids.tint[kind]))
        density = np.full(count, self.liquids.density[kind])
        self.densities = np.append(self.densities, density)
        self.turbulence = np.append(self.turbulence, np.zeros(count))

    def advance(self) -> Iterator[float]:
        """Simulate one frame, yielding the completed fraction of it."""
        began, elapsed = self.time, 0.0
        while elapsed < self.frame_duration:
            remaining = self.frame_duration - elapsed
            if not len(self.positions):
                self.time = began + self.frame_duration
                self._release()
                yield 1.0
                return
            step = min(self._stable_step(), remaining)
            self._substep(step)
            if not np.isfinite(self.positions).all():
                raise FloatingPointError(
                    "The simulation became unstable. Lower the stiffness, "
                    "viscosity or surface tension and try again."
                )
            # Finish exactly, rather than leaving a rounding-error sized step.
            elapsed = self.frame_duration if step == remaining else elapsed + step
            self.time = began + elapsed
            for inflow in self.inflows:
                inflow.steer(self.time, self.velocities)
            self._release()
            yield elapsed / self.frame_duration

    def calibrate(self, positions: np.ndarray) -> None:
        """Make this arrangement neither compressed nor stretched.

        Otherwise the fluid would swell as soon as it is let go.
        """
        self.volume = 1.0 / np.percentile(self.measure_crowding(positions), 90)

    @abstractmethod
    def measure_crowding(self, positions: np.ndarray) -> np.ndarray:
        """Particles per unit of volume around each of ``positions``."""

    @abstractmethod
    def _substep(self, step: float) -> None:
        """Advance the particles by ``step`` seconds."""

    def _stable_step(self) -> float:
        """Longest step in which nothing crosses too much of the radius."""
        squared = np.einsum("ij,ij->i", self.velocities, self.velocities)
        sound_speed = self.liquids.sound_speed.max()
        step = 0.4 * self.radius / (sound_speed + np.sqrt(squared.max()))
        # The worst case is a light liquid that is dragged along by a thick one.
        friction = self.liquids.viscosity + self.liquids.damping
        diffusion = friction.max() / self.liquids.density.min()
        if diffusion:
            step = min(step, 0.1 * self.radius**2 / diffusion)
        return step

    def _churn(self, shear: np.ndarray, step: float) -> np.ndarray:
        """Update the turbulence. Returns the blending rate of each particle."""
        fading = self.turbulence * np.exp(-step / self.CHURNING_TIME)
        self.turbulence = np.maximum(fading, shear)
        return self.blending * (self.CALM_BLENDING + self.turbulence / self.STIRRED)


class SPHSolver(FluidSolver):
    """Weakly compressible smoothed particle hydrodynamics."""

    def __init__(
        self,
        *arguments,
        body_forces: Sequence[BodyForce] = None,
        pair_forces: Sequence[PairForce] = None,
        spin_forces: Sequence[SpinForce] = None,
        search: NeighbourSearch = None,
        **options
    ):
        """Uses the standard set of forces unless others are given."""
        super().__init__(*arguments, **options)
        self.body_forces = body_forces or [Gravity(self.gravity)]
        if body_forces is None and self.liquids.buoyancy.any():
            self.body_forces.append(Buoyancy(self.gravity))
        self.pair_forces = pair_forces or [
            Pressure(self.radius),
            Viscosity(self.radius),
            Damping(self.radius),
            SurfaceTension(self.radius),
        ]
        self.spin_forces = spin_forces or []
        if spin_forces is None and self.swirl:
            self.spin_forces.append(Vorticity(self.radius, self.swirl))
        self.search = search or GridSearch(self.radius)
        self.kernel = Poly6Kernel(self.radius)

    def measure_crowding(self, positions):
        pairs = self.search.find(positions)
        weight = self.kernel.evaluate(pairs.distance)
        return self._crowding(pairs, weight, len(positions))

    def _substep(self, step):
        pairs = self.search.find(self.positions)
        weight = self.kernel.evaluate(pairs.distance)
        state = ParticleState(
            self.positions,
            self.velocities,
            self._crowding(pairs, weight, len(self.positions)),
            self.volume,
            self.kinds,
            self.liquids,
            self.densities,
        )
        acceleration = np.zeros_like(self.positions)
        if len(pairs):
            total = sum(force.pair_force(state, pairs) for force in self.pair_forces)
            self._scatter(acceleration, pairs, total)
            acceleration /= state.masses[:, None]
            if self.blending:
                shear = measure_shear(state, pairs, self.radius)
            if self.spin_forces:
                spin = measure_spin(state, pairs, self.radius)
            for force in self.spin_forces:
                acceleration += force.acceleration(state, pairs, spin)
        for force in self.body_forces:
            acceleration += force.acceleration(state)
        self.velocities += step * acceleration

        # XSPH: move with the local average velocity, which keeps flow orderly.
        movement = self.velocities.copy()
        if len(pairs):
            first, second = pairs.first, pairs.second
            mean = 0.5 * (state.crowding[first] + state.crowding[second])
            share = weight / mean
            difference = self.velocities[second] - self.velocities[first]
            blend = self.VELOCITY_SMOOTHING * share
            self._scatter(movement, pairs, blend[:, None] * difference)
            if self.blending:
                each = self.liquids.mobility[self.kinds]
                rates = self._churn(shear, step)
                rate = 0.5 * (rates[first] + rates[second])
                rate *= np.minimum(each[first], each[second])
                share = share * (1.0 - np.exp(-rate * step))
                # Weight mixes along with colour, or coffee would sink out of the
                # milk again. What one particle gains, the other loses.
                for values in (self.tints, self.densities, self.turbulence):
                    change = share * (values[second] - values[first])
                    values += np.bincount(first, change, len(values))
                    values -= np.bincount(second, change, len(values))
        self.positions += step * movement

        self.collider.collide(
            self.positions, self.velocities, 0.5 * self.spacing, self.bounciness
        )

    def _crowding(self, pairs, weight, count):
        total = np.bincount(pairs.first, weight, count)
        total += np.bincount(pairs.second, weight, count)
        return total + self.kernel.evaluate(np.zeros(1))[0]

    @staticmethod
    def _scatter(target, pairs, values) -> None:
        """Add ``values`` to the first of each pair and subtract from the second."""
        count = len(target)
        for axis in range(3):
            column = values[:, axis]
            target[:, axis] += np.bincount(pairs.first, column, count)
            target[:, axis] -= np.bincount(pairs.second, column, count)
