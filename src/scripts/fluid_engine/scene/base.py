"""What the tool needs from a scene, whatever application provides it."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from ..settings import Vector
from .assets import Asset


@dataclass
class FluidDisplay:
    """How a cached fluid appears in the scene."""

    cache_path: str
    start_frame: int
    frame_count: int
    radius: float
    shape: str
    surface_smoothing: float
    surface_detail: float
    colour: Vector


class SceneAdapter(ABC):
    """The scene operations used by the session and the user interface."""

    @abstractmethod
    def cache_directory(self) -> str:
        """Folder in which to store particle caches."""

    @abstractmethod
    def create_fluid(self, display: FluidDisplay) -> None:
        """Add a fluid with one playable frame, replacing any existing fluid."""

    @abstractmethod
    def show_frame(self, frame: int, frames_done: int) -> None:
        """Make ``frames_done`` frames playable and move the timeline to ``frame``."""

    @abstractmethod
    def set_colour(self, colour: Vector) -> None:
        """Recolour the existing fluid, if there is one."""

    @abstractmethod
    def set_shape(self, shape: str, smoothing: float, detail: float) -> None:
        """Change how the existing fluid is drawn, if there is one."""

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
