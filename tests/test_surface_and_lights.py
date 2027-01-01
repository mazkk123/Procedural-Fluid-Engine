import numpy as np
import pytest

from fluid_engine.core.splatting import NumpySplatter, Splatter
from fluid_engine.core.surfacing import SurfaceNets, Surfacer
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


def test_wide_spread_fluid_stays_within_memory(monkeypatch):
    monkeypatch.setattr(SurfaceNets, "MAX_CELLS", 50000)
    sizes = []

    class Spy(NumpySplatter):
        def splat(self, centres, weights, reach, shape):
            sizes.append(np.prod(shape))
            return super().splat(centres, weights, reach, shape)

    SurfaceNets(splatter=Spy()).build(block(10) * 3, 0.1)
    assert max(sizes) <= 50000


def test_compiled_splatter_matches():
    pytest.importorskip("numba")
    from fluid_engine.core.turbo import TurboSplatter

    random = np.random.default_rng(0)
    centres, weights = random.uniform(5, 15, (200, 3)), random.uniform(0, 1, 200)
    fields = [
        splatter.splat(centres, weights, 3.3, (21, 20, 22))
        for splatter in (NumpySplatter(), TurboSplatter())
    ]
    assert fields[0].max() > 0.5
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
