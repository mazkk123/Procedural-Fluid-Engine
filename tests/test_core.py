import numpy as np
import pytest

from fluid_engine.core.colliders import COLLIDERS, Collider, CupCollider
from fluid_engine.core.emitters import DISTRIBUTIONS, EMITTERS, Emitter
from fluid_engine.core.forces import (
    BodyForce,
    PairForce,
    ParticleState,
    Pressure,
    SurfaceTension,
    Viscosity,
)
from fluid_engine.core.kernels import CohesionKernel, Kernel, Poly6Kernel
from fluid_engine.core.neighbours import BruteForceSearch, GridSearch, NeighbourSearch
from fluid_engine.core.solver import FluidSolver, SPHSolver
from fluid_engine.scene.base import SceneAdapter
from fluid_engine.settings import FLUID_PRESETS, SimulationSettings
from fluid_engine.shapes import PARTICLE_SHAPES, ParticleShape
from fluid_engine.simulation import make_collider, make_solver


@pytest.mark.parametrize(
    "base",
    [
        BodyForce, Collider, Emitter, FluidSolver, Kernel,
        NeighbourSearch, PairForce, ParticleShape, SceneAdapter,
    ],
)  # fmt: skip
def test_base_classes_are_abstract(base):
    with pytest.raises(TypeError, match="abstract"):
        base()


def integrate(kernel):
    r = np.linspace(0, kernel.radius, 20001)
    values = 4 * np.pi * r**2 * kernel.evaluate(r)
    return ((values[1:] + values[:-1]) * 0.5 * np.diff(r)).sum()


def test_density_kernel_is_normalised():
    assert integrate(Poly6Kernel(0.35)) == pytest.approx(1.0, rel=1e-4)


def test_cohesion_attracts_far_and_repels_near():
    assert CohesionKernel(1.0).evaluate(np.array(0.7)) > 0
    assert CohesionKernel(1.0).evaluate(np.array(0.05)) < 0


@pytest.mark.parametrize("count,scale", [(2, 0.1), (400, 1.0), (400, 5.0)])
def test_grid_search_matches_brute_force(count, scale):
    positions = np.random.default_rng(3).uniform(-scale, scale, (count, 3))

    def found(search):
        pairs = search.find(positions)
        listed = [tuple(sorted(p)) for p in zip(pairs.first, pairs.second)]
        assert len(set(listed)) == len(listed)
        return set(listed)

    expected = found(BruteForceSearch(0.4))
    assert expected
    assert found(GridSearch(0.4)) == expected


@pytest.mark.parametrize("shape", EMITTERS)
@pytest.mark.parametrize("distribution", DISTRIBUTIONS)
@pytest.mark.parametrize("count", [100, 1234, 20000])
def test_emitters_give_the_exact_count(shape, distribution, count):
    emitter = EMITTERS[shape]((1, 2, 3), 0.8, 3.0, DISTRIBUTIONS[distribution]())
    points = emitter.emit(count)
    assert points.shape == (count, 3)
    np.testing.assert_allclose(points.mean(axis=0), (1, 2, 3), atol=0.1)
    pairs = GridSearch(emitter.spacing(count)).find(points)
    # Nothing starts on top of something else.
    assert len(pairs) == 0 or pairs.distance.min() > 0.2 * emitter.spacing(count)


@pytest.mark.parametrize("shape", ["Cup", "Box"])
def test_containers_hold_everything(shape):
    collider = COLLIDERS[shape]((0.5, -1.0, 0.2), 0.9, 1.3, 3.0)
    random = np.random.default_rng(0)
    positions = random.uniform(-5, 5, (500, 3))
    velocities = random.uniform(-5, 5, (500, 3))
    before = np.linalg.norm(velocities, axis=1)
    collider.collide(positions, velocities, 0.05, 0.3)
    assert collider.contains(positions).all()
    assert (np.linalg.norm(velocities, axis=1) <= before + 1e-9).all()


def test_bounce_reverses_velocity():
    collider = CupCollider((0, 0, 0), 1, 1, 1)
    positions = np.array([[0.0, -0.1, 0.0]])
    velocities = np.array([[1.0, -2.0, 0.0]])
    collider.collide(positions, velocities, 0.0, 0.5)
    np.testing.assert_allclose(velocities, [[1.0, 1.0, 0.0]])


def test_pair_force_directions():
    state = ParticleState(
        positions=np.array([[0.0, 0, 0], [0.7, 0, 0]]),
        velocities=np.array([[0.0, 0, 0], [0, 1, 0]]),
        densities=np.array([1100.0, 1100.0]),
        mass=1.0,
        rest_density=1000.0,
    )
    pairs = BruteForceSearch(1.0).find(state.positions)
    assert (pairs.first[0], pairs.second[0]) == (0, 1)
    assert Pressure(1.0, 10).pair_acceleration(state, pairs)[0, 0] < 0
    assert SurfaceTension(1.0, 1).pair_acceleration(state, pairs)[0, 0] > 0
    assert Viscosity(1.0, 1).pair_acceleration(state, pairs)[0, 1] > 0


def test_momentum_is_conserved_without_outside_forces():
    settings = SimulationSettings(
        particle_count=300, gravity=(0, 0, 0), distribution="Random",
        container_type="Floor only", emitter_center=(0, 50, 0),
    )  # fmt: skip
    solver = make_solver(settings, SPHSolver)
    for _ in range(5):
        list(solver.advance())
    assert np.abs(solver.state.velocities).max() > 0.01
    np.testing.assert_allclose(solver.state.velocities.mean(axis=0), 0, atol=1e-9)


def test_free_fall_matches_gravity():
    settings = SimulationSettings(particle_count=200, emitter_center=(0.367, 40, 0.347))
    solver = make_solver(settings, SPHSolver)
    for _ in range(20):
        list(solver.advance())
    assert solver.state.velocities[:, 1].mean() == pytest.approx(-9.8 * 0.2)


@pytest.mark.parametrize("stiffness,viscosity", [(0.5, 0.0), (10.0, 10.0)])
def test_fluid_settles_in_the_cup(stiffness, viscosity):
    settings = SimulationSettings(
        particle_count=700, stiffness=stiffness, viscosity=viscosity
    )
    solver = make_solver(settings, SPHSolver)
    for _ in range(220):
        list(solver.advance())
    assert make_collider(settings).contains(solver.positions).all()
    # Nothing was thrown far above the height it was dropped from.
    assert solver.positions[:, 1].max() < 7.0
    # The median, as thin fluids are still splashing by now.
    assert 0.3 < np.median(solver.positions[:, 1]) < 1.6


@pytest.mark.parametrize("name", PARTICLE_SHAPES)
def test_shapes_are_closed_and_face_outwards(name):
    shape = PARTICLE_SHAPES[name]
    np.testing.assert_allclose(np.linalg.norm(shape.vertices, axis=1), 1.0)
    a, b, c = (shape.vertices[shape.faces[:, i]] for i in range(3))
    assert (np.einsum("ij,ij->i", np.cross(b - a, c - a), a + b + c) > 0).all()
    edges = {(f[i], f[(i + 1) % 3]) for f in shape.faces.tolist() for i in range(3)}
    assert all((b, a) in edges for a, b in edges)
    assert len(edges) == 3 * len(shape.faces)

    centres = np.array([[0.0, 0, 0], [5, 0, 0]])
    points = shape.points(centres, 0.5)
    second = points[shape.triangles(2)[len(shape.faces) :].ravel()]
    np.testing.assert_allclose(np.linalg.norm(second - centres[1], axis=1), 0.5)


def test_fluid_does_not_rebound_off_the_floor_like_jelly():
    settings = SimulationSettings(particle_count=1000, distribution="Random")
    for name, value in FLUID_PRESETS["Coffee"].values().items():
        setattr(settings, name, value)
    solver = make_solver(settings, SPHSolver)
    heights = []
    for _ in range(200):
        list(solver.advance())
        heights.append(np.median(solver.positions[:, 1]))
    assert max(heights[95:]) < 1.25 * heights[-1]


@pytest.mark.parametrize("shape", ["Cup", "Box"])
def test_fill_level(shape):
    collider = COLLIDERS[shape]((0, 0, 0), 0.9, 1.3, 3.0)
    assert collider.level(collider.volume_below(1.2)) == pytest.approx(1.2)
    assert collider.level(2 * collider.volume) == 3.0


def test_turbo_solver_matches_the_plain_one():
    pytest.importorskip("numba")
    from fluid_engine.core.turbo import TurboSPHSolver

    settings = SimulationSettings(
        particle_count=1200, distribution="Random", emitter_center=(0.367, 1.8, 0.347),
        buoyancy=0.5, surface_tension=0.2, initial_velocity=(1, 0, 0),
    )  # fmt: skip
    plain = make_solver(settings, SPHSolver)
    turbo = make_solver(settings, TurboSPHSolver)
    for _ in range(15):
        assert len(list(plain.advance())) == len(list(turbo.advance()))
    assert np.abs(plain.state.velocities).max() > 1
    np.testing.assert_allclose(turbo.positions, plain.positions, atol=1e-9)
    np.testing.assert_allclose(turbo.velocities, plain.state.velocities, atol=1e-8)


def test_turbo_grid_copes_with_far_flung_particles():
    pytest.importorskip("numba")
    from fluid_engine.core import turbo

    positions = np.random.default_rng(0).uniform(-1, 1, (50, 3))
    positions[0] = 1e5
    starts, order, _, shape = turbo._sort_into_cells(positions, 0.1)
    assert np.prod(shape.astype(float)) <= turbo.MAX_CELLS
    assert sorted(order) == list(range(50)) and starts[-1] == 50


def test_extra_detail_does_not_make_the_fluid_splashier():
    solvers = [
        make_solver(SimulationSettings(particle_count=count), SPHSolver)
        for count in (5000, 20000)
    ]
    assert solvers[0].viscosity == pytest.approx(solvers[1].viscosity)


def test_fluid_does_not_swell_when_released():
    settings = SimulationSettings(particle_count=1500, distribution="Random")
    solver = make_solver(settings)
    for _ in range(40):
        list(solver.advance())
    offset = solver.positions - settings.emitter_center
    assert np.percentile(np.hypot(offset[:, 0], offset[:, 2]), 98) < 0.88
