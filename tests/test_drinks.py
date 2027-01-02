import numpy as np
import pytest

from fluid_engine.cache import CacheReader
from fluid_engine.core.inflows import Inflow, Spouts
from fluid_engine.core.solver import SPHSolver
from fluid_engine.core.surfacing import SurfaceNets
from fluid_engine.recipes import RECIPES, Drink, Recipe, blended_colour, make_recipe
from fluid_engine.representations import REPRESENTATIONS, DisplayOptions
from fluid_engine.session import FluidSession
from fluid_engine.settings import SimulationSettings
from fluid_engine.simulation import make_solver, summarise

DRINKS = ["Espresso", "Flat white", "Macchiato"]


def drink(name, **options):
    settings = SimulationSettings(recipe=name)
    for key, value in dict(RECIPES[name].suggestions, **options).items():
        setattr(settings, key, value)
    return settings


@pytest.mark.parametrize("base", [Recipe, Drink, Inflow])
def test_base_classes_are_abstract(base):
    with pytest.raises(TypeError, match="abstract"):
        base(None)


@pytest.mark.parametrize("name", RECIPES)
@pytest.mark.parametrize("count", [100, 777, 5000])
def test_recipes_add_up(name, count):
    settings = drink(name, particle_count=count)
    recipe = make_recipe(settings)
    assert sum(item.share for item in recipe.ingredients()) == pytest.approx(1)
    assert sum(recipe.counts()) == count and min(recipe.counts()) > 0
    summary = summarise(settings)
    assert not summary.problems
    if name in DRINKS:
        assert summary.fill == pytest.approx(settings.cup_fill)


@pytest.mark.parametrize("count,radius", [(1, 0.01), (50, 0.05), (997, 0.3)])
def test_spouts_release_everything_in_time(count, radius):
    spouts = Spouts(
        0, count, [(-1, 5, 0), (1, 5, 0)], (0, -2, 0), radius, 0.1, begin=1, duration=2
    )
    assert len(spouts.release(0.9)[0]) == 0
    total, lowest = 0, 5.0
    for time in np.arange(1.0, 3.001, 0.05):
        positions, velocities = spouts.release(time)
        total += len(positions)
        if len(positions):
            assert (velocities[:, 1] < 0).all()
            assert (np.abs(np.abs(positions[:, 0]) - 1) <= radius + 1e-9).all()
            lowest = min(lowest, positions[:, 1].min())
    assert total == count and len(spouts.release(99)[0]) == 0
    # New particles start at the nozzle, no further on than one step of flow.
    assert lowest >= 5 + 0.05 * spouts.velocity[1] - 1e-9


def run(settings, solver_type=None):
    solver = make_solver(settings, solver_type)
    for _ in range(settings.frame_count - 1):
        list(solver.advance())
    return solver


def test_flat_white():
    settings = drink("Flat white", particle_count=1000)
    solver = run(settings)
    recipe = make_recipe(settings)
    assert sorted(solver.rows) == list(range(1000))
    assert np.bincount(solver.kinds).tolist() == recipe.counts()
    # Milk is neither made nor lost, however much it is stirred in.
    milk = sum(recipe.counts()[1:])
    assert solver.tints.sum() == pytest.approx(milk)
    assert 0 <= solver.tints.min() and solver.tints.max() <= 1
    # The coffee has turned milky, and the foam is white and on top.
    coffee, _, foam = (solver.tints[solver.kinds == kind] for kind in range(3))
    assert coffee.mean() > 0.3 and foam.mean() > 0.8
    heights = [np.median(solver.positions[solver.kinds == k, 1]) for k in range(3)]
    assert heights[2] > max(heights[:2]) + 0.4
    level = settings.container_center[1] + summarise(settings).level
    assert np.percentile(solver.positions[:, 1], 98) == pytest.approx(level, abs=0.3)


@pytest.mark.parametrize("light", [True, False])
def test_light_liquid_floats_on_a_heavy_one(light):
    """Starting side by side, foam ends up on top because of its weight."""
    settings = drink("Flat white", particle_count=1200, blending=0.0)
    solver = make_solver(settings)
    if not light:
        solver.liquids.density[2] = solver.liquids.density[0]
    spacing = solver.spacing
    axis = (np.arange(9) - 4) * spacing
    block = np.stack(np.meshgrid(axis, axis, axis), axis=-1).reshape(-1, 3)
    block += np.random.default_rng(0).uniform(-0.1, 0.1, block.shape) * spacing
    foam = block[:, 0] < 0
    block += np.add(settings.container_center, (0, 5 * spacing, 0))
    solver.inflows, solver.rows = [], np.empty(0, int)
    solver.positions = solver.velocities = np.empty((0, 3))
    solver.kinds, solver.tints = np.empty(0, int), np.empty(0)
    solver.densities = solver.turbulence = np.empty(0)
    solver.add(block[foam], (0, 0, 0), 2)
    solver.add(block[~foam], (0, 0, 0), 0)
    for _ in range(50):
        list(solver.advance())
    heights = [np.median(solver.positions[solver.kinds == k, 1]) for k in (2, 0)]
    assert (heights[0] - heights[1] > 0.3) == light
    assert set(solver.tints) == {0.0, 1.0}  # nothing blends at a rate of zero


def test_turbo_solver_matches_the_plain_one_with_several_liquids():
    pytest.importorskip("numba")
    from fluid_engine.core.turbo import TurboSPHSolver

    # A short and shallow pour, so that every liquid gets to meet the others.
    settings = drink("Flat white", particle_count=800, frame_count=50, cup_fill=0.2)
    settings.emitter_center = (0.367, 1.0, 0.347)
    plain, turbo = (make_solver(settings, t) for t in (SPHSolver, TurboSPHSolver))
    largest = 0.0
    for _ in range(30):
        list(plain.advance()), list(turbo.advance())
        np.testing.assert_array_equal(turbo.rows, plain.rows)
        largest = max(largest, np.abs(turbo.tints - plain.tints).max())
    assert len(np.unique(plain.kinds)) > 1
    assert np.count_nonzero((plain.tints > 0.01) & (plain.tints < 0.99)) > 20
    assert largest < 1e-6
    np.testing.assert_allclose(turbo.positions, plain.positions, atol=1e-6)


def test_surface_takes_the_tint_of_what_is_near():
    axis = (np.arange(8) + 0.5) * 0.1
    points = np.stack(np.meshgrid(axis, axis, axis), axis=-1).reshape(-1, 3)
    tints = (points[:, 1] > 0.4).astype(float)
    surface = SurfaceNets().build(points, 0.1, tints)
    assert len(surface.tints) == len(surface.points)
    height = surface.points[:, 1]
    np.testing.assert_allclose(surface.tints[height < 0.15], 0, atol=1e-9)
    np.testing.assert_allclose(surface.tints[height > 0.65], 1, atol=1e-9)
    middle = surface.tints[np.abs(height - 0.4) < 0.05]
    assert 0.2 < middle.min() and middle.max() < 0.8


@pytest.mark.parametrize("name", REPRESENTATIONS)
def test_particles_that_are_still_to_come_are_not_shown(name):
    particles = np.full((6, 4), np.nan)
    options = DisplayOptions(spacing=1.0, radius=0.5)
    assert len(REPRESENTATIONS[name]().build(particles, options).points) == 0
    particles[3] = (1, 2, 3, 0.25)
    mesh = REPRESENTATIONS[name]().build(particles, options)
    np.testing.assert_allclose(mesh.points.mean(axis=0), (1, 2, 3), atol=0.02)
    np.testing.assert_allclose(mesh.tints, 0.25)


def test_session_caches_every_liquid(scene):
    settings = drink("Flat white", particle_count=200, frame_count=24, cup_fill=0.05)
    session = FluidSession(scene)
    session.start(settings)
    while session.tick():
        pass
    parts = scene.fluid.parts
    assert [part.name for part in parts] == ["Coffee", "Milk", "Foam"]
    assert [part.first for part in parts] == [0, 66, 180]
    reader = CacheReader(scene.fluid.path)
    first, last = reader.sample(0, 24), reader.sample(23, 24)
    poured = np.isfinite(first[:, 0])
    assert poured[:66].any() and not poured[66:].any()
    assert np.isfinite(last).all()


def test_drinks_need_a_cup():
    problems = summarise(drink("Espresso", container_type="Floor only")).problems
    assert len(problems) == 1 and "needs a cup" in problems[0]
    aside = summarise(drink("Espresso", emitter_center=(5, 4.5, 0))).problems
    assert "not above" in aside[0]
    hurried = summarise(drink("Flat white", frame_count=20)).problems
    assert len(hurried) == 1 and "too little time" in hurried[0]


def test_blended_colour():
    dark, white = (0.5, 0.3, 0.0), (1.0, 1.0, 1.0)
    assert blended_colour(dark, white, 1.0) == pytest.approx(white)
    middle = blended_colour(dark, white, 0.5)
    # Darker than the average, as coffee colours milk more than the reverse.
    assert all(m < 0.5 * (a + b) for m, a, b in zip(middle, dark, white))
