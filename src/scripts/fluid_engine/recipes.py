"""Recipes: which liquids go into the container, and how they get there."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, NamedTuple, Type

import numpy as np

from .core.colliders import COLLIDERS, Collider
from .core.emitters import DISTRIBUTIONS, EMITTERS, Emitter
from .core.geometry import joined, ring
from .core.inflows import Block, Inflow, Spouts
from .settings import (
    COFFEE_ROASTS,
    FLUID_PRESETS,
    FluidPreset,
    SimulationSettings,
    Vector,
)

# Streams are as thick as they need to be to flow at about this speed.
POUR_SPEED = 6.0
MAX_POUR_SPEED = 14.0  # Faster than this is a jet, which would empty the cup.
NOZZLE_LENGTH = 0.25
# Share of the ideal narrowing to start a stream with. Streams slow their
# narrowing down later on, so with all of it they would overshoot.
NARROWING = 0.7

FOAM = FluidPreset(450.0, 2.0, 5.0, 0.0728, (1.0, 0.97, 0.92), 0.0)
CREMA = FluidPreset(550.0, 2.0, 5.0, 0.0728, (0.79, 0.53, 0.27), 0.0)


# What every drink starts from, besides its size and timing.
COFFEE_DRINK = dict(
    FLUID_PRESETS["Coffee"].values(),
    colour=COFFEE_ROASTS["Medium"],
    time_step=0.04,  # about real time at 24 frames per second
    swirl=0.5,
    display_as="Surface",
    materials="Blended",
    surface_smoothing=4,  # hides the grid on the thin streams
)


@dataclass(frozen=True)
class Ingredient:
    """One of the liquids in a recipe."""

    name: str
    preset: FluidPreset
    share: float  # of the total volume
    tint: float = 0.0  # from 0, the first liquid, to 1, the last one
    mobility: float = 1.0  # how readily it blends with the others


class Source(NamedTuple):
    """Something for the preview and the guides to draw."""

    ingredient: int
    outline: list
    pours: bool  # a stream, rather than a block that is there at the start


class ToolUse(NamedTuple):
    """Something that liquids are poured from, and when."""

    tool: str
    nozzles: List[Vector]
    radius: float  # of the widest stream that leaves it
    begin: float  # as in Stream
    end: float


class Recipe(ABC):
    """Describes a complete drink, whatever its size and level of detail."""

    # Settings that suit this recipe. They are applied when it is picked.
    suggestions: Dict[str, object] = {}
    summary = ""

    def __init__(self, settings: SimulationSettings):
        self.settings = settings

    @abstractmethod
    def ingredients(self) -> List[Ingredient]:
        """The liquids. Their shares add up to 1."""

    @abstractmethod
    def volume(self) -> float:
        """Of all the liquids together."""

    @abstractmethod
    def sources(self) -> List[Source]:
        """Where the liquids come from."""

    @abstractmethod
    def _inflows(self, counts: List[int]) -> List[Inflow]:
        """One for each ingredient, in the same order."""

    def spacing(self, count: int = 0) -> float:
        """Distance between neighbouring particles in the undisturbed fluid."""
        return (self.volume() / (count or self.settings.particle_count)) ** (1.0 / 3.0)

    def counts(self) -> List[int]:
        """Particles of each ingredient, which add up to exactly the total."""
        total = self.settings.particle_count
        shares = np.cumsum([item.share for item in self.ingredients()])
        edges = np.round(shares / shares[-1] * total).astype(int)
        return np.diff(edges, prepend=0).tolist()

    def inflows(self) -> List[Inflow]:
        return self._inflows(self.counts())

    def rushed(self) -> bool:
        """Whether there is too little time to pour everything."""
        return False

    def tools(self) -> List[ToolUse]:
        """What the liquids are poured from, in order of use."""
        return []

    def outline(self) -> list:
        """Everything in ``sources``, as one list of polylines."""
        return [line for source in self.sources() for line in source.outline]


class SingleLiquid(Recipe):
    """A block of one liquid that drops into the container."""

    suggestions = {"time_step": 0.01, "frame_count": 120, "swirl": 0.0}
    summary = "One liquid that drops in as a block."

    def emitter(self) -> Emitter:
        settings = self.settings
        return EMITTERS[settings.emitter_shape](
            settings.emitter_center,
            settings.emitter_radius,
            settings.emitter_height,
            DISTRIBUTIONS[settings.distribution](),
        )

    def ingredients(self):
        return [Ingredient("Liquid", own_liquid(self.settings), 1.0)]

    def volume(self):
        return self.emitter().volume

    def sources(self):
        return [Source(0, self.emitter().outline(), False)]

    def _inflows(self, counts):
        return [
            Block(0, counts[0], self.emitter(), self.settings.initial_velocity)
        ]


@dataclass(frozen=True)
class Stream:
    """How one ingredient is poured. Times are fractions of the whole shot."""

    nozzles: List[Vector]
    begin: float
    end: float
    direction: Vector = (0.0, -1.0, 0.0)
    tool: str = "Portafilter"


class Drink(Recipe):
    """Liquids that are poured into a cup, one after the other."""

    @abstractmethod
    def streams(self) -> List[Stream]:
        """One for each ingredient, in the same order."""

    def volume(self):
        volume = make_collider(self.settings).volume
        # Without walls there is no cup to fill, so assume the one it was.
        if not np.isfinite(volume):
            volume = np.pi * self.settings.container_radius**2
            volume *= self.settings.container_height
        return self.settings.cup_fill * volume

    def sources(self):
        sources = []
        for index, (stream, radius) in enumerate(zip(self.streams(), self._radii())):
            outline = []
            for nozzle in stream.nozzles:
                outline += joined(
                    ring(nozzle, radius, 0.0), ring(nozzle, radius, NOZZLE_LENGTH), 8
                )
            sources.append(Source(index, outline, True))
        return sources

    def tools(self):
        uses = {}
        for stream, radius in zip(self.streams(), self._radii()):
            use = uses.get(stream.tool)
            if use:
                radius, begin = max(radius, use.radius), min(stream.begin, use.begin)
            else:
                begin = stream.begin
            uses[stream.tool] = ToolUse(
                stream.tool, stream.nozzles, radius, begin, stream.end
            )
        return sorted(uses.values(), key=lambda use: use.begin)

    def portafilter(self) -> List[Vector]:
        """The two spouts below a portafilter, side by side over the cup."""
        (x, y, z), apart = self.settings.emitter_center, 0.35 * self._narrowest()
        return [(x - apart, y, z), (x + apart, y, z)]

    def jug(self) -> List[Vector]:
        """The lip of a milk jug, in front of the portafilter.

        It is held closer to the cup, which also keeps it out from under the
        machine, and makes the milk slip in rather than splash.
        """
        x, y, z = self.settings.emitter_center
        rim = self.settings.container_center[1] + self.settings.container_height
        y = rim + 0.4 * (y - rim) if y > rim else y
        return [(x, y, z + 0.45 * self._narrowest())]

    def _narrowest(self):
        return min(self.settings.container_radius, self.settings.container_top_radius)

    def _seconds(self):
        return self.settings.time_step * (self.settings.frame_count - 1)

    def _areas(self):
        """Squared radius of each stream, if it were to flow at a speed of 1."""
        return [
            item.share
            * self.volume()
            / ((stream.end - stream.begin) * self._seconds() * len(stream.nozzles))
            / np.pi
            for item, stream in zip(self.ingredients(), self.streams())
        ]

    def _radii(self):
        # Thicker streams would touch each other, or miss the cup.
        limit = 0.3 * self._narrowest()
        return [min((area / POUR_SPEED) ** 0.5, limit) for area in self._areas()]

    @staticmethod
    def _speed(area, radius):
        return area / radius**2

    def rushed(self):
        speeds = [self._speed(a, r) for a, r in zip(self._areas(), self._radii())]
        return max(speeds) > MAX_POUR_SPEED

    def _inflows(self, counts):
        seconds, spacing = self._seconds(), self.spacing()
        gravity = float(np.linalg.norm(self.settings.gravity))
        return [
            Spouts(
                index,
                count,
                stream.nozzles,
                stream.direction,
                radius,
                spacing,
                stream.begin * seconds,
                (stream.end - stream.begin) * seconds,
                # What a stream at this speed needs to keep its volume.
                NARROWING * gravity / (2.0 * self._speed(area, radius)),
            )
            for index, (count, stream, radius, area) in enumerate(
                zip(counts, self.streams(), self._radii(), self._areas())
            )
        ]


class Espresso(Drink):
    """Coffee from a portafilter, which ends with its crema."""

    suggestions = dict(COFFEE_DRINK, frame_count=200, cup_fill=0.3)
    summary = "Two streams from a portafilter, with crema on top."
    CREMA_SHARE = 0.15

    def ingredients(self):
        coffee = own_liquid(self.settings)
        return [
            Ingredient("Coffee", coffee, 1.0 - self.CREMA_SHARE),
            Ingredient("Crema", CREMA, self.CREMA_SHARE, 1.0, 0.1),
        ]

    def streams(self):
        return [
            Stream(self.portafilter(), 0.0, 0.6),
            Stream(self.portafilter(), 0.6, 0.75),
        ]


class MilkDrink(Drink):
    """Espresso and steamed milk, with a little microfoam."""

    INWARDS = (0.0, -1.0, -0.12)  # from the lip of the jug to the middle

    def ingredients(self):
        milk, foam = self.settings.milk_share, self.settings.foam_share
        return [
            Ingredient("Coffee", own_liquid(self.settings), 1.0 - milk),
            Ingredient("Milk", FLUID_PRESETS["Milk"], milk * (1.0 - foam), 1.0),
            Ingredient("Foam", FOAM, milk * foam, 1.0, 0.1),
        ]

    def _from_jug(self, begin, end):
        """The streams of milk and foam. Foam pours slowest, and comes last."""
        change = end - 0.4 * min(1.5 * self.settings.foam_share, 0.8)
        return [
            Stream(self.jug(), begin, change, self.INWARDS, "Milk jug"),
            Stream(self.jug(), change, end, self.INWARDS, "Milk jug"),
        ]


class FlatWhite(MilkDrink):
    """The milk is poured into the espresso."""

    suggestions = dict(
        COFFEE_DRINK, frame_count=300, cup_fill=0.5, milk_share=0.67, foam_share=0.15
    )
    summary = "Espresso from a portafilter, then milk and foam from a jug."

    def streams(self):
        return [Stream(self.portafilter(), 0.0, 0.32)] + self._from_jug(0.38, 0.86)


class Macchiato(MilkDrink):
    """The other way around, so that the portafilter does the mixing."""

    suggestions = dict(
        COFFEE_DRINK, frame_count=300, cup_fill=0.5, milk_share=0.7, foam_share=0.2
    )
    summary = "Milk and foam first, then espresso that is poured right through them."

    def streams(self):
        return [Stream(self.portafilter(), 0.56, 0.9)] + self._from_jug(0.04, 0.5)


def make_collider(settings: SimulationSettings) -> Collider:
    return COLLIDERS[settings.container_type](
        settings.container_center,
        settings.container_radius,
        settings.container_top_radius,
        settings.container_height,
    )


def own_liquid(settings: SimulationSettings) -> FluidPreset:
    """The liquid that the user sets up in the panel."""
    names = FluidPreset.__dataclass_fields__
    return FluidPreset(**{name: getattr(settings, name) for name in names})


RECIPES: Dict[str, Type[Recipe]] = {
    "Single liquid": SingleLiquid,
    "Espresso": Espresso,
    "Flat white": FlatWhite,
    "Macchiato": Macchiato,
}
# Every ingredient that can have a mesh and a material of its own, in the order
# of their tints. Coffee is the liquid that the user sets up.
FIXED_LIQUIDS = {"Crema": CREMA, "Milk": FLUID_PRESETS["Milk"], "Foam": FOAM}
INGREDIENT_NAMES = ("Coffee",) + tuple(FIXED_LIQUIDS)
FROTHY = ("Crema", "Foam")  # These have a matte finish.


def is_drink(name: str) -> bool:
    """Whether the recipe called ``name`` is poured into a cup."""
    return issubclass(RECIPES[name], Drink)


def has_milk(name: str) -> bool:
    return issubclass(RECIPES[name], MilkDrink)


def liquid_called(name: str, settings: SimulationSettings) -> FluidPreset:
    """The values of an ingredient, whichever recipe it is from."""
    return FIXED_LIQUIDS.get(name) or own_liquid(settings)


def make_recipe(settings: SimulationSettings) -> Recipe:
    return RECIPES[settings.recipe](settings)


def blended_colour(first: Vector, last: Vector, amount: float) -> Vector:
    """Colour of two liquids stirred together.

    Liquids absorb light rather than adding it up, so a little coffee colours a
    lot of milk. Averaging the logarithms comes close to that.
    """
    floor = 0.04  # Nothing is completely black.
    return tuple(
        max(a, floor) ** (1.0 - amount) * max(b, floor) ** amount
        for a, b in zip(first, last)
    )
