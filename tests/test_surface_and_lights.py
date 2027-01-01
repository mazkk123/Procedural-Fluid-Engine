import numpy as np
import pytest

from fluid_engine.core.splatting import NumpySplatter, Splatter
from fluid_engine.core.surfacing import SurfaceNets, Surfacer, _Bricks
from fluid_engine.lighting import LIGHT_RIGS, LightRig, make_lights, tint
from fluid_engine.representations import Representation
from fluid_engine.settings import SimulationSettings


@pytest.mark.parametrize("base", [LightRig, Representation, Splatter, Surfacer])
def test_base_classes_are_abstract(base):
    with pytest.raises(TypeError, match="abstract"):
        base()


def volume(surface):
    a, b, c, d = (surface.points[surface.quads[:, i]] for i in range(4))
    return np.einsum("ij,ij->", a, np.cross(b, c) + np.cross(c, d)) / 6.0


def block(count, spacing=0.1):
    axis = (np.arange(count) + 0.5) * spacing
    return np.stack(np.meshgrid(axis, axis, axis), axis=-1).reshape(-1, 3)


@pytest.mark.parametrize("detail,smoothing", [(1.0, 0), (1.5, 2), (3.0, 5)])
def test_surface_is_closed_and_fits_the_fluid(detail, smoothing):
    surface = SurfaceNets(detail, smoothing).build(block(12), 0.1)
    edges = {}
    for quad in surface.quads.tolist():
        for i in range(4):
            edge = (quad[i], quad[(i + 1) % 4])
            edges[edge] = edges.get(edge, 0) + 1
    assert all(edges.get((b, a)) == count for (a, b), count in edges.items())
    assert volume(surface) == pytest.approx(1.2**3, rel=0.1)
    # It must not show through the walls, which are where the block ends.
    assert surface.points.min() > -0.04 and surface.points.max() < 1.24
    outwards = ((surface.points - 0.6) * surface.normals).sum(axis=1)
    assert (outwards > 0).all()


def test_single_droplets_do_not_vanish():
    surface = SurfaceNets().build(np.array([[5.0, 6.0, 7.0]]), 0.1)
    radii = np.linalg.norm(surface.points - (5, 6, 7), axis=1)
    assert 0.03 < radii.min() and radii.max() < 0.09
    assert len(SurfaceNets().build(np.empty((0, 3)), 0.1).points) == 0


@pytest.mark.parametrize("size", [8, 16])
@pytest.mark.parametrize("batch", [1, 10**9])
def test_bricks_do_not_show(monkeypatch, size, batch):
    """The cuts must leave no gaps, whatever the size and number of bricks."""
    whole = SurfaceNets(splatter=NumpySplatter()).build(block(12), 0.1)
    monkeypatch.setattr(_Bricks, "BATCH", batch)
    monkeypatch.setattr(_Bricks, "fitting", lambda *args: _Bricks(*args, size))
    cut = SurfaceNets(splatter=NumpySplatter()).build(block(12), 0.1)
    assert cut.points.shape == whole.points.shape
    assert cut.quads.shape == whole.quads.shape
    assert volume(cut) == pytest.approx(volume(whole), rel=1e-9)
    forwards = {(q[i], q[(i + 1) % 4]) for q in cut.quads.tolist() for i in range(4)}
    assert forwards == {(b, a) for a, b in forwards}
    everywhere = np.abs(whole.points[:, None] - cut.points[None]).max(axis=2)
    assert everywhere.min(axis=1).max() < 1e-9


def test_detail_does_not_depend_on_the_spread():
    """Droplets a thousand units apart look just as they would side by side."""
    # A whole number of cells apart, so that both are cut up in the same way.
    apart = np.array([15000 * 0.1 / 1.5, 0, 6000 * 0.1 / 1.5])
    lump = block(4)
    alone = SurfaceNets().build(lump, 0.1)
    both = SurfaceNets().build(np.concatenate([lump, lump + apart]), 0.1)
    assert len(both.points) == 2 * len(alone.points)
    assert len(both.quads) == 2 * len(alone.quads)
    first = both.points[both.points[:, 0] < 10]
    assert first.max() < 1 and volume(both) == pytest.approx(2 * volume(alone))


def test_one_runaway_particle_does_no_harm():
    centres = np.concatenate([block(4), [[1e7, 0.0, 0.0]]])
    surface = SurfaceNets().build(centres, 0.1)
    assert volume(surface) == pytest.approx(volume(SurfaceNets().build(block(4), 0.1)))


def test_compiled_splatter_matches():
    pytest.importorskip("numba")
    from fluid_engine.core.turbo import TurboSplatter

    random = np.random.default_rng(0)
    # Many of these stick out of the bricks. The middle brick is empty.
    centres, weights = random.uniform(-4, 20, (200, 3)), random.uniform(0, 1, 200)
    fields = [
        splatter.splat(np.array([0, 80, 80, 200]), centres, weights, 3.3, 17)
        for splatter in (NumpySplatter(), TurboSplatter())
    ]
    assert fields[0].max() > 0.5 and not fields[0][1].any()
    np.testing.assert_allclose(fields[0], fields[1], atol=1e-12)


def facing(rotation):
    """Where something that looks down -Z points after Maya's XYZ rotation."""
    x, y, _ = np.radians(rotation)
    return np.array([-np.cos(x) * np.sin(y), np.sin(x), -np.cos(x) * np.cos(y)])


@pytest.mark.parametrize("rig", LIGHT_RIGS)
@pytest.mark.parametrize("angle", [-120, 0, 75])
def test_lights_surround_and_face_the_setup(rig, angle):
    settings = SimulationSettings(light_rig=rig, light_angle=angle)
    middle = np.array([0.367, 2.975, 0.347])
    for light in make_lights(settings):
        towards = middle - light.position
        distance = np.linalg.norm(towards)
        np.testing.assert_allclose(facing(light.rotation), towards / distance, atol=1e-6)
        assert distance > 6 and light.position[1] > middle[1]


def test_warmth():
    assert tint(0) == (1, 1, 1)
    assert tint(1)[0] > tint(1)[2] and tint(-1)[0] < tint(-1)[2]
