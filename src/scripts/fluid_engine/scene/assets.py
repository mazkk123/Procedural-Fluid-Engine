"""The coffee machine and cup models that come with the tool."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List

# <project>/src/scripts/fluid_engine/scene/assets.py
PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
)


@dataclass(frozen=True)
class Asset:
    """A model, its thumbnail and any settings that suit it."""

    name: str
    kind: str  # "cup" or "machine"; the scene holds one of each
    model: str
    thumbnail: str
    settings: Dict[str, object] = field(default_factory=dict)

    @property
    def model_path(self) -> str:
        path = os.path.join(PROJECT_ROOT, "artefacts", "MayaScene", self.model)
        return path.replace("\\", "/")

    @property
    def thumbnail_path(self) -> str:
        path = os.path.join(PROJECT_ROOT, "artefacts", "images", self.thumbnail)
        return path.replace("\\", "/")

    @property
    def available(self) -> bool:
        return os.path.isfile(self.model_path)


ASSETS: List[Asset] = [
    Asset(
        "Cup",
        "cup",
        "cup.obj",
        "cup.png",
        # Measured from the inside of the model.
        {
            "container_type": "Cup",
            "container_center": (0.367, -0.05, 0.347),
            "container_radius": 0.91,
            "container_top_radius": 1.32,
            "container_height": 3.5,
        },
    ),
    Asset("Mug", "cup", "mug.obj", "mug.png"),
    Asset("Glass", "cup", "glass.obj", "glass.png"),
    Asset("Machine 1", "machine", "coffee_machine.obj", "coffee_machine.png"),
    Asset(
        "Machine 2",
        "machine",
        "sec_coffee_machine.obj",
        "second_coffee_machine.PNG",
    ),
]


def assets_of_kind(kind: str) -> List[Asset]:
    return [asset for asset in ASSETS if asset.kind == kind]
