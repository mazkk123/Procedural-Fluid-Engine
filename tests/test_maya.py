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

    session.start(settings)
    assert cmds.nodes == first
    assert cmds.attrs["coffeeWorks_fluid_cache.cacheFile"] != path
    assert cmds.undo is True and cmds.chunks == 0
    assert maya_scene.delete_fluid() is True and cmds.nodes == {}
    assert maya_scene.delete_fluid() is False


def test_shape_can_change_after_simulating(cmds, maya_scene):
    maya_scene.set_shape("Surface", 2.0, 1.0)  # there is no fluid yet
    assert not cmds.nodes
    FluidSession(maya_scene).start(SimulationSettings(particle_count=100))
    assert cmds.attrs["coffeeWorks_fluid_cache.particleShape"] == 1
    maya_scene.set_shape("Surface", 2.5, 0.5)
    assert cmds.attrs["coffeeWorks_fluid_cache.particleShape"] == 3
    assert cmds.attrs["coffeeWorks_fluid_cache.surfaceSmoothing"] == 2.5
    assert cmds.attrs["coffeeWorks_fluid_cache.surfaceDetail"] == 0.5
    assert cmds.undo is True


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

    def compute(time, shape=0, frames=3, file=path):
        block = fake_maya.DataBlock(
            cacheFile=file, time=fake_maya.MTime(time), startFrame=5,
            cachedFrames=frames, particleRadius=0.5, particleShape=shape,
            surfaceSmoothing=1.0, surfaceDetail=1.0,
        )  # fmt: skip
        node.compute(node.out_mesh, block)
        return block.output.value

    mesh = compute(6)
    assert mesh.points.shape == (24, 3) and len(mesh.faces) == 32
    np.testing.assert_allclose(mesh.points.mean(axis=0), 10)
    np.testing.assert_allclose(compute(6.5).points.mean(axis=0), 15)
    np.testing.assert_allclose(compute(7, frames=2).points.mean(axis=0), 10)
    assert len(compute(7, shape=2).faces) == 320
    surface = compute(6, shape=3)
    assert surface.faces.shape[1] == 4
    np.testing.assert_allclose(surface.points.mean(axis=0), 10, atol=1e-3)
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
