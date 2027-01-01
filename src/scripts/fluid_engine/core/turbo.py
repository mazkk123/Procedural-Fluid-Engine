"""The same fluid as ``SPHSolver``, compiled to run on every processor core.

Needs Numba. Particles are visited cell by cell and no list of pairs is
stored, so memory use stays low even with a million particles. The price is
that the standard forces are built in: add custom ones to ``SPHSolver``.
"""
from __future__ import annotations

import numba
import numpy as np

from .cells import AutomaticLayout, CellLayout
from .solver import FluidSolver
from .splatting import Splatter


@numba.njit(parallel=True, cache=True)
def _crowding(positions, cell_of, ranges, radius):
    """Particles per unit of volume."""
    result = np.empty(len(positions))
    squared_radius = radius * radius
    scale = 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        total = 0.0
        for column in range(9):
            start, stop = ranges[cell_of[i], column]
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
    positions, velocities, crowding, kinds, cell_of, ranges, radius, volume,
    density, sound_speed, viscosity, tension, buoyancy, gravity,
):  # fmt: skip
    """The last arrays but one hold a value for each of the liquids."""
    result = np.empty_like(positions)
    terms = np.empty(len(positions))
    for i in numba.prange(len(positions)):
        k = kinds[i]
        pressure = sound_speed[k] ** 2 * density[k]
        pressure *= max(volume * crowding[i] - 1.0, 0.0)
        terms[i] = pressure / (crowding[i] * crowding[i])

    scale = 45.0 / (np.pi * radius**6)
    pull_scale = 32.0 / (np.pi * radius**9)
    for i in numba.prange(len(positions)):
        k = kinds[i]
        push_scale = scale / (volume * density[k])
        ax = ay = az = 0.0
        for column in range(9):
            start, stop = ranges[cell_of[i], column]
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                squared = x * x + y * y + z * z
                if j == i or squared >= radius * radius:
                    continue
                other = kinds[j]
                distance = np.sqrt(squared)
                gap = radius - distance
                cohesion = (gap * distance) ** 3
                if 2.0 * distance <= radius:
                    cohesion = 2.0 * cohesion - radius**6 / 64.0
                pull = 0.5 * (tension[k] + tension[other]) * volume * density[other]
                along = push_scale * (terms[i] + terms[j]) * gap * gap
                along = (along - pull * pull_scale * cohesion) / max(distance, 1e-9)
                thickness = 0.5 * (viscosity[k] + viscosity[other])
                drag = push_scale * thickness * gap / (crowding[i] * crowding[j])
                ax += along * x + drag * (velocities[j, 0] - velocities[i, 0])
                ay += along * y + drag * (velocities[j, 1] - velocities[i, 1])
                az += along * z + drag * (velocities[j, 2] - velocities[i, 2])
        weight = 1.0 + buoyancy[k] * min(volume * crowding[i] - 1.0, 0.0)
        result[i, 0] = ax + weight * gravity[0]
        result[i, 1] = ay + weight * gravity[1]
        result[i, 2] = az + weight * gravity[2]
    return result


@numba.njit(parallel=True, cache=True)
def _smoothed(velocities, positions, crowding, cell_of, ranges, radius, amount):
    """Velocities blended with those of their neighbours (XSPH)."""
    result = np.empty_like(velocities)
    scale = 2.0 * amount * 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        vx, vy, vz = velocities[i, 0], velocities[i, 1], velocities[i, 2]
        for column in range(9):
            start, stop = ranges[cell_of[i], column]
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                gap = radius * radius - (x * x + y * y + z * z)
                if gap > 0.0:
                    blend = scale * gap**3 / (crowding[i] + crowding[j])
                    vx += blend * (velocities[j, 0] - velocities[i, 0])
                    vy += blend * (velocities[j, 1] - velocities[i, 1])
                    vz += blend * (velocities[j, 2] - velocities[i, 2])
        result[i, 0], result[i, 1], result[i, 2] = vx, vy, vz
    return result


@numba.njit(parallel=True, cache=True)
def _blended(tints, mobility, positions, crowding, cell_of, ranges, radius, amount):
    """Tints evened out with those of their neighbours."""
    result = np.empty_like(tints)
    scale = 2.0 * amount * 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        tint = tints[i]
        for column in range(9):
            start, stop = ranges[cell_of[i], column]
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                gap = radius * radius - (x * x + y * y + z * z)
                if gap > 0.0:
                    blend = scale * gap**3 / (crowding[i] + crowding[j])
                    # The less mobile of the two sets the pace.
                    blend *= min(mobility[i], mobility[j])
                    tint += blend * (tints[j] - tints[i])
        result[i] = tint
    return result


class TurboSPHSolver(FluidSolver):
    """Gives the same result as ``SPHSolver``, many times faster."""

    def __init__(self, *arguments, layout: CellLayout = None, **options):
        super().__init__(*arguments, **options)
        self.layout = layout or AutomaticLayout()

    def measure_crowding(self, positions):
        order, *grid = self.layout.build(positions, self.radius)
        result = np.empty(len(order))
        result[order] = _crowding(positions[order], *grid, self.radius)
        return result

    def _substep(self, step):
        # Work on copies in cell order, so neighbours are close in memory.
        order, *grid = self.layout.build(self.positions, self.radius)
        positions, velocities = self.positions[order], self.velocities[order]
        kinds, liquids = self.kinds[order], self.liquids
        crowding = _crowding(positions, *grid, self.radius)
        velocities += step * _accelerations(
            positions, velocities, crowding, kinds, *grid, self.radius, self.volume,
            liquids.density, liquids.sound_speed, liquids.viscosity,
            liquids.surface_tension, liquids.buoyancy, self.gravity,
        )  # fmt: skip
        surroundings = (positions, crowding, *grid, self.radius)
        movement = _smoothed(velocities, *surroundings, self.VELOCITY_SMOOTHING)
        if self.blending:
            self.tints[order] = _blended(
                self.tints[order],
                liquids.mobility[kinds],
                *surroundings,
                self._blend(step)
            )
        positions += step * movement
        self.collider.collide(
            positions, velocities, 0.5 * self.spacing, self.bounciness
        )
        self.positions[order], self.velocities[order] = positions, velocities


@numba.njit(parallel=True, cache=True)
def _splat(starts, centres, weights, reach, field):
    last = field.shape[1] - 1
    for brick in numba.prange(len(field)):
        for i in range(starts[brick], starts[brick + 1]):
            px, py, pz = centres[i, 0], centres[i, 1], centres[i, 2]
            first_y, last_y = _span(py, reach, last)
            first_z, last_z = _span(pz, reach, last)
            first_x, last_x = _span(px, reach, last)
            for x in range(first_x, last_x + 1):
                for y in range(first_y, last_y + 1):
                    flat = 1.0 - ((x - px) ** 2 + (y - py) ** 2) / reach**2
                    if flat <= 0.0:
                        continue
                    for z in range(first_z, last_z + 1):
                        falloff = flat - (z - pz) ** 2 / reach**2
                        if falloff > 0.0:
                            value = weights[i] * falloff * falloff * falloff
                            field[brick, x, y, z] += value


@numba.njit(inline="always")
def _span(centre, reach, last):
    """First and last grid point within reach, along one axis."""
    return max(int(np.ceil(centre - reach)), 0), min(
        int(np.floor(centre + reach)), last
    )


class TurboSplatter(Splatter):
    def splat(self, starts, centres, weights, reach, side):
        field = np.zeros((len(starts) - 1, side, side, side))
        _splat(starts, centres, weights, float(reach), field)
        return field
