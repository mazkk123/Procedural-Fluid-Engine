"""Turns settings into a running simulation."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Iterator, List, Type

import numpy as np

from .cache import CacheWriter, cache_size
from .core.colliders import COLLIDERS, Collider
from .core.emitters import DISTRIBUTIONS, EMITTERS, Emitter
from .core.solver import FluidSolver, SPHSolver
from .settings import (
    MAX_PARTICLES,
    MAX_PARTICLES_WITHOUT_TURBO,
    SimulationSettings,
)

# Scene units are not metres and one second is not one second of screen time,
# so these turn the friendly 0-10 slider values into useful solver values.
SOUND_SPEED_SQUARED_PER_STIFFNESS = 400.0
VISCOSITY_PER_UNIT = 30.0
# Numerical viscosity that stops impacts from launching stray particles.
ARTIFICIAL_VISCOSITY = 0.03
# Impacts are just as violent when the fluid is soft, so damping never drops
# below what a fluid with this sound speed would get.
MIN_DAMPING_SPEED = 30.0
# Damping is the same for every count from here up. If it kept shrinking with
# the particles, a detailed result would splash far more than its draft.
DAMPING_REFERENCE_COUNT = 5000


@lru_cache(maxsize=1)
def best_solver() -> Type[FluidSolver]:
    """The compiled solver if Numba works in this Python, or else the plain one."""
    try:
        from .core.turbo import TurboSPHSolver
    except Exception as error:  # A mismatched Numba can fail in many ways.
        if not isinstance(error, ImportError):
            print("Coffee Works: the fast solver is unavailable: {}".format(error))
        return SPHSolver
    return TurboSPHSolver


def turbo_available() -> bool:
    return best_solver() is not SPHSolver


def make_emitter(settings: SimulationSettings) -> Emitter:
    return EMITTERS[settings.emitter_shape](
        settings.emitter_center,
        settings.emitter_radius,
        settings.emitter_height,
        DISTRIBUTIONS[settings.distribution](),
    )


def make_collider(settings: SimulationSettings) -> Collider:
    return COLLIDERS[settings.container_type](
        settings.container_center,
        settings.container_radius,
        settings.container_top_radius,
        settings.container_height,
    )


def make_solver(settings: SimulationSettings, solver_type=None) -> FluidSolver:
    solver_type = solver_type or best_solver()
    emitter = make_emitter(settings)
    spacing = emitter.spacing(settings.particle_count)
    radius = settings.neighbour_range * spacing
    damping_radius = settings.neighbour_range * emitter.spacing(DAMPING_REFERENCE_COUNT)
    sound_speed = (settings.stiffness * SOUND_SPEED_SQUARED_PER_STIFFNESS) ** 0.5
    viscosity = (
        settings.viscosity * VISCOSITY_PER_UNIT
        + ARTIFICIAL_VISCOSITY
        * max(radius, damping_radius)
        * max(sound_speed, MIN_DAMPING_SPEED)
        * settings.density
    )
    return solver_type.from_physics(
        positions=emitter.emit(settings.particle_count),
        frame_duration=settings.time_step,
        spacing=spacing,
        radius=radius,
        rest_density=settings.density,
        sound_speed=sound_speed,
        viscosity=viscosity,
        surface_tension=settings.surface_tension,
        buoyancy=settings.buoyancy,
        gravity=settings.gravity,
        collider=make_collider(settings),
        bounciness=settings.bounciness,
        initial_velocity=settings.initial_velocity,
    )


def display_radius(settings: SimulationSettings) -> float:
    """Radius at which particles are drawn; a size of 1 makes them just touch."""
    spacing = make_emitter(settings).spacing(settings.particle_count)
    return 0.5 * settings.particle_size * spacing


@dataclass
class Summary:
    """What a simulation will produce, worked out before it is run."""

    fill: float  # fraction of the container; 0 when it has no walls
    level: float  # height of the settled fluid above the container's floor
    cache_bytes: int
    problems: List[str]  # reasons not to run at all


def summarise(settings: SimulationSettings) -> Summary:
    emitter, collider = make_emitter(settings), make_collider(settings)
    problems = []
    corners = np.concatenate(emitter.outline())
    if not collider.contains(corners).all():
        problems.append(
            "The emitter sticks out of the container. "
            "Make it narrower, or press Centre over container."
        )
    fill = emitter.volume / collider.volume
    if fill > 1.0:
        problems.append(
            "There is more fluid than the container can hold. "
            "Make the emitter smaller."
        )
    limit = MAX_PARTICLES if turbo_available() else MAX_PARTICLES_WITHOUT_TURBO
    if settings.particle_count > limit:
        problems.append(
            "More than {:,} particles need the fast engine. "
            "Install it below, or lower the count.".format(limit)
        )
    return Summary(
        fill,
        collider.level(emitter.volume),
        cache_size(settings.frame_count, settings.particle_count),
        problems,
    )


@dataclass
class Progress:
    frames_done: int
    frame_count: int
    fraction: float  # of the whole simulation
    frame_finished: bool


class SimulationJob:
    """Runs a simulation into a cache file, in small resumable steps."""

    def __init__(self, settings: SimulationSettings, cache_path: str):
        self.settings = settings.copy()
        self.cache_path = cache_path
        self.solver = make_solver(self.settings)
        self._writer = CacheWriter(
            cache_path, self.settings.frame_count, self.settings.particle_count
        )
        self._writer.write(0, self.solver.positions)

    def run(self) -> Iterator[Progress]:
        """Yield after each solver substep. The first frame is the start pose."""
        total = self.settings.frame_count
        for frame in range(1, total):
            for part in self.solver.advance():
                finished = part >= 1.0
                if finished:
                    self._writer.write(frame, self.solver.positions)
                done = frame + 1 if finished else frame
                yield Progress(done, total, (frame + part) / total, finished)
