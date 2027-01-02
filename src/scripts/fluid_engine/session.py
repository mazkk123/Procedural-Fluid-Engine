"""Connects a simulation to a scene, independently of any user interface."""
from __future__ import annotations

import os
import time
from typing import Iterator, Optional

from .recipes import make_collider, make_recipe
from .scene.base import FluidCache, FluidPart, SceneAdapter
from .settings import SimulationSettings
from .simulation import (
    Progress,
    SimulationJob,
    summarise,
)


class FluidSession:
    """Starts, advances and cancels one simulation at a time."""

    def __init__(self, scene: SceneAdapter):
        self.scene = scene
        self._steps: Optional[Iterator[Progress]] = None
        self._start_frame = 1

    @property
    def running(self) -> bool:
        return self._steps is not None

    def start(self, settings: SimulationSettings) -> None:
        """Replace the fluid in the scene with a new one and begin simulating."""
        if self.running:
            raise RuntimeError("A simulation is already running.")
        problems = summarise(settings).problems
        if problems:
            raise ValueError(problems[0])

        # Every run gets its own file: a saved scene may still use an old one.
        name = "fluid_{}_{:03d}.npy".format(
            time.strftime("%Y%m%d_%H%M%S"), int(time.time() * 1000) % 1000
        )
        path = os.path.join(self.scene.cache_directory(), name).replace("\\", "/")
        job = SimulationJob(settings, path)
        recipe, parts, first = make_recipe(settings), [], 0
        for item, count in zip(recipe.ingredients(), recipe.counts()):
            parts.append(FluidPart(item.name, first, count))
            first += count
        cache = FluidCache(
            path=path,
            start_frame=settings.start_frame,
            frame_count=settings.frame_count,
            spacing=recipe.spacing(),
            parts=parts if len(parts) > 1 else [],
            bubbles=job.bubble_path,
        )
        self.scene.create_fluid(cache, settings)
        self._start_frame = settings.start_frame
        self._steps = job.run()

    def tick(self) -> Optional[Progress]:
        """Do a little work. Returns None once the simulation has finished."""
        if self._steps is None:
            return None
        try:
            progress = next(self._steps, None)
            if progress is None:
                self._steps = None
            elif progress.frame_finished:
                self.scene.show_frame(
                    self._start_frame + progress.frames_done - 1, progress.frames_done
                )
        except Exception:
            self._steps = None
            raise
        return progress

    def cancel(self) -> None:
        """Stop simulating. Frames that are already finished stay playable."""
        self._steps = None

    def show_guides(self, settings: SimulationSettings) -> None:
        self.scene.show_guides(
            {
                "emitter": make_recipe(settings).outline(),
                "container": make_collider(settings).outline(),
            }
        )
