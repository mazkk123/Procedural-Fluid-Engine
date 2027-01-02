import numpy as np
import pytest

from fluid_engine.models import FINISHES, Tool, make_models
from fluid_engine.recipes import RECIPES, make_recipe
from fluid_engine.settings import SimulationSettings


def drink(name="Flat white", **options):
    settings = SimulationSettings(recipe=name)
    for key, value in dict(RECIPES[name].suggestions, **options).items():
        setattr(settings, key, value)
    return settings


def placed(model, frame):
    """All points of a model at a frame, moving evenly between its poses."""
    frames = [pose.frame for pose in model.poses]
    places = np.array([pose.position for pose in model.poses])
    place = [np.interp(frame, frames, places[:, axis]) for axis in range(3)]
    tilt = np.radians(np.interp(frame, frames, [pose.tilt for pose in model.poses]))
    x, y, z = np.concatenate([part.points for part in model.parts]).T
    y, z = y * np.cos(tilt) + z * np.sin(tilt), z * np.cos(tilt) - y * np.sin(tilt)
    return np.column_stack((x, y, z)) + place


def test_tool_is_abstract():
    with pytest.raises(TypeError, match="abstract"):
        Tool(drink(), None, True, True)


def test_every_recipe_has_its_tools():
    names = {n: [m.name for m in make_models(drink(n))] for n in RECIPES}
    assert names == {
        "Single liquid": [],
        "Espresso": ["Portafilter"],
        "Flat white": ["Portafilter", "Milk jug"],
        "Macchiato": ["Milk jug", "Portafilter"],
    }


def test_meshes_are_closed_and_face_outwards():
    for model in make_models(drink()):
        for part in model.parts:
            assert part.finish in FINISHES
            points, volume, edges = np.array(part.points), 0.0, set()
            assert np.isfinite(points).all()
            for face in part.faces:
                corners = points[list(face)]
                for a, b in zip(corners[1:], corners[2:]):
                    volume += np.dot(corners[0], np.cross(a, b)) / 6.0
                for edge in zip(face, face[1:] + face[:1]):
                    assert edge not in edges  # each side is used once
                    edges.add(edge)
            assert volume > 0, part.name
            assert all((b, a) in edges for a, b in edges), part.name


@pytest.mark.parametrize("name", ["Espresso", "Flat white", "Macchiato"])
@pytest.mark.parametrize("options", [
    {}, {"start_frame": 101, "frame_count": 500}, {"emitter_center": (0.5, 5.0, 0.2)},
    {"container_radius": 2.0, "container_top_radius": 2.5, "container_height": 3.0},
])  # fmt: skip
def test_liquid_leaves_from_the_models(name, options):
    settings = drink(name, **options)
    for model, use in zip(make_models(settings), make_recipe(settings).tools()):
        poses = [pose.frame for pose in model.poses]
        assert poses == sorted(set(poses))
        last = settings.start_frame + settings.frame_count - 1
        for time in (use.begin, 0.5 * (use.begin + use.end), use.end):
            frame = settings.start_frame + time * (last - settings.start_frame)
            points = placed(model, frame)
            for nozzle in use.nozzles:
                # The mouth may be round, but is never further off than its radius.
                gap = np.linalg.norm(points - nozzle, axis=1).min()
                assert gap < 1.2 * use.radius + 0.01
        if len(poses) > 1:
            assert poses[-1] <= last


@pytest.mark.parametrize("name", ["Flat white", "Macchiato"])
def test_nothing_touches_the_cup_the_machine_or_each_other(name):
    """Measured against the two models that come with the tool."""
    models = make_models(drink(name))
    for frame in range(1, 301, 3):
        sets = [placed(model, frame) for model in models]
        for points in sets:
            x, y, z = (points - (0.367, 0.0, 0.347)).T
            inside_cup = (y < 3.58) & (np.hypot(x, z) < np.interp(y, [0, 3.58], [1.1, 1.55]))
            assert not inside_cup.any(), frame
            front = np.interp(y + 0.0, [5.27, 8.3], [1.62, 2.08]) - 0.347
            in_machine = (y > 5.27) & (np.abs(x) < 1.7) & (z < front)
            assert not in_machine.any(), frame
        gaps = np.linalg.norm(sets[0][::3, None] - sets[1][None, ::3], axis=2)
        assert gaps.min() > 0.3, frame
