"""Bubbles: air that is dragged under, rises, floats as froth and pops."""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from .colliders import Collider
from .neighbours import GridSearch


class SecondaryParticles(ABC):
    """Things that the fluid carries along, without being affected by them.

    There is room for a fixed number. Those that do not exist are NaN, and each
    keeps its place, so that motion can be blended between frames.
    """

    def __init__(self, capacity: int):
        self.positions = np.full((capacity, 3), np.nan)
        self.sizes = np.full(capacity, np.nan)

    @property
    def alive(self) -> np.ndarray:
        return np.flatnonzero(np.isfinite(self.sizes))

    def advance(self, fluid, velocities, duration: float) -> None:
        """Move on by one frame, given the fluid at the end of it."""
        # A place stays empty for a frame, or things would seem to jump across.
        vacant = np.flatnonzero(~np.isfinite(self.sizes))
        self._advance(np.asarray(fluid), np.asarray(velocities), float(duration))
        self._add(vacant, np.asarray(fluid), np.asarray(velocities), float(duration))

    def _remove(self, index) -> None:
        self.positions[index] = np.nan
        self.sizes[index] = np.nan

    @abstractmethod
    def _advance(self, fluid, velocities, duration) -> None:
        """Move or remove what there is."""

    @abstractmethod
    def _add(self, vacant, fluid, velocities, duration) -> None:
        """Put new ones in some of the ``vacant`` places."""


class _Pool:
    """The fluid in the container as a height field, and how it flows."""

    def __init__(self, points, velocities, cell: float, lift: float):
        self.cell = cell
        self.low = points.min(axis=0) - 1.5 * cell
        where = self._cells(points)
        self.shape = where.max(axis=0) + 2
        columns = where[:, 0] * self.shape[2] + where[:, 2]
        count = self.shape[0] * self.shape[2]
        tops = np.full(count, -np.inf)
        np.maximum.at(tops, columns, points[:, 1])
        filled = np.isfinite(tops)
        weight = filled.reshape(self.shape[0], self.shape[2]).astype(float)
        total = np.where(filled, tops, 0.0).reshape(weight.shape)
        for _ in range(3):
            weight, total = self._blurred(weight), self._blurred(total)
        mean = total.sum() / weight.sum()
        ready = weight > 1e-3
        self.heights = np.where(ready, total / np.where(ready, weight, 1.0), mean)
        self.heights += lift

        keys = self._keys(where)
        size = int(np.prod(self.shape))
        number = np.maximum(np.bincount(keys, minlength=size), 1)
        self.flow = np.column_stack(
            [np.bincount(keys, velocities[:, a], size) / number for a in range(3)]
        )

    def _cells(self, points):
        return np.floor((points - self.low) / self.cell).astype(np.int64)

    def _keys(self, cells):
        return (cells[:, 0] * self.shape[1] + cells[:, 1]) * self.shape[2] + cells[:, 2]

    @staticmethod
    def _blurred(field):
        for axis in (0, 1):
            edge = np.pad(field, [(1, 1) if a == axis else (0, 0) for a in (0, 1)])
            sides = np.take(edge, range(2, edge.shape[axis]), axis)
            sides = sides + np.take(edge, range(edge.shape[axis] - 2), axis)
            field = 0.5 * field + 0.25 * sides
        return field

    def surface(self, points):
        """Height of the surface above or below each of ``points``."""
        place = (points[:, [0, 2]] - self.low[[0, 2]]) / self.cell - 0.5
        place = np.clip(place, 0.0, np.array(self.heights.shape) - 1.001)
        whole = place.astype(np.int64)
        (x, z), (i, j) = (place - whole).T, whole.T
        near = self.heights[i, j] * (1.0 - z) + self.heights[i, j + 1] * z
        far = self.heights[i + 1, j] * (1.0 - z) + self.heights[i + 1, j + 1] * z
        return near * (1.0 - x) + far * x

    def current(self, points):
        """Average velocity of the fluid around each of ``points``."""
        cells = np.clip(self._cells(points), 0, self.shape - 1)
        return self.flow[self._keys(cells)]


class Bubbles(SecondaryParticles):
    """Round bubbles. Their size is a radius in units of the scene."""

    CAPACITY = 6000
    # Born for every unit of volume that falls in.
    PER_VOLUME = 1000.0
    RADIUS, SPREAD = 0.021, 0.55  # most are tiny, and a few are large
    SMALLEST, LARGEST = 0.009, 0.085
    DEPTH = 0.5  # how far the stream drags them under
    RISE = 22.0  # speed per unit of radius, as large ones rise faster
    LIFETIME = 9.0  # seconds that one of the usual radius floats
    FLOATING = 0.3  # share of the radius that their middle is above the surface
    # What falls at this share of the top speed has not landed yet.
    FALLING, SLOWEST_FALL = 0.45, 1.5
    STEPS = 2
    SQUEEZES = 6  # rounds of pushing overlapping ones apart
    TOUCHING = 0.95  # share of their distance, as froth sticks together a little
    CLUMPING = 0.6  # speed at which floating neighbours draw together

    def __init__(self, spacing: float, collider: Collider, seed: int = 0):
        """``spacing`` is the distance between the particles of the fluid."""
        super().__init__(self.CAPACITY)
        self.spacing = float(spacing)
        self.collider = collider
        self._random = np.random.default_rng(seed)
        self._afloat = np.zeros(self.CAPACITY, dtype=bool)
        self._pool = None
        self._landing = np.empty((0, 3))

    def _survey(self, fluid, velocities, duration):
        """Tell the drink and the streams that still fall into it apart."""
        self._pool, self._landing = None, np.empty((0, 3))
        if not len(fluid):
            return
        down = -velocities[:, 1]
        top = np.percentile(down, 99.5)
        falling = down > max(self.FALLING * top, self.SLOWEST_FALL)
        if np.count_nonzero(~falling) < 20:
            return
        cell = max(1.5 * self.spacing, 0.1)
        self._pool = _Pool(
            fluid[~falling], velocities[~falling], cell, 0.5 * self.spacing
        )
        streams = fluid[falling]
        heights = streams[:, 1] - self._pool.surface(streams)
        self._landing = streams[np.abs(heights) < 0.5 * duration * down[falling]]

    def _advance(self, fluid, velocities, duration):
        self._survey(fluid, velocities, duration)
        alive = self.alive
        if self._pool is None or not len(alive):
            return
        places, sizes = self.positions[alive], self.sizes[alive]
        afloat, step = self._afloat[alive], duration / self.STEPS
        for _ in range(self.STEPS):
            speeds = self._pool.current(places)
            speeds[:, 1] += self.RISE * sizes
            places += step * speeds
            level = self._pool.surface(places) + self.FLOATING * sizes
            afloat = places[:, 1] >= level - np.where(afloat, 0.1, 0.0)
            places[afloat, 1] = level[afloat]
            self._crowd(places, sizes, afloat, step)
            self.collider.collide(places, speeds, float(np.median(sizes)), 0.0)
        self.positions[alive], self._afloat[alive] = places, afloat
        # Large ones have a thinner skin for their size, and go first.
        life = self.LIFETIME * (self.RADIUS / sizes) ** 0.7
        chance = np.where(afloat, 1.0 - np.exp(-duration / life), 0.0)
        popped = alive[self._random.random(len(alive)) < chance]
        self._remove(popped)
        self._afloat[popped] = False

    def _crowd(self, places, sizes, afloat, step):
        """Floating bubbles draw each other in, but do not overlap."""
        index = np.flatnonzero(afloat)
        if len(index) < 2:
            return
        flat = places[index] * (1.0, 0.0, 1.0)
        radii = sizes[index]
        pairs = GridSearch(2.5 * radii.max()).find(flat)
        if not len(pairs):
            return
        first, second = pairs.first, pairs.second
        reach = radii[first] + radii[second]
        # Shared by size, as large bubbles are harder to push around.
        share = radii[second] ** 2 / (radii[first] ** 2 + radii[second] ** 2)
        pull = step * self.CLUMPING * radii.mean() / self.SQUEEZES
        flat = flat[:, [0, 2]]
        for _ in range(self.SQUEEZES):
            offset = flat[first] - flat[second]
            distance = np.maximum(np.hypot(offset[:, 0], offset[:, 1]), 1e-6)
            gap = distance - self.TOUCHING * reach
            apart = np.where(gap < reach, -np.minimum(pull, gap), 0.0)
            move = np.where(gap > 0.0, apart, -gap) / distance
            # Many neighbours at once would otherwise push much too far.
            crowd = np.bincount(first, gap < 0.0, len(index))
            crowd += np.bincount(second, gap < 0.0, len(index))
            crowd = np.maximum(1.0, 0.4 * crowd)
            for axis in (0, 1):
                along = move * offset[:, axis]
                change = np.bincount(first, share * along, len(index))
                change -= np.bincount(second, (1.0 - share) * along, len(index))
                flat[:, axis] += change / crowd
        places[index, 0], places[index, 2] = flat.T

    def _add(self, vacant, fluid, velocities, duration):
        if self._pool is None or not len(self._landing):
            return
        volume = len(self._landing) * self.spacing**3
        count = self._random.poisson(self.PER_VOLUME * volume)
        places = vacant[:count]
        count = len(places)
        origin = self._landing[self._random.integers(len(self._landing), size=count)]
        origin = origin + self._random.normal(0.0, 0.1, (count, 3))
        sizes = self._random.lognormal(np.log(self.RADIUS), self.SPREAD, count)
        sizes = np.clip(sizes, self.SMALLEST, self.LARGEST)
        depth = self._random.uniform(0.1, 1.0, count) * self.DEPTH
        origin[:, 1] = self._pool.surface(origin) - depth
        if count:
            self.collider.collide(origin, np.zeros((count, 3)), self.LARGEST, 0.0)
        self.positions[places], self.sizes[places] = origin, sizes
