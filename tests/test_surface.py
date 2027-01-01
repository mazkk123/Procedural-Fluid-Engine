import numpy as np
import pytest

from fluid_engine.shapes import PARTICLE_SHAPES
from fluid_engine.surface import SmoothSurface, Surface

RADIUS = 0.05


def block(*counts):
    """Particles in rows, just touching."""
    grid = np.meshgrid(*[np.arange(n) for n in counts], indexing="ij")
    return np.stack(grid, axis=-1).reshape(-1, 3) * 2.0 * RADIUS


def volume(mesh):
    a, b, c, d = (mesh.points[mesh.quads[:, i]] for i in range(4))
    return (
        np.einsum("ij,ij", a, np.cross(b, c)) + np.einsum("ij,ij", a, np.cross(c, d))
    ) / 6.0


def assert_closed(mesh):
    """Every edge is used equally often in both directions."""
    edges = np.stack([mesh.quads, np.roll(mesh.quads, -1, axis=1)], axis=-1)
    edges = edges.reshape(-1, 2)
    forward = np.unique(edges, axis=0, return_counts=True)
    backward = np.unique(edges[:, ::-1], axis=0, return_counts=True)
    np.testing.assert_array_equal(forward[0], backward[0])
    np.testing.assert_array_equal(forward[1], backward[1])


def test_scenes_store_the_position_in_this_list():
    assert list(PARTICLE_SHAPES) == ["Fast", "Smooth", "Render", "Surface"]


def test_base_is_abstract():
    with pytest.raises(TypeError, match="abstract"):
        Surface()


@pytest.mark.parametrize("smoothing", [1.0, 1.5, 3.0])
def test_block_keeps_its_volume(smoothing):
    mesh = SmoothSurface().mesh(block(20, 16, 20), RADIUS, smoothing, 1.0)
    assert volume(mesh) == pytest.approx(6400 * (2 * RADIUS) ** 3, rel=0.08)
    assert_closed(mesh)
    np.testing.assert_allclose(np.linalg.norm(mesh.normals, axis=1), 1.0)
    outward = mesh.points - mesh.points.mean(axis=0)
    assert (np.einsum("ij,ij->i", outward, mesh.normals) > 0).all()


def test_single_drop_is_a_ball_of_its_own_size():
    centre = np.array([[3.0, -2.0, 7.0]])
    mesh = SmoothSurface().mesh(centre, RADIUS, 1.0, 3.0)
    distance = np.linalg.norm(mesh.points - centre, axis=1)
    np.testing.assert_allclose(distance, RADIUS, rtol=0.15)
    assert_closed(mesh)


def test_scattered_drops_are_closed_and_detail_adds_faces():
    drops = np.random.default_rng(1).random((400, 3))
    coarse = SmoothSurface().mesh(drops, RADIUS, 1.0, 1.0)
    fine = SmoothSurface().mesh(drops, RADIUS, 1.0, 2.0)
    assert_closed(coarse)
    assert_closed(fine)
    assert len(fine.quads) > 3 * len(coarse.quads)


def test_resting_fluid_does_not_shimmer_when_a_drop_flies_off():
    fluid = block(8, 8, 8)
    near = np.vstack([fluid, [[2.0, 2.0, 2.0]]])
    far = np.vstack([fluid, [[-2.03, 3.01, 2.07]]])
    first, second = (
        {tuple(p) for p in np.round(mesh.points[mesh.points.max(axis=1) < 1.0], 4)}
        for mesh in (SmoothSurface().mesh(c, RADIUS, 1.5, 1.0) for c in (near, far))
    )
    still = {p for p in first if min(p) > -0.5}
    assert len(still) > 100
    assert len(still & second) > 0.95 * len(still)


def test_far_drops_coarsen_the_grid_instead_of_filling_the_memory():
    surface = SmoothSurface()
    surface.MAX_CELLS = 200000
    spread = np.vstack([block(8, 8, 8), [[30.0, 0.0, 30.0]]])
    mesh = surface.mesh(spread, RADIUS, 1.0, 3.0)
    assert len(mesh.quads) and np.isfinite(mesh.points).all()


def test_nothing_to_draw():
    for centres, radius in ((np.zeros((0, 3)), RADIUS), (np.zeros((5, 3)), 0.0)):
        mesh = SmoothSurface().mesh(centres, radius, 1.0, 1.0)
        assert mesh.points.shape == (0, 3) and mesh.quads.shape == (0, 4)
