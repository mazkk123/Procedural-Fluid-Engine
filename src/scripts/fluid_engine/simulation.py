"""Turns settings into a running simulation."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterator, List, Type

import numpy as np

from .cache import CacheWriter, cache_size
from .core.bubbles import Bubbles
from .core.liquids import Liquid
from .core.solver import FluidSolver, SPHSolver
from .recipes import Ingredient, make_collider, make_recipe
from .settings import (
    MAX_PARTICLES,
    MAX_PARTICLES_WITHOUT_TURBO,
    SimulationSettings,
)

# Scene units are not metres and one second is not one second of screen time,
# so these turn the friendly 0-10 slider values into useful solver values.
SOUND_SPEED_SQUARED_PER_STIFFNESS = 800.0
VISCOSITY_PER_UNIT = 30.0
# Numerical viscosity that stops impacts from launching stray particles.
ARTIFICIAL_VISCOSITY = 0.02
DAMPING_SHARE = 2.0
# Impacts are just as violent when the fluid is soft, so damping never drops
# below what a fluid with this sound speed would get.
MIN_DAMPING_SPEED = 45.0
# Damping is the same for every count from here up. If it kept shrinking with
# the particles, a detailed result would splash far more than its draft.
DAMPING_REFERENCE_COUNT = 5000
# Rate per second at which liquids blend, with the slider at its end. This is for
# the count above, as exchanges between smaller particles reach less far.
BLENDING_PER_UNIT = 40.0
# Strength of the vorticity confinement, with the slider at its end.
SWIRL_PER_UNIT = 1.0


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


def make_solver(settings: SimulationSettings, solver_type=None) -> FluidSolver:
    solver_type = solver_type or best_solver()
    recipe = make_recipe(settings)
    spacing = recipe.spacing()
    radius = settings.neighbour_range * spacing
    damping_radius = settings.neighbour_range * max(
        spacing, recipe.spacing(DAMPING_REFERENCE_COUNT)
    )
    reach = spacing / recipe.spacing(DAMPING_REFERENCE_COUNT)
    several = len(recipe.ingredients()) > 1
    solver = solver_type(
        [
            make_liquid(item, damping_radius, settings.swirl)
            for item in recipe.ingredients()
        ],
        spacing=spacing,
        radius=radius,
        frame_duration=settings.time_step,
        gravity=settings.gravity,
        collider=make_collider(settings),
        bounciness=settings.bounciness,
        blending=settings.blending * BLENDING_PER_UNIT / reach**2 if several else 0.0,
        swirl=settings.swirl * SWIRL_PER_UNIT,
    )
    solver.pour(recipe.inflows())
    if len(solver.positions) == settings.particle_count:
        solver.calibrate(solver.positions)
    else:
        # It is still empty, so go by how the particles will be at rest.
        solver.calibrate(spacing * np.stack(np.indices((9, 9, 9)), -1).reshape(-1, 3))
    return solver


def make_liquid(
    ingredient: Ingredient, damping_radius: float, swirl: float = 0.0
) -> Liquid:
    """More ``swirl`` takes away the numerical friction that wears eddies out."""
    preset = ingredient.preset
    sound_speed = (preset.stiffness * SOUND_SPEED_SQUARED_PER_STIFFNESS) ** 0.5
    damping = ARTIFICIAL_VISCOSITY * max(sound_speed, MIN_DAMPING_SPEED)
    damping *= damping_radius * preset.density
    return Liquid(
        density=preset.density,
        sound_speed=sound_speed,
        viscosity=preset.viscosity * VISCOSITY_PER_UNIT
        + (1.0 - swirl) * damping,
        # Only part of any motion is along the line between two particles.
        damping=DAMPING_SHARE * swirl * damping,
        surface_tension=preset.surface_tension,
        buoyancy=preset.buoyancy,
        tint=ingredient.tint,
        mobility=ingredient.mobility,
    )


def particle_spacing(settings: SimulationSettings) -> float:
    """Distance between neighbouring particles in the undisturbed fluid."""
    return make_recipe(settings).spacing()


@dataclass
class Summary:
    """What a simulation will produce, worked out before it is run."""

    fill: float  # fraction of the container; 0 when it has no walls
    level: float  # height of the settled fluid above the container's floor
    cache_bytes: int
    problems: List[str]  # reasons not to run at all


def summarise(settings: SimulationSettings) -> Summary:
    recipe, collider = make_recipe(settings), make_collider(settings)
    problems = []
    volume, poured = recipe.volume(), recipe.sources()[0].pours
    if poured and not np.isfinite(collider.volume):
        problems.append("A drink needs a cup. Set Walls to Cup or Box.")
    elif not collider.contains(np.concatenate(recipe.outline())).all():
        problems.append(
            "The spouts are not above the container. Press Centre over container."
            if poured
            else "The emitter sticks out of the container. "
            "Make it narrower, or press Centre over container."
        )
    if recipe.rushed():
        problems.append(
            "There is too little time to pour this much. "
            "Raise Frames or Speed under Timing, or lower Cup fill."
        )
    fill = volume / collider.volume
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
    size = cache_size(
        settings.frame_count,
        settings.particle_count,
        len(recipe.ingredients()) > 1,
    )
    if poured:
        size += cache_size(settings.frame_count, Bubbles.CAPACITY, True)
    return Summary(
        fill,
        collider.level(volume),
        size,
        problems,
    )


@dataclass
class Progress:
    frames_done: int
    frame_count: int
    fraction: float  # of the whole simulation
    frame_finished: bool


def has_bubbles(settings: SimulationSettings) -> bool:
    """Whether anything is poured, which is what drags air into a drink."""
    return make_recipe(settings).sources()[0].pours


class SimulationJob:
    """Runs a simulation into a cache file, in small resumable steps.

    The bubbles of a drink go to a second file, at ``bubble_path``.
    """

    def __init__(self, settings: SimulationSettings, cache_path: str):
        self.settings = settings.copy()
        self.cache_path = cache_path
        self.solver = make_solver(self.settings)
        self._writer = CacheWriter(
            cache_path,
            self.settings.frame_count,
            self.settings.particle_count,
            tinted=len(self.solver.liquids) > 1,
        )
        self.bubbles, self.bubble_path = None, ""
        if has_bubbles(self.settings):
            self.bubbles = Bubbles(self.solver.spacing, self.solver.collider)
            self.bubble_path = os.path.splitext(cache_path)[0] + "_bubbles.npy"
            self._bubble_writer = CacheWriter(
                self.bubble_path,
                self.settings.frame_count,
                Bubbles.CAPACITY,
                tinted=True,
            )
        self._write(0)

    def _write(self, frame: int) -> None:
        solver = self.solver
        self._writer.write(frame, solver.positions, solver.rows, solver.tints)
        if self.bubbles:
            if frame:
                self.bubbles.advance(
                    solver.positions, solver.velocities, solver.frame_duration
                )
            self._bubble_writer.write(
                frame, self.bubbles.positions, tints=self.bubbles.sizes
            )

    def run(self) -> Iterator[Progress]:
        """Yield after each solver substep. The first frame is the start pose."""
        total = self.settings.frame_count
        for frame in range(1, total):
            for part in self.solver.advance():
                finished = part >= 1.0
                if finished:
                    self._write(frame)
                done = frame + 1 if finished else frame
                yield Progress(done, total, (frame + part) / total, finished)
