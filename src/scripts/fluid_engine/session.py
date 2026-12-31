"""Connects a simulation to a scene, independently of any user interface."""
from __future__ import annotations

import os
import time
from typing import Iterator, Optional

from .scene.base import FluidDisplay, SceneAdapter
from .settings import SimulationSettings
from .simulation import (
    Progress,
    SimulationJob,
    display_radius,
    make_collider,
    make_emitter,
    summarise,
)


class FluidSession:
    """Starts, advances and cancels one simulation at a time."""

    def __init__(self, scene: SceneAdapter):
        self.scene = scene
        self._steps: Optional[Iterator[Progress]] = None
        self._start_frame = 1
        self._simulated: Optional[SimulationSettings] = None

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
        self.scene.create_fluid(
            FluidDisplay(
                cache_path=path,
                start_frame=settings.start_frame,
                frame_count=settings.frame_count,
                radius=display_radius(settings),
                shape=settings.particle_shape,
                colour=settings.colour,
                viewport_percent=settings.viewport_percent,
            )
        )
        self._start_frame = settings.start_frame
        self._simulated = job.settings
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

    def update_look(self, settings: SimulationSettings) -> None:
        """Apply the settings that change how an existing fluid is drawn."""
        radius = None
        if self._simulated:
            # The spacing is that of the fluid in the scene, not of the settings.
            self._simulated.particle_size = settings.particle_size
            radius = display_radius(self._simulated)
        self.scene.update_look(
            settings.colour, settings.particle_shape, settings.viewport_percent, radius
        )

    def show_guides(self, settings: SimulationSettings) -> None:
        self.scene.show_guides(
            {
                "emitter": make_emitter(settings).outline(),
                "container": make_collider(settings).outline(),
            }
        )
