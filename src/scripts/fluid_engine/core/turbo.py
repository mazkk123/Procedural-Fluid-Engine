"""The same fluid as ``SPHSolver``, compiled to run on every processor core.

Needs Numba. Particles are visited cell by cell and no list of pairs is
stored, so memory use stays low even with a million particles. The price is
that the standard forces are built in: add custom ones to ``SPHSolver``.
"""
from __future__ import annotations

import numba
import numpy as np

from .cells import AutomaticLayout, CellLayout
from .forces import Vorticity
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
    positions, velocities, crowding, kinds, densities, cell_of, ranges, radius,
    volume, sound_speed, viscosity, damping, tension, buoyancy, gravity,
):  # fmt: skip
    """Accelerations, the curl of the velocity and the shear rate.

    The last arrays but one hold a value for each of the liquids.
    """
    result, spin = np.empty_like(positions), np.empty_like(positions)
    terms, shear = np.empty(len(positions)), np.empty(len(positions))
    for i in numba.prange(len(positions)):
        k = kinds[i]
        pressure = sound_speed[k] ** 2 * densities[i]
        pressure *= max(volume * crowding[i] - 1.0, 0.0)
        terms[i] = pressure / (crowding[i] * crowding[i])

    scale = 45.0 / (np.pi * radius**6)
    pull_scale = 32.0 / (np.pi * radius**9)
    for i in numba.prange(len(positions)):
        k = kinds[i]
        push_scale = scale / (volume * densities[i])
        ax = ay = az = 0.0
        sx = sy = sz = total = 0.0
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
                pull = 0.5 * (tension[k] + tension[other]) * volume * densities[j]
                along = push_scale * (terms[i] + terms[j]) * gap * gap
                along = (along - pull * pull_scale * cohesion) / max(distance, 1e-9)
                thickness = 0.5 * (viscosity[k] + viscosity[other])
                friction = push_scale * gap / (crowding[i] * crowding[j])
                drag = friction * thickness
                vx = velocities[j, 0] - velocities[i, 0]
                vy = velocities[j, 1] - velocities[i, 1]
                vz = velocities[j, 2] - velocities[i, 2]
                approach = (vx * x + vy * y + vz * z) / max(squared, 1e-18)
                if approach > 0.0:
                    along += friction * 0.5 * (damping[k] + damping[other]) * approach
                ax += along * x + drag * vx
                ay += along * y + drag * vy
                az += along * z + drag * vz
                share = -2.0 * scale * gap * gap / (crowding[i] + crowding[j])
                total -= share * np.sqrt(vx * vx + vy * vy + vz * vz) / 1.5
                share /= max(distance, 1e-9)
                sx += share * (y * vz - z * vy)
                sy += share * (z * vx - x * vz)
                sz += share * (x * vy - y * vx)
        weight = 1.0 + buoyancy[k] * min(volume * crowding[i] - 1.0, 0.0)
        result[i, 0] = ax + weight * gravity[0]
        result[i, 1] = ay + weight * gravity[1]
        result[i, 2] = az + weight * gravity[2]
        spin[i, 0], spin[i, 1], spin[i, 2] = sx, sy, sz
        shear[i] = total
    return result, spin, shear


@numba.njit(parallel=True, cache=True)
def _confinement(
    spin, limit, strength, positions, crowding, cell_of, ranges, radius
):  # fmt: skip
    """The same as ``forces.Vorticity``."""
    result = np.empty_like(spin)
    size = np.empty(len(spin))
    for i in numba.prange(len(spin)):
        size[i] = np.sqrt(spin[i, 0] ** 2 + spin[i, 1] ** 2 + spin[i, 2] ** 2)
    scale = -90.0 / (np.pi * radius**6)
    for i in numba.prange(len(spin)):
        tx = ty = tz = 0.0
        for column in range(9):
            start, stop = ranges[cell_of[i], column]
            for j in range(start, stop):
                x = positions[i, 0] - positions[j, 0]
                y = positions[i, 1] - positions[j, 1]
                z = positions[i, 2] - positions[j, 2]
                squared = x * x + y * y + z * z
                if j == i or squared >= radius * radius:
                    continue
                distance = np.sqrt(squared)
                rise = scale * (radius - distance) ** 2 * (size[j] - size[i])
                rise /= (crowding[i] + crowding[j]) * max(distance, 1e-9)
                tx += rise * x
                ty += rise * y
                tz += rise * z
        length = np.sqrt(tx * tx + ty * ty + tz * tz)
        length += 0.1 * size[i] / radius + 1e-9
        gain = strength * radius * size[i] / ((1.0 + size[i] / limit) * length)
        result[i, 0] = gain * (ty * spin[i, 2] - tz * spin[i, 1])
        result[i, 1] = gain * (tz * spin[i, 0] - tx * spin[i, 2])
        result[i, 2] = gain * (tx * spin[i, 1] - ty * spin[i, 0])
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
def _blended(
    values, rates, mobility, step, positions, crowding, cell_of, ranges, radius
):  # fmt: skip
    """Columns of values, each evened out with those of the neighbours."""
    result = np.empty_like(values)
    scale = 2.0 * 315.0 / (64.0 * np.pi * radius**9)
    for i in numba.prange(len(positions)):
        first, second, third = values[i, 0], values[i, 1], values[i, 2]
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
                    rate = 0.5 * (rates[i] + rates[j])
                    rate *= min(mobility[i], mobility[j])
                    blend *= 1.0 - np.exp(-rate * step)
                    first += blend * (values[j, 0] - values[i, 0])
                    second += blend * (values[j, 1] - values[i, 1])
                    third += blend * (values[j, 2] - values[i, 2])
        result[i, 0], result[i, 1], result[i, 2] = first, second, third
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
        surroundings = (positions, crowding, *grid, self.radius)
        acceleration, spin, shear = _accelerations(
            positions, velocities, crowding, kinds, self.densities[order], *grid,
            self.radius, self.volume, liquids.sound_speed, liquids.viscosity,
            liquids.damping, liquids.surface_tension, liquids.buoyancy, self.gravity,
        )  # fmt: skip
        if self.swirl:
            acceleration += _confinement(
                spin, Vorticity.LIMIT, self.swirl, *surroundings
            )
        velocities += step * acceleration
        movement = _smoothed(velocities, *surroundings, self.VELOCITY_SMOOTHING)
        if self.blending:
            unsorted = np.empty_like(shear)
            unsorted[order] = shear
            rates = self._churn(unsorted, step)[order]
            mixed = _blended(
                np.column_stack((self.tints, self.densities, self.turbulence))[order],
                rates,
                liquids.mobility[kinds],
                step,
                *surroundings
            )
            self.tints[order], self.densities[order] = mixed[:, 0], mixed[:, 1]
            self.turbulence[order] = mixed[:, 2]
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
