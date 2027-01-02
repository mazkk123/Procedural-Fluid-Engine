"""What the tool needs from a scene, whatever application provides it."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..lighting import Light
from ..models import Model
from ..settings import SimulationSettings, Vector
from .assets import Asset


@dataclass
class FluidPart:
    """One of several liquids: a range of the particles in the cache."""

    name: str
    first: int
    count: int


@dataclass
class FluidCache:
    """A cached fluid, and what is needed to play it back."""

    path: str
    start_frame: int
    frame_count: int
    spacing: float  # distance between particles
    parts: List[FluidPart] = field(default_factory=list)
    bubbles: str = ""  # path of a cache with their sizes, if there are any


class SceneAdapter(ABC):
    """The scene operations used by the session and the user interface."""

    @abstractmethod
    def cache_directory(self) -> str:
        """Folder in which to store particle caches."""

    @abstractmethod
    def create_fluid(self, cache: FluidCache, settings: SimulationSettings) -> None:
        """Add a fluid with one playable frame, replacing any existing fluid."""

    @abstractmethod
    def show_frame(self, frame: int, frames_done: int) -> None:
        """Make ``frames_done`` frames playable and move the timeline to ``frame``."""

    @abstractmethod
    def update_look(self, settings: SimulationSettings) -> None:
        """Restyle the existing fluid, if there is one, without simulating."""

    @abstractmethod
    def copy_mesh(self) -> str:
        """Copy the fluid, as it is on this frame, to an ordinary mesh.

        Returns what it is called. Raises RuntimeError without a fluid.
        """

    @abstractmethod
    def create_lights(self, lights: List[Light]) -> None:
        """Add lights, replacing any that were created before."""

    @abstractmethod
    def has_lights(self) -> bool:
        """Whether the lights from ``create_lights`` are still there."""

    @abstractmethod
    def delete_lights(self) -> bool:
        """Remove the lights. Returns False if there were none."""

    @abstractmethod
    def create_models(self, models: List[Model]) -> None:
        """Add models and animate them, replacing any that were created before."""

    @abstractmethod
    def has_models(self) -> bool:
        """Whether the models from ``create_models`` are still there."""

    @abstractmethod
    def delete_models(self) -> bool:
        """Remove the models. Returns False if there were none."""

    @abstractmethod
    def delete_fluid(self) -> bool:
        """Remove the fluid. Returns False if there was none."""

    @abstractmethod
    def load_asset(self, asset: Asset) -> None:
        """Import a model, replacing any previous one of the same kind."""

    @abstractmethod
    def show_guides(self, guides: Dict[str, list]) -> None:
        """Draw named sets of polylines, replacing any existing guides."""

    @abstractmethod
    def hide_guides(self) -> None:
        """Remove the guides."""

    @abstractmethod
    def selection_bounds(self) -> Optional[Tuple[Vector, Vector]]:
        """Minimum and maximum corner of the selection, or None."""
