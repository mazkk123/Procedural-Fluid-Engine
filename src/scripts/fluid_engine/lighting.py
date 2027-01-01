"""Light rigs: ready-made lighting that fits itself around the setup."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Type

import numpy as np

from .settings import SimulationSettings, Vector
from .simulation import make_collider, make_emitter


@dataclass
class Light:
    """One light, pointing at the subject."""

    name: str
    kind: str  # "spot" or "directional"
    position: Vector
    rotation: Vector  # degrees, for a light that points down -Z at rest
    intensity: float
    colour: Vector
    cone: float = 60.0  # full angle of a spot light, in degrees
    softness: float = 0.0  # size of a spot light; bigger blurs the shadows


def aim(position, target) -> Vector:
    """Rotation that turns something facing -Z from ``position`` to ``target``."""
    x, y, z = np.subtract(target, position)
    distance = max(float(np.linalg.norm((x, y, z))), 1e-9)
    pitch = np.degrees(np.arcsin(np.clip(y / distance, -1.0, 1.0)))
    yaw = np.degrees(np.arctan2(-x, -z)) if abs(x) + abs(z) > 1e-9 else 0.0
    return float(pitch), float(yaw), 0.0


def tint(warmth: float) -> Vector:
    """Light colour from cool blue (-1) through white (0) to warm orange (1)."""
    end = (1.0, 0.72, 0.42) if warmth > 0.0 else (0.6, 0.78, 1.0)
    return tuple(1.0 + abs(warmth) * (channel - 1.0) for channel in end)


class LightRig(ABC):
    """A set of lights around a subject with a centre and a size."""

    def __init__(self, centre, size: float, brightness=1.0, warmth=0.0, angle=0.0):
        self.centre = np.asarray(centre, dtype=float)
        self.size = float(size)
        self.brightness = float(brightness)
        self.warmth = float(warmth)
        self.angle = float(angle)

    @abstractmethod
    def lights(self) -> List[Light]:
        """The lights that make up the rig."""

    def _light(self, name, kind, around, height, intensity, **options) -> Light:
        """A light ``around`` degrees from the front and ``height`` above level."""
        turn, lift = np.radians(around + self.angle), np.radians(height)
        direction = np.array(
            [np.sin(turn) * np.cos(lift), np.sin(lift), np.cos(turn) * np.cos(lift)]
        )
        position = self.centre + 2.5 * self.size * direction
        return Light(
            name,
            kind,
            tuple(float(p) for p in position),
            aim(position, self.centre),
            intensity * self.brightness,
            options.pop("colour", tint(self.warmth)),
            **options
        )


class StudioRig(LightRig):
    """Key, fill and rim light: the classic three-point setup."""

    def lights(self):
        soft = 0.3 * self.size
        return [
            self._light("key", "spot", 40, 40, 1.0, softness=soft),
            self._light("fill", "spot", -50, 15, 0.35, softness=2 * soft),
            self._light("rim", "spot", 180, 45, 0.8, softness=0.5 * soft),
        ]


class SunRig(LightRig):
    """Hard sunlight, with a little blue light from the opposite sky."""

    def lights(self):
        return [
            self._light("sun", "directional", 50, 50, 1.1),
            self._light(
                "sky", "directional", -130, 60, 0.25, colour=(0.6, 0.78, 1.0)
            ),
        ]


class SpotlightRig(LightRig):
    """A single narrow light from above, for a dramatic look."""

    def lights(self):
        soft = 0.1 * self.size
        return [
            self._light("spot", "spot", 20, 70, 1.4, cone=35.0, softness=soft),
            self._light("rim", "spot", 180, 30, 0.3, softness=soft),
        ]


LIGHT_RIGS: Dict[str, Type[LightRig]] = {
    "Studio": StudioRig,
    "Sunlight": SunRig,
    "Spotlight": SpotlightRig,
}


def make_lights(settings: SimulationSettings) -> List[Light]:
    """The chosen rig, placed to light both the container and the emitter."""
    outlines = make_collider(settings).outline() + make_emitter(settings).outline()
    points = np.concatenate(outlines)
    low, high = points.min(axis=0), points.max(axis=0)
    rig = LIGHT_RIGS[settings.light_rig](
        0.5 * (low + high),
        float(np.linalg.norm(high - low)),
        settings.light_brightness,
        settings.light_warmth,
        settings.light_angle,
    )
    return rig.lights()
