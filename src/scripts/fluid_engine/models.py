"""Models of the tools that a drink is poured from, and how they move.

They are built from the settings rather than loaded from a file, so that their
spouts always end exactly where the simulated liquid starts.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, NamedTuple, Sequence, Tuple, Type

import numpy as np

from .recipes import ToolUse, make_recipe
from .settings import SimulationSettings, Vector

SEGMENTS = 48


class Finish(NamedTuple):
    """How a part looks."""

    colour: Vector
    shine: float
    blur: float  # size of the highlights


FINISHES: Dict[str, Finish] = {
    "Steel": Finish((0.45, 0.46, 0.48), 0.9, 0.18),
    "Grip": Finish((0.03, 0.025, 0.02), 0.25, 0.3),
    "Grounds": Finish((0.08, 0.04, 0.02), 0.02, 0.6),
}


class Part(NamedTuple):
    """A mesh in the space of its model. Faces wind outwards."""

    name: str
    finish: str
    points: Tuple[Vector, ...]
    faces: Tuple[Tuple[int, ...], ...]


class Pose(NamedTuple):
    """Where a model is at a certain frame."""

    frame: float
    position: Vector
    tilt: float = 0.0  # degrees that it leans forward, towards -Z


class Model(NamedTuple):
    """Something to add to the scene. A single pose means it does not move."""

    name: str
    parts: Tuple[Part, ...]
    poses: Tuple[Pose, ...]


def _part(name, finish, points, faces) -> Part:
    points = tuple(tuple(float(v) for v in p) for p in points)
    return Part(name, finish, points, tuple(tuple(int(i) for i in f) for f in faces))


def _skin(rings: int, segments: int) -> list:
    """Faces between neighbouring rings of points, and over both ends."""
    faces = []
    for ring in range(rings - 1):
        for a in range(segments):
            b = (a + 1) % segments
            low, high = ring * segments, (ring + 1) * segments
            faces.append((low + a, low + b, high + b, high + a))
    last = (rings - 1) * segments
    faces.append(tuple(reversed(range(segments))))
    faces.append(tuple(last + a for a in range(segments)))
    return faces


def lathe(name: str, finish: str, profile: Sequence) -> Part:
    """Turn (radius, height) pairs around the Y axis.

    The profile runs from the bottom, up the outside. To hollow a shape out, let
    it carry on down the inside. Both of its ends are closed with a flat face.
    """
    angles = np.linspace(0.0, 2.0 * np.pi, SEGMENTS, endpoint=False)
    points = [
        (radius * np.sin(angle), height, radius * np.cos(angle))
        for radius, height in profile
        for angle in angles
    ]
    return _part(name, finish, points, _skin(len(profile), SEGMENTS))


def tube(name: str, finish: str, path, radii, segments: int = 20) -> Part:
    """A round bar along a path, which may not run along the X axis throughout."""
    path = np.asarray(path, dtype=float)
    ahead = np.gradient(path, axis=0)
    ahead /= np.linalg.norm(ahead, axis=1)[:, None]
    # Carry the first cross section along, so that the bar does not twist.
    side = np.cross(ahead[0], (1.0, 0.0, 0.0))
    points = []
    angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    for centre, direction, radius in zip(path, ahead, np.broadcast_to(radii, len(path))):
        side = side - np.dot(side, direction) * direction
        side /= np.linalg.norm(side)
        across = np.cross(side, direction)
        for angle in angles:
            offset = np.cos(angle) * across + np.sin(angle) * side
            points.append(centre + radius * offset)
    return _part(name, finish, points, _skin(len(path), segments))


def curve(points, count: int = 16) -> np.ndarray:
    """A smooth (Bezier) path that is pulled towards the points in between."""
    points = np.asarray(points, dtype=float)
    t = np.linspace(0.0, 1.0, count)[:, None, None]
    level = np.broadcast_to(points, (count,) + points.shape)
    while level.shape[1] > 1:
        level = (1.0 - t) * level[:, :-1] + t * level[:, 1:]
    return level[:, 0]


class Tool(ABC):
    """Builds the model of one tool. Its origin is where the liquid leaves it."""

    title = ""

    def __init__(
        self, settings: SimulationSettings, use: ToolUse, first: bool, last: bool
    ):
        self.settings = settings
        self.use = use
        self.first = first  # nothing else is poured before this
        self.last = last  # nothing else is poured after this
        self.unit = min(settings.container_radius, settings.container_top_radius)

    @abstractmethod
    def parts(self) -> List[Part]:
        """The meshes that it consists of."""

    @abstractmethod
    def poses(self) -> List[Pose]:
        """How it moves while the drink is made."""

    def model(self) -> Model:
        return Model(self.title, tuple(self.parts()), tuple(self.poses()))

    def _mouth(self) -> np.ndarray:
        return np.mean(self.use.nozzles, axis=0)

    def _floor(self) -> float:
        return self.settings.container_center[1]

    def _pose(self, time, position, tilt=0.0) -> Pose:
        """``time`` is a fraction of the whole shot."""
        frame = self.settings.start_frame + time * (self.settings.frame_count - 1)
        return Pose(
            round(float(frame), 2), tuple(float(p) for p in position), float(tilt)
        )


class Portafilter(Tool):
    """Basket, handle and two spouts. It steps aside for the other tools."""

    title = "Portafilter"

    def parts(self):
        unit = self.unit
        base, top, wide = 0.38 * unit, 0.72 * unit, 0.9 * unit
        basket = [
            (0.3 * wide, base - 0.06 * unit),
            (0.75 * wide, base),
            (0.97 * wide, base + 0.1 * unit),
            (wide, top),
            (1.07 * wide, top),
            (1.07 * wide, top + 0.05 * unit),
            (0.92 * wide, top + 0.05 * unit),
            (0.9 * wide, top - 0.1 * unit),
        ]
        grounds = [(0.89 * wide, top - 0.1 * unit), (0.87 * wide, top - 0.03 * unit)]
        parts = [
            lathe("basket", "Steel", basket),
            lathe("grounds", "Grounds", grounds),
        ]
        centre = self._mouth()
        for index, nozzle in enumerate(self.use.nozzles):
            x, _, z = np.subtract(nozzle, centre)
            # Wide enough to hide the start of the stream, without the two touching.
            radius = min(1.15 * self.use.radius, 0.95 * abs(x)) if x else self.use.radius
            path = curve([(0.3 * x, base, z), (x, base, z), (x, 0.2 * unit, z), (x, 0, z)])
            thickness = np.linspace(0.16 * unit, max(radius, 0.06 * unit), len(path))
            parts.append(tube("spout{}".format(index + 1), "Steel", path, thickness))
        level, start = 0.5 * (base + top), 0.9 * wide
        neck = [(0, level, start), (0, level - 0.02 * unit, start + 0.5 * unit)]
        parts.append(tube("neck", "Steel", neck, 0.09 * unit))
        along = np.array([0.0, 0.02, 0.1, 0.45, 0.8, 0.95, 1.0])
        grip = np.zeros((len(along), 3))
        grip[:, 1] = level - (0.02 + 0.12 * along) * unit
        grip[:, 2] = start + (0.45 + 1.35 * along) * unit
        thickness = np.array([0.1, 0.13, 0.14, 0.12, 0.16, 0.13, 0.06]) * unit
        parts.append(tube("handle", "Grip", grip, thickness))
        return parts

    def poses(self):
        here = self._mouth()
        # Straight out from under the machine first, and only then down.
        aside = here + np.array([-3.2, 0.0, 1.5]) * self.unit
        down = (aside[0], self._floor(), aside[2])
        places = ((0.005, here), (0.05, aside), (0.11, down))
        begin, end = self.use.begin, self.use.end
        poses = []
        if not self.first:
            poses += [self._pose(begin - wait, at) for wait, at in reversed(places)]
        if not self.last:
            poses += [self._pose(end + wait, at) for wait, at in places]
        return poses or [self._pose(0.0, here)]


class MilkJug(Tool):
    """A steaming jug that swings in, tips over, and is put back."""

    title = "Milk jug"
    SPOUT = 0.35  # length of the spout, relative to the radius

    def parts(self):
        wide, tall = self._size()
        neck, wall = 0.68 * wide, 0.05 * wide
        profile = [
            (0.9 * wide, 0.0),
            (0.98 * wide, 0.04 * tall),
            (wide, 0.15 * tall),
            (0.98 * wide, 0.35 * tall),
            (0.86 * wide, 0.55 * tall),
            (0.73 * wide, 0.72 * tall),
            (neck, 0.85 * tall),
            (0.7 * wide, 0.94 * tall),
            (0.74 * wide, tall),
        ]
        inside = [(r - wall, max(y, wall)) for r, y in reversed(profile)]
        body = lathe("body", "Steel", profile + inside)
        points = np.array(body.points)
        # Pull the front of the rim out into a spout.
        radius = np.hypot(points[:, 0], points[:, 2])
        front = np.clip(-points[:, 2] / radius, 0.0, 1.0) ** 6
        height = np.clip((points[:, 1] / tall - 0.6) / 0.4, 0.0, 1.0) ** 1.5
        points[:, 2] -= self.SPOUT * wide * front * height
        # The origin is at the tip of the spout, so that the jug tips around it.
        tip = points[:, 2].min()
        points -= (0.0, tall, tip)
        back = lambda r, y: (0.0, y * tall - tall, r * wide - tip)  # noqa: E731
        handle = curve(
            [back(0.68, 0.84), back(1.35, 1.0), back(1.6, 0.6), back(0.95, 0.25)], 24
        )
        return [
            _part(body.name, body.finish, points, body.faces),
            tube("handle", "Steel", handle, 0.08 * wide),
        ]

    def _size(self):
        """Widest radius and height. This just fits between a cup and a machine."""
        return 0.6 * self.unit, 1.5 * self.unit

    def poses(self):
        unit, lip = self.unit, self._mouth()
        begin, end = self.use.begin, self.use.end
        x, _, z = self.settings.container_center
        ready = lip + np.array([0.3, 0.3, 2.2]) * unit
        rest = (x + 3.0 * unit, self._floor() + self._size()[1], z + 2.4 * unit)
        full, empty = self._tilts(lip)
        return [
            self._pose(begin - 0.1, rest),
            self._pose(begin - 0.045, ready, 50.0),
            self._pose(begin, lip, full),
            self._pose(end, lip, empty),
            self._pose(end + 0.045, ready, 50.0),
            self._pose(end + 0.1, rest),
        ]

    def _tilts(self, lip):
        """Angle at the first and the last drop."""
        settings = self.settings
        # Tip it far enough to keep its belly off the near side of the rim.
        rim = self._floor() + settings.container_height
        edge = settings.container_center[2] + 1.2 * settings.container_top_radius
        clear = np.degrees(np.arctan2(edge - lip[2], lip[1] - rim))
        full = float(np.clip(clear + 5.0, 60.0, 82.0))
        return full, full + 8.0


TOOLS: Dict[str, Type[Tool]] = {"Portafilter": Portafilter, "Milk jug": MilkJug}


def make_models(settings: SimulationSettings) -> List[Model]:
    """Models of everything that the recipe pours from, if it pours at all."""
    uses = make_recipe(settings).tools()
    return [
        TOOLS[use.tool](settings, use, use is uses[0], use is uses[-1]).model() for use in uses
    ]
