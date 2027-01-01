"""The same fluid as ``SPHSolver``, compiled to run on every processor core.

Needs Numba. Particles are visited cell by cell and no list of pairs is
stored, so memory use stays low even with a million particles. The price is
that the standard forces are built in: add custom ones to ``SPHSolver``.
"""
from __future__ import annotations

import numba
import numpy as np

from .solver import FluidSolver, SPHSolver, stable_step
from .splatting import Splatter

# Built into Numba. The alternative, TBB, can clash with Maya's own copy.
numba.config.THREADING_LAYER = "workqueue"

MAX_CELLS = 30000000


@numba.njit(cache=True)
def _sort_into_cells(positions, size):
    """Return cell starts, particle order, cell coordinates and grid shape."""
    count = len(positions)
    low = np.array([positions[:, axis].min() for axis in range(3)])
    high = np.array([positions[:, axis].max() for axis in range(3)])
    # Far flung particles would need a huge grid, so use bigger cells instead.
    while True:
        shape = ((high - low) / size).astype(np.int64) + 1
        if shape[0] * 1.0 * shape[1] * shape[2] <= MAX_CELLS:
            break
        size *= 2.0

    cells = np.empty((count, 3), np.int32)
    starts = np.zeros(shape[0] * shape[1] * shape[2] + 1, np.int64)
    for i in range(count):
        for axis in range(3):
            cells[i, axis] = int((positions[i, axis] - low[axis]) / size)
        key = (cells[i, 0] * shape[1] + cells[i, 1]) * shape[2] + cells[i, 2]
        starts[key + 1] += 1
    for key in range(1, len(starts)):
        starts[key] += starts[key - 1]

    slots = starts[:-1].copy()
    order = np.empty(count, np.int64)
    for i in range(count):
        key = (cells[i, 0] * shape[1] + cells[i, 1]) * shape[2] + cells[i, 2]
        order[slots[key]] = i
        slots[key] += 1
    return starts, order, cells, shape


@numba.njit(inline="always")
def _row(starts, shape, cell, column):
    """Range of particles in one of the nine rows of cells around ``cell``."""
    x, y = cell[0] + column // 3 - 1, cell[1] + column % 3 - 1
    if x < 0 or y < 0 or x >= shape[0] or y >= shape[1]:
        return 0, 0
    base = (x * shape[1] + y) * shape[2]
    first, last = max(cell[2] - 1, 0), min(cell[2] + 2, shape[2])
    return starts[base + first], starts[base + last]


@numba.njit(parallel=True, cache=True)
def _densities(positions, cells, starts, shape, radius, mass):
    result = np.empty(len(positions))
    squared_radius = radius * radius
    scale = mass * 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        total = 0.0
        for column in range(9):
            start, stop = _row(starts, shape, cells[i], column)
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                gap = squared_radius - (x * x + y * y + z * z)
                if gap > 0.0:
                    total += gap * gap * gap
        result[i] = scale * total
    return result


@numba.njit(parallel=True, cache=True)
def _accelerations(
    positions, velocities, densities, cells, starts, shape,
    radius, mass, rest_density, sound_speed, viscosity, tension, buoyancy, gravity,
):  # fmt: skip
    result = np.empty_like(positions)
    terms = np.empty(len(positions))
    for i in numba.prange(len(positions)):
        excess = max(densities[i] - rest_density, 0.0)
        terms[i] = sound_speed * sound_speed * excess / (densities[i] * densities[i])

    push_scale = mass * 45.0 / (np.pi * radius**6)
    drag_scale = viscosity * mass * 45.0 / (np.pi * radius**6)
    pull_scale = tension * mass * 32.0 / (np.pi * radius**9)
    for i in numba.prange(len(positions)):
        ax = ay = az = 0.0
        for column in range(9):
            start, stop = _row(starts, shape, cells[i], column)
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                squared = x * x + y * y + z * z
                if j == i or squared >= radius * radius:
                    continue
                distance = np.sqrt(squared)
                gap = radius - distance
                cohesion = (gap * distance) ** 3
                if 2.0 * distance <= radius:
                    cohesion = 2.0 * cohesion - radius**6 / 64.0
                along = push_scale * (terms[i] + terms[j]) * gap * gap
                along = (along - pull_scale * cohesion) / max(distance, 1e-9)
                drag = drag_scale * gap / (densities[i] * densities[j])
                ax += along * x + drag * (velocities[j, 0] - velocities[i, 0])
                ay += along * y + drag * (velocities[j, 1] - velocities[i, 1])
                az += along * z + drag * (velocities[j, 2] - velocities[i, 2])
        weight = 1.0 + buoyancy * min(densities[i] / rest_density - 1.0, 0.0)
        result[i, 0] = ax + weight * gravity[0]
        result[i, 1] = ay + weight * gravity[1]
        result[i, 2] = az + weight * gravity[2]
    return result


@numba.njit(parallel=True, cache=True)
def _smoothed(
    positions, velocities, densities, cells, starts, shape, radius, mass, amount
):
    """Velocities blended with those of their neighbours (XSPH)."""
    result = np.empty_like(velocities)
    scale = 2.0 * amount * mass * 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        vx, vy, vz = velocities[i, 0], velocities[i, 1], velocities[i, 2]
        for column in range(9):
            start, stop = _row(starts, shape, cells[i], column)
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                gap = radius * radius - (x * x + y * y + z * z)
                if gap > 0.0:
                    blend = scale * gap**3 / (densities[i] + densities[j])
                    vx += blend * (velocities[j, 0] - velocities[i, 0])
                    vy += blend * (velocities[j, 1] - velocities[i, 1])
                    vz += blend * (velocities[j, 2] - velocities[i, 2])
        result[i, 0], result[i, 1], result[i, 2] = vx, vy, vz
    return result


class TurboSPHSolver(FluidSolver):
    """Gives the same result as ``SPHSolver``, many times faster."""

    def __init__(self, positions, frame_duration, **physics):
        super().__init__(positions, frame_duration)
        self.spacing = float(physics["spacing"])
        self.radius = float(physics["radius"])
        self.rest_density = float(physics["rest_density"])
        self.mass = self.rest_density * self.spacing**3
        self.sound_speed = float(physics["sound_speed"])
        self.viscosity = float(physics["viscosity"])
        self.surface_tension = float(physics["surface_tension"])
        self.buoyancy = float(physics["buoyancy"])
        self.gravity = np.asarray(physics["gravity"], dtype=float)
        self.collider = physics["collider"]
        self.bounciness = physics.get("bounciness", 0.0)
        velocity = np.asarray(physics.get("initial_velocity", (0, 0, 0)), dtype=float)
        self.velocities = np.tile(velocity, (len(self.positions), 1))

    @classmethod
    def from_physics(cls, **physics):
        return cls(**physics)

    def measure_density(self):
        starts, order, cells, shape = _sort_into_cells(self.positions, self.radius)
        result = np.empty(len(order))
        result[order] = _densities(
            self.positions[order], cells[order], starts, shape, self.radius, self.mass
        )
        return result

    def _stable_step(self):
        return stable_step(
            self.velocities,
            self.radius,
            self.sound_speed,
            self.viscosity / self.rest_density,
        )

    def _substep(self, step):
        # Work on copies in cell order, so neighbours are close in memory.
        starts, order, cells, shape = _sort_into_cells(self.positions, self.radius)
        positions, velocities = self.positions[order], self.velocities[order]
        grid = (cells[order], starts, shape)
        densities = _densities(positions, *grid, self.radius, self.mass)
        velocities += step * _accelerations(
            positions, velocities, densities, *grid,
            self.radius, self.mass, self.rest_density, self.sound_speed,
            self.viscosity, self.surface_tension, self.buoyancy, self.gravity,
        )  # fmt: skip
        positions += step * _smoothed(
            positions, velocities, densities, *grid,
            self.radius, self.mass, SPHSolver.VELOCITY_SMOOTHING,
        )  # fmt: skip
        self.collider.collide(
            positions, velocities, 0.5 * self.spacing, self.bounciness
        )
        self.positions[order], self.velocities[order] = positions, velocities


@numba.njit(cache=True)
def _splat(centres, weights, reach, field):
    for i in range(len(centres)):
        px, py, pz = centres[i, 0], centres[i, 1], centres[i, 2]
        for x in range(int(np.ceil(px - reach)), int(px + reach) + 1):
            for y in range(int(np.ceil(py - reach)), int(py + reach) + 1):
                flat = 1.0 - ((x - px) ** 2 + (y - py) ** 2) / reach**2
                if flat <= 0.0:
                    continue
                for z in range(int(np.ceil(pz - reach)), int(pz + reach) + 1):
                    falloff = flat - (z - pz) ** 2 / reach**2
                    if falloff > 0.0:
                        field[x, y, z] += weights[i] * falloff * falloff * falloff


class TurboSplatter(Splatter):
    def splat(self, centres, weights, reach, shape):
        field = np.zeros(tuple(shape))
        _splat(centres, weights, float(reach), field)
        return field
