"""The froth that forms where a stream hits a drink."""
import os

import fake_maya
import numpy as np
import pytest

from fluid_engine.cache import CacheReader
from fluid_engine.core.bubbles import Bubbles
from fluid_engine.core.colliders import COLLIDERS
from fluid_engine.recipes import RECIPES, make_collider
from fluid_engine.representations import REPRESENTATIONS, DisplayOptions
from fluid_engine.session import FluidSession
from fluid_engine.settings import SimulationSettings
from fluid_engine.simulation import SimulationJob, summarise

SPACING, DURATION = 0.1, 0.04
LEVEL = 0.95  # of the topmost particles


def cup():
    return COLLIDERS["Cup"]((0.0, 0.0, 0.0), 1.0, 1.0, 4.0)


def pool():
    grid = np.stack(np.indices((20, 10, 20)), -1).reshape(-1, 3) + 0.5
    grid = grid * SPACING - (1.0, 0.0, 1.0)
    return grid[np.hypot(grid[:, 0], grid[:, 2]) < 0.95]


def scene(pouring):
    """A pool that is at rest, and a stream into the middle of it."""
    still = pool()
    if not pouring:
        return still, np.zeros_like(still)
    heights = np.arange(0.8, 3.0, 0.25 * SPACING)
    stream = np.column_stack((0.0 * heights, heights, 0.0 * heights))
    velocities = np.zeros((len(still) + len(stream), 3))
    velocities[len(still) :, 1] = -8.0
    return np.concatenate((still, stream)), velocities


def frothy(frames=50):
    bubbles = Bubbles(SPACING, cup())
    for _ in range(frames):
        bubbles.advance(*scene(True), DURATION)
    return bubbles


def test_only_a_stream_makes_bubbles():
    still = Bubbles(SPACING, cup())
    for _ in range(20):
        still.advance(*scene(False), DURATION)
    assert not len(still.alive)
    still.advance(np.empty((0, 3)), np.empty((0, 3)), DURATION)
    assert len(frothy().alive) > 100


def test_bubbles_rise_float_and_pop():
    bubbles = frothy()
    deepest = bubbles.positions[bubbles.alive, 1].min()
    assert deepest < LEVEL - 0.2
    before = len(bubbles.alive)
    for _ in range(100):
        bubbles.advance(*scene(False), DURATION)
    alive = bubbles.alive
    assert 0 < len(alive) < before
    heights = bubbles.positions[alive, 1] - 0.5 * SPACING - LEVEL
    assert np.abs(heights).max() < 0.06  # all of them float by now
    assert np.hypot(*bubbles.positions[alive][:, [0, 2]].T).max() < 1.0
    for _ in range(1500):
        bubbles.advance(*scene(False), DURATION)
    assert len(bubbles.alive) < 0.05 * before


def test_floating_bubbles_hardly_overlap():
    bubbles = frothy()
    for _ in range(50):
        bubbles.advance(*scene(False), DURATION)
    alive = bubbles.alive
    flat, sizes = bubbles.positions[alive][:, [0, 2]], bubbles.sizes[alive]
    gaps = np.linalg.norm(flat[:, None] - flat[None], axis=2)
    overlap = 1.0 - gaps / (sizes[:, None] + sizes[None])
    overlap = overlap[np.triu_indices(len(alive), 1)]
    assert np.count_nonzero(overlap > 0.5) < 0.1 * len(alive)


def test_a_place_is_empty_before_it_is_used_again():
    bubbles = Bubbles(SPACING, cup())
    for _ in range(80):
        before = bubbles.positions.copy()
        bubbles.advance(*scene(True), DURATION)
        moved = np.linalg.norm(bubbles.positions - before, axis=1)
        assert not (moved > 0.7).any()  # NaN compares as false


def test_the_same_drink_has_the_same_bubbles():
    np.testing.assert_array_equal(frothy(20).positions, frothy(20).positions)


@pytest.mark.parametrize("recipe", RECIPES)
def test_drinks_come_with_bubbles(recipe, tmp_path):
    settings = SimulationSettings(recipe=recipe, particle_count=400)
    for name, value in RECIPES[recipe].suggestions.items():
        setattr(settings, name, value)
    settings.frame_count = 60 if recipe != "Single liquid" else 3
    job = SimulationJob(settings, str(tmp_path / "drink.npy"))
    for _ in job.run():
        pass
    files = sorted(os.listdir(str(tmp_path)))
    size = sum(os.path.getsize(str(tmp_path / name)) for name in files)
    assert summarise(settings).cache_bytes == pytest.approx(size, abs=300)
    if recipe == "Single liquid":
        assert files == ["drink.npy"] and not job.bubble_path
        return
    cached = CacheReader(job.bubble_path).sample(59, 60)
    shown = cached[np.isfinite(cached[:, 3])]
    assert len(shown) > 20
    assert make_collider(settings).contains(shown[:, :3]).all()


def test_amount_and_size_change_only_what_is_shown():
    cached = np.column_stack((np.zeros((100, 3)), np.full(100, 0.02)))
    build = REPRESENTATIONS["Bubbles"]().build
    for percent, size in ((100, 1.0), (40, 2.0)):
        mesh = build(cached, DisplayOptions(1.0, radius=size, percent=percent))
        assert len(mesh.points) == percent * 12
        reach = np.linalg.norm(mesh.points, axis=1)
        np.testing.assert_allclose(reach, 0.02 * size)
        assert mesh.tints is None
    assert not len(build(cached, DisplayOptions(1.0, percent=0)).points)


def test_bubbles_in_maya(monkeypatch, tmp_path):
    cmds = fake_maya.install(monkeypatch, tmp_path)
    from fluid_engine.scene.maya_scene import MayaScene

    scene, session = MayaScene(), None
    settings = SimulationSettings(recipe="Espresso", particle_count=200)
    for name, value in RECIPES["Espresso"].suggestions.items():
        setattr(settings, name, value)
    settings.frame_count = 24
    session = FluidSession(scene)
    session.start(settings)
    while session.tick():
        pass
    name, attrs = "coffeeWorks_bubbles", cmds.attrs
    assert attrs[name + ".visibility"]
    assert attrs[name + "_cache.cacheFile"].endswith("_bubbles.npy")
    assert attrs[name + "_cache.cachedFrames"] == 24
    assert attrs[name + "_cache.displayAs"] == 2
    assert attrs[name + "_cache.displayPercent"] == 75
    assert cmds.links[name + "_material.transparency"] == name + "_clarity.outColor"
    settings.bubble_size, settings.bubbles = 1.5, 0.0
    scene.update_look(settings)
    assert attrs[name + "_cache.particleRadius"] == 1.5
    assert not attrs[name + ".visibility"]
    settings.bubbles, settings.display_as = 0.5, "Particles"
    scene.update_look(settings)
    assert not attrs[name + ".visibility"]
    assert scene.delete_fluid() and cmds.nodes == {}
