"""Eddies, and how they stir liquids into each other."""
import numpy as np
import pytest

from fluid_engine.core.colliders import COLLIDERS
from fluid_engine.core.forces import Damping, ParticleState, SpinForce
from fluid_engine.core.forces import measure_shear, measure_spin
from fluid_engine.core.liquids import Liquid, LiquidTable
from fluid_engine.core.neighbours import GridSearch
from fluid_engine.core.solver import SPHSolver
from fluid_engine.core.surfacing import SurfaceNets
from fluid_engine.recipes import RECIPES, make_recipe
from fluid_engine.settings import SimulationSettings
from fluid_engine.simulation import make_solver

SPACING = 0.25


def block(seed=0):
    grid = np.stack(np.indices((12, 6, 12)), axis=-1).reshape(-1, 3) + 0.5
    grid = grid * SPACING - (1.5, 0.0, 1.5)
    return grid + np.random.default_rng(seed).normal(0.0, 0.01, grid.shape)


def whirl(points, speed):
    """Turns around the vertical axis, and is still near the walls."""
    x, z = points[:, 0], points[:, 2]
    turn = speed * np.exp(-(x**2 + z**2) / 0.5)
    return np.column_stack((turn * z, 0.0 * z, -turn * x))


def box_of(liquids, **options):
    return SPHSolver(
        liquids,
        spacing=SPACING,
        radius=2 * SPACING,
        frame_duration=0.05,
        gravity=(0.0, -9.8, 0.0),
        collider=COLLIDERS["Box"]((0.0, 0.0, 0.0), 1.5, 1.5, 6.0),
        **options
    )


def test_spin_force_is_abstract():
    with pytest.raises(TypeError, match="abstract"):
        SpinForce()


def state_of(points, velocities, liquid=Liquid(1000.0, 10.0, damping=1.0)):
    count = len(points)
    return ParticleState(
        points, velocities, np.full(count, SPACING**-3), SPACING**3,
        np.zeros(count, int), LiquidTable([liquid]), np.full(count, 1000.0),
    )  # fmt: skip


def test_spin_is_the_curl_of_the_velocity():
    points = block()
    turning = np.cross((0.0, 3.0, 0.0), points)  # 3 radians per second
    pairs = GridSearch(2 * SPACING).find(points)
    spin = measure_spin(state_of(points, turning), pairs, 2 * SPACING)
    inside = (np.abs(points - (0, 0.75, 0)) < (0.9, 0.3, 0.9)).all(axis=1)
    np.testing.assert_allclose(spin[inside].mean(axis=0), (0, 6, 0), atol=0.9)


def test_shear_rate_of_sliding_layers():
    points = block()
    sliding = points[:, 1:2] * (3.0, 0.0, 0.0)  # 3 per second
    pairs = GridSearch(2 * SPACING).find(points)
    shear = measure_shear(state_of(points, sliding), pairs, 2 * SPACING)
    inside = (np.abs(points - (0, 0.75, 0)) < (0.9, 0.3, 0.9)).all(axis=1)
    assert shear[inside].mean() == pytest.approx(3.0, rel=0.2)


def test_damping_lets_layers_slide():
    points = np.array([[0.0, 0.0, 0.0], [0.2, 0.0, 0.0]])
    pairs = GridSearch(0.5).find(points)

    def force(velocity):
        state = state_of(points, np.array([[0.0, 0.0, 0.0], velocity]))
        # On the left particle, whichever of the two comes first.
        result = Damping(0.5).pair_force(state, pairs)[0]
        return result if pairs.first[0] == 0 else -result

    assert not force((0.0, 5.0, 0.0)).any()  # sliding past
    assert not force((5.0, 0.0, 0.0)).any()  # moving away
    assert force((-5.0, 0.0, 0.0))[0] < 0  # pushed back


def test_swirl_keeps_eddies_going_but_not_for_ever():
    left = []
    for swirl in (0.0, 1.0):
        solver = box_of([Liquid(1000.0, 45.0, 60.0, damping=900.0)], swirl=swirl)
        points = block()
        solver.add(points, whirl(points, 4.0))
        solver.calibrate(points)
        energy = []
        for _ in range(60):
            list(solver.advance())
            energy.append((solver.velocities**2).sum(axis=1).mean())
            if len(energy) == 10:
                x, z = solver.positions[:, 0], solver.positions[:, 2]
                u, w = solver.velocities[:, 0], solver.velocities[:, 2]
                left.append((z * u - x * w)[np.hypot(x, z) < 1].mean())
        assert energy[-1] < 0.1 * max(energy)
    assert left[1] > 1.2 * left[0] > 0


def test_liquids_mix_where_they_are_stirred():
    spread = {}
    for speed in (0.0, 5.0):
        liquids = [
            Liquid(1000.0, 45.0, 60.0, damping=900.0),
            Liquid(1100.0, 45.0, 60.0, damping=900.0, tint=1.0),
        ]
        solver = box_of(liquids)
        points = block()
        solver.calibrate(points)
        # The heavy one is below, so nothing moves by itself once it has settled.
        for kind, half in enumerate((points[:, 1] > 0.75, points[:, 1] < 0.75)):
            solver.add(points[half], (0.0, 0.0, 0.0), kind)
        weight = solver.densities.sum()
        for _ in range(40):
            list(solver.advance())
        solver.blending = 2.0
        solver.velocities += whirl(solver.positions, speed)
        for _ in range(20):
            list(solver.advance())
        spread[speed] = solver.tints.std()
        # Nothing is lost, and the mixture weighs something in between.
        assert solver.tints.sum() == pytest.approx(len(points) / 2)
        assert solver.densities.sum() == pytest.approx(weight)
        np.testing.assert_allclose(solver.densities, 1000.0 + 100.0 * solver.tints)
    assert spread[0.0] > 0.45  # still two layers; it started at 0.5
    assert 0.5 - spread[5.0] > 1.7 * (0.5 - spread[0.0])


def test_portafilter_stirs_espresso_into_the_milk():
    settings = SimulationSettings(recipe="Macchiato")
    for name, value in RECIPES["Macchiato"].suggestions.items():
        setattr(settings, name, value)
    settings.particle_count = 800
    solver = make_solver(settings)
    for frame in range(1, settings.frame_count):
        list(solver.advance())
        if frame == 155:
            assert set(solver.kinds) == {1, 2}  # only milk and foam so far
    counts = make_recipe(settings).counts()
    assert np.bincount(solver.kinds).tolist() == counts
    assert solver.tints.sum() == pytest.approx(counts[1] + counts[2])
    coffee = solver.kinds == 0
    # It is well on its way to the 0.7 of an even mixture.
    assert solver.tints[coffee].mean() > 0.3
    heights = [np.median(solver.positions[solver.kinds == k, 1]) for k in range(3)]
    assert heights[2] > max(heights[:2])


def pieces(surface):
    """Number of separate meshes."""
    label, quads = np.arange(len(surface.points)), surface.quads
    a, b = quads.ravel(), np.roll(quads, 1, axis=1).ravel()
    while True:
        new = label.copy()
        np.minimum.at(new, a, label[b])
        np.minimum.at(new, b, label[a])
        if (new == label).all():
            return len(np.unique(label))
        label = new


@pytest.mark.parametrize("count", [600, 1000, 2500])
def test_streams_have_no_gaps_or_steps(count):
    settings = SimulationSettings(recipe="Flat white")
    for name, value in RECIPES["Flat white"].suggestions.items():
        setattr(settings, name, value)
    settings.particle_count = count
    solver, spacing = make_solver(settings), make_recipe(settings).spacing()
    released = []
    for frame in range(1, 76):
        before = len(solver.positions)
        list(solver.advance())
        released.append(len(solver.positions) - before)
        if frame in (40, 55, 75):  # since the streams have landed
            # They once piled up into a tower, rather than filling the cup.
            assert solver.positions[:, 1].max() < settings.emitter_center[1] + spacing
            assert pieces(SurfaceNets().build(solver.positions, spacing)) == 1
    # Something leaves the spouts on nearly every frame, not a layer now and then.
    assert np.count_nonzero(released) > 0.8 * len(released)


@pytest.mark.parametrize("stream", [0, 1])
def test_streams_of_many_particles_narrow_as_they_fall(stream):
    """They once burst open like a shower, the more particles the worse."""
    settings = SimulationSettings(recipe="Flat white", particle_count=40000)
    for name, value in RECIPES["Flat white"].suggestions.items():
        setattr(settings, name, value)
    recipe, solver = make_recipe(settings), make_solver(settings)
    inflow = recipe.inflows()[stream]
    inflow.begin = 0.0
    solver.pour([inflow])
    for _ in range(8):
        list(solver.advance())
    nozzle = np.array(recipe.streams()[stream].nozzles[0])
    near = np.abs(solver.positions[:, 0] - nozzle[0]) < 0.3
    points = solver.positions[near]

    def width(height):
        layer = points[np.abs(points[:, 1] - height) < 0.1][:, [0, 2]]
        assert len(layer) > 20
        return np.hypot(*(layer - np.median(layer, axis=0)).T).max()

    top, bottom = width(nozzle[1] - 0.2), width(nozzle[1] - 1.6)
    assert bottom < top < 1.2 * np.hypot(*inflow.offsets[:, [0, 2]].T).max()
