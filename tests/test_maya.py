import importlib.util
import os
import types

import fake_maya
import numpy as np
import pytest

from fluid_engine.cache import CacheWriter
from fluid_engine.scene.assets import ASSETS
from fluid_engine.session import FluidSession
from fluid_engine.settings import SimulationSettings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_file(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def cmds(monkeypatch, tmp_path):
    return fake_maya.install(monkeypatch, tmp_path)


@pytest.fixture
def maya_scene(cmds):
    from fluid_engine.scene.maya_scene import MayaScene

    return MayaScene()


@pytest.fixture
def node(cmds):
    plugin = load_file("src/plug-ins/fluidCacheNode.py", "fluidCacheNode")
    plugin.FluidParticleCache.initialize()
    return plugin.FluidParticleCache()


def test_simulating_twice_leaves_one_fluid(cmds, maya_scene):
    session = FluidSession(maya_scene)
    settings = SimulationSettings(particle_count=100, frame_count=30, start_frame=5)
    session.start(settings)
    first = dict(cmds.nodes)
    while session.tick():
        pass
    path = cmds.attrs["coffeeWorks_fluid_cache.cacheFile"]
    assert os.path.isfile(path) and path.startswith(cmds.folder)
    assert cmds.attrs["coffeeWorks_fluid_cache.cachedFrames"] == 30
    assert cmds.time == 34 and cmds.playback == {"minTime": 1, "maxTime": 34}
    assert cmds.links["coffeeWorks_fluidShape.inMesh"].endswith(".outMesh")
    assert cmds.members["coffeeWorks_fluid_SG"] == ("coffeeWorks_fluidShape",)

    settings.colour, settings.viewport_percent = (1, 0, 0), 40
    settings.display_as, settings.particle_size = "Surface", 2.0
    maya_scene.update_look(settings)
    assert cmds.attrs["coffeeWorks_fluid_material.color"] == (1, 0, 0)
    assert cmds.attrs["coffeeWorks_fluid_cache.displayPercent"] == 40
    assert cmds.attrs["coffeeWorks_fluid_cache.displayAs"] == 1
    assert cmds.attrs["coffeeWorks_fluid_material.transparency"] == (0.5, 0.5, 0.5)
    spacing = cmds.attrs["coffeeWorks_fluid_cache.particleSpacing"]
    radius = cmds.attrs["coffeeWorks_fluid_cache.particleRadius"]
    assert radius == pytest.approx(spacing)

    session.start(settings)
    assert cmds.nodes == first
    assert cmds.attrs["coffeeWorks_fluid_cache.cacheFile"] != path
    assert cmds.undo is True and cmds.chunks == 0
    assert maya_scene.delete_fluid() is True and cmds.nodes == {}
    assert maya_scene.delete_fluid() is False


def test_assets_replace_only_their_own_kind(cmds, maya_scene):
    cmds.createNode("transform", name="Cup_made_by_the_user")
    cup, machine = ASSETS[0], ASSETS[3]
    for asset in (cup, machine, cup):
        maya_scene.load_asset(asset)
    groups = [n for n in cmds.nodes if n.startswith("coffeeWorks_")]
    assert sorted(groups) == ["coffeeWorks_cup", "coffeeWorks_machine"]
    children = [n for n, p in cmds.parents.items() if p == "coffeeWorks_cup"]
    assert len(children) == 1 and "Cup_made_by_the_user" in cmds.nodes


def test_guides_keep_the_selection(cmds, maya_scene):
    cmds.selected = ["mine"]
    session = FluidSession(maya_scene)
    session.show_guides(SimulationSettings())
    count = len(cmds.nodes)
    session.show_guides(SimulationSettings())
    assert len(cmds.nodes) == count and cmds.selected == ["mine"]
    maya_scene.hide_guides()
    assert not cmds.nodes and cmds.undo is True


def test_node_builds_a_mesh_for_the_current_frame(node, tmp_path):
    path = str(tmp_path / "cache.npy")
    writer = CacheWriter(path, 3, 4)
    for frame in range(3):
        writer.write(frame, np.full((4, 3), 10.0 * frame))

    def compute(time, shape=0, frames=3, file=path, percent=100, kind=0,
                first=0, count=0):
        block = fake_maya.DataBlock(
            cacheFile=file, time=fake_maya.MTime(time), startFrame=5,
            cachedFrames=frames, particleRadius=0.5, particleShape=shape,
            displayPercent=percent, displayAs=kind, particleSpacing=1.0,
            surfaceDetail=2.0, surfaceSmoothing=1, firstParticle=first, particleCount=count,
        )  # fmt: skip
        node.compute(node.out_mesh, block)
        return block.output.value

    mesh = compute(6)
    assert mesh.points.shape == (24, 3) and len(mesh.triangles) == 32
    np.testing.assert_allclose(mesh.points.mean(axis=0), 10)
    np.testing.assert_allclose(compute(6.5).points.mean(axis=0), 15)
    np.testing.assert_allclose(compute(7, frames=2).points.mean(axis=0), 10)
    assert len(compute(7, shape=2).triangles) == 320
    assert len(compute(7, percent=50).triangles) == 16
    assert len(compute(7, percent=1).triangles) == 8
    surface = compute(6, kind=1)
    assert surface.triangles.shape[1] == 4
    np.testing.assert_allclose(surface.points.mean(axis=0), 10, atol=1e-6)
    assert len(compute(6).triangles) == 32  # and back to particles again
    assert not hasattr(compute(6, file=""), "points")
    assert not hasattr(compute(6, file="missing.npy"), "points")
    node.compute("something else", None)  # is ignored


def test_dock_opens_once_and_reopens_after_closing(cmds, monkeypatch):
    pytest.importorskip("PySide6")
    from fluid_engine.ui import dock
    from fluid_engine.ui.qt import QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = QtWidgets.QWidget()
    QtWidgets.QVBoxLayout(window)
    ui = types.ModuleType("maya.OpenMayaUI")
    ui.MQtUtil = types.SimpleNamespace(findControl=lambda name: 1)
    monkeypatch.setitem(__import__("sys").modules, "maya.OpenMayaUI", ui)
    monkeypatch.setattr(__import__("maya"), "OpenMayaUI", ui, raising=False)
    monkeypatch.setattr(dock, "wrapInstance", lambda pointer, kind: window)

    import fluid_engine

    monkeypatch.setattr("fluid_engine.dependencies.ensure_packages", lambda: True)
    panel = fluid_engine.show()
    assert window.layout().count() == 1
    assert fluid_engine.show() is panel and window.layout().count() == 1

    # Closing: Maya removes the control at once and its widgets a little later.
    cmds.controls.clear()
    second = fluid_engine.show()
    assert second is not panel
    from shiboken6 import delete

    delete(panel.widget)
    app.processEvents()
    assert dock.DockHost.panel is second
    delete(second.widget)
    assert dock.DockHost.panel is None


def test_installer_writes_a_module_file(tmp_path):
    installer = load_file("drag_into_maya.py", "drag_into_maya")
    path = installer.write_module_file(str(tmp_path / "modules"), "/my tools/engine")
    with open(path) as module_file:
        text = module_file.read()
    assert text == "+ ProceduralFluidEngine 2.0 /my tools/engine/src\n"


@pytest.mark.parametrize(
    "present,answer,broken,runs,installed",
    [
        ({"numpy", "numba"}, None, (), True, []),
        ({"numpy"}, "Install", (), True, ["numba"]),
        ({"numpy"}, "Not now", (), True, []),
        ({"numpy"}, "Install", ("numba",), True, []),
        (set(), "Install", (), True, ["numpy", "numba"]),
        (set(), "Install", ("numba",), True, ["numpy"]),
        (set(), "Install", ("numba", "numpy"), False, []),
        (set(), "Not now", (), False, []),
    ],
)
def test_setup(cmds, monkeypatch, present, answer, broken, runs, installed):
    from fluid_engine import dependencies

    present, done, questions = set(present), [], []

    def install(*packages):
        names = [package.split("==")[0] for package in packages]
        if set(names) & set(broken):
            raise RuntimeError("Could not install.")
        new = [name for name in names if name not in present]
        done.extend(new)
        present.update(new)

    def ask(**options):
        questions.append(options)
        assert answer in options["button"]
        return answer

    cmds.confirmDialog, cmds.warning = ask, cmds.calls.append
    monkeypatch.setattr(dependencies, "install", install)
    monkeypatch.setattr(dependencies, "has_package", lambda name: name in present)
    monkeypatch.setattr(dependencies, "_numba_declined", False)
    assert dependencies.ensure_packages() is runs
    assert done == installed
    if runs:
        # Opening the panel again does not repeat the question.
        assert dependencies.ensure_packages() and len(questions) <= 1


def test_lights(cmds, maya_scene):
    from fluid_engine.lighting import make_lights

    cmds.createNode("transform", name="light_made_by_the_user")
    cmds.selected = ["mine"]
    settings = SimulationSettings()
    for _ in range(2):
        maya_scene.create_lights(make_lights(settings))
    assert sorted(cmds.nodes.values()).count("spotLight") == 3
    assert cmds.parents["coffeeWorks_keyLight"] == "coffeeWorks_lights"
    assert cmds.attrs["coffeeWorks_keyLightShape.intensity"] == 1.0
    assert cmds.viewport == "all" and cmds.selected == ["mine"] and cmds.undo is True
    assert maya_scene.has_lights() and maya_scene.delete_lights()
    assert list(cmds.nodes) == ["light_made_by_the_user"] and cmds.viewport == "default"
    assert not maya_scene.has_lights() and not maya_scene.delete_lights()


def test_copy_mesh(cmds, maya_scene):
    with pytest.raises(RuntimeError, match="no fluid"):
        maya_scene.copy_mesh()
    session = FluidSession(maya_scene)
    session.start(SimulationSettings(particle_count=100, frame_count=2))
    copy = maya_scene.copy_mesh()
    maya_scene.delete_fluid()
    assert copy in cmds.nodes


def test_every_liquid_gets_a_material(cmds, maya_scene):
    from fluid_engine.recipes import RECIPES

    settings = SimulationSettings(recipe="Flat white")
    for name, value in RECIPES["Flat white"].suggestions.items():
        setattr(settings, name, value)
    settings.particle_count, settings.frame_count = 200, 24
    settings.cup_fill = 0.05
    session = FluidSession(maya_scene)
    session.start(settings)
    nodes = dict(cmds.nodes)
    while session.tick():
        pass
    fluid = "coffeeWorks_fluid"
    liquids = [fluid + "_coffee", fluid + "_milk", fluid + "_foam"]
    attrs = cmds.attrs
    assert [attrs[n + "_cache.cachedFrames"] for n in [fluid] + liquids] == [24] * 4
    assert [attrs[n + "_cache.firstParticle"] for n in liquids] == [0, 66, 180]
    assert [attrs[n + "_cache.particleCount"] for n in liquids] == [66, 114, 20]
    assert cmds.textured and cmds.viewport == "default"

    # Blended: one visible mesh, with a ramp from coffee to milk.
    assert attrs[fluid + ".visibility"] and not attrs[liquids[0] + ".visibility"]
    ramp = fluid + "_colour"
    assert cmds.links[fluid + "_material.color"] == ramp + ".outColor"
    stops = [attrs["{}.colorEntryList[{}].color".format(ramp, i)] for i in range(6)]
    assert stops[0] == pytest.approx(settings.colour) and stops == sorted(stops)
    bubbles = "coffeeWorks_bubbles_mesh1"
    assert maya_scene.copy_mesh() == "{}_mesh1, {}".format(fluid, bubbles)

    settings.materials = "Separate"
    maya_scene.update_look(settings)
    assert not attrs[fluid + ".visibility"]
    assert all(attrs[name + ".visibility"] for name in liquids)
    colours = {attrs[name + "_material.color"] for name in liquids}
    assert len(colours) == 3
    assert maya_scene.copy_mesh().count("_mesh1") == 4

    # Picking another recipe afterwards must not upset what is in the scene.
    settings.recipe = "Single liquid"
    maya_scene.update_look(settings)
    cmds.delete(bubbles)
    cmds.delete(bubbles + "1")
    for name in [fluid] + liquids:
        cmds.delete(name + "_mesh1") if name + "_mesh1" in cmds.nodes else None
    session.start(settings)
    assert len(cmds.nodes) < len(nodes)
    assert not any("milk" in name for name in cmds.nodes)
    assert maya_scene.delete_fluid() and cmds.nodes == {}


def test_node_writes_the_tint_as_u(node, tmp_path):
    path = str(tmp_path / "cache.npy")
    writer = CacheWriter(path, 1, 4, tinted=True)
    writer.write(0, np.arange(9.0).reshape(3, 3), [0, 1, 3], [0.0, 0.5, 1.0])

    def compute(kind, first=0, count=0):
        block = fake_maya.DataBlock(
            cacheFile=path, time=fake_maya.MTime(1), startFrame=1, cachedFrames=1,
            particleRadius=0.1, particleShape=0, displayPercent=100, displayAs=kind,
            particleSpacing=0.5, surfaceDetail=1.5, surfaceSmoothing=0,
            firstParticle=first, particleCount=count,
        )  # fmt: skip
        node.compute(node.out_mesh, block)
        return block.output.value

    for kind in (0, 1):
        everything = compute(kind)
        # Kept off 0 and 1, where a ramp would wrap around.
        assert everything.u.min() == pytest.approx(0.002)
        assert everything.u.max() == pytest.approx(0.998)
        only_last = compute(kind, 2, 2)
        np.testing.assert_allclose(only_last.points.mean(axis=0), (6, 7, 8), atol=0.02)
        np.testing.assert_allclose(only_last.u, 0.998)
        assert not hasattr(compute(kind, 2, 1), "points")


def test_models(cmds, maya_scene):
    from fluid_engine.models import make_models

    settings = SimulationSettings(recipe="Flat white", time_step=0.025)
    settings.frame_count, settings.cup_fill = 300, 0.6
    models = make_models(settings)
    cmds.selected = ["mine"]
    maya_scene.create_models(models)
    jug, porta = "coffeeWorks_milk_jug", "coffeeWorks_portafilter"
    assert cmds.parents[jug] == cmds.parents[porta] == "coffeeWorks_models"
    assert set(cmds.meshes) == {
        "{}_{}".format(name, part.name)
        for name, model in zip((porta, jug), models)
        for part in model.parts
    }
    tilts = cmds.keys[jug + ".rotateX"]
    assert len(tilts) == 6 and min(tilts.values()) == -models[1].poses[3].tilt
    assert cmds.selected == ["mine"] and cmds.undo is True

    # Changes to the materials survive a change of the settings.
    steel = "coffeeWorks_models_steel_material"
    cmds.setAttr(steel + ".color", 1, 0, 0)
    settings.recipe = "Espresso"
    maya_scene.create_models(make_models(settings))
    assert cmds.attrs[steel + ".color"] == (1, 0, 0)
    assert jug not in cmds.nodes and not cmds.keys
    assert cmds.attrs[porta + ".translateY"] == pytest.approx(4.5)
    assert maya_scene.has_models() and maya_scene.delete_models()
    assert cmds.nodes == {} and not maya_scene.delete_models()
