import pytest

pytest.importorskip("PySide6")

from fluid_engine.session import FluidSession  # noqa: E402
from fluid_engine.settings import FLUID_PRESETS, SimulationSettings  # noqa: E402
from fluid_engine.ui.fields import Field  # noqa: E402
from fluid_engine.ui.glyphs import Glyph  # noqa: E402
from fluid_engine.ui.panel import FluidPanel, rough_duration  # noqa: E402
from fluid_engine.ui.qt import QtCore, QtWidgets  # noqa: E402
from fluid_engine.ui.sections import Section  # noqa: E402


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def panel(app, scene):
    return FluidPanel(FluidSession(scene))


def press(field, choice):
    field.buttons[choice].click()


def finish(panel):
    while panel.session.running:
        panel._tick()
    panel._tick()


def test_bases_are_abstract(app):
    for base in (Field, Glyph, Section):
        with pytest.raises(TypeError, match="abstract"):
            base()


def test_every_setting_has_exactly_one_field(panel):
    names = [name for section in panel.sections for name in section.fields]
    assert sorted(names) == sorted(SimulationSettings().__dict__)


def test_defaults_survive_the_round_trip(panel):
    for name, value in SimulationSettings().__dict__.items():
        assert getattr(panel.settings, name) == pytest.approx(value), name
    assert panel.sections[2].preset.get() == "Water"


@pytest.mark.parametrize("name", FLUID_PRESETS)
def test_presets(panel, scene, name):
    fluid = panel.sections[2]
    press(fluid.preset, name)
    for key, value in FLUID_PRESETS[name].values().items():
        assert getattr(panel.settings, key) == pytest.approx(value)
    assert fluid.preset.get() == name
    assert fluid.roast.widget.isHidden() == (name != "Coffee")


def test_roast_then_custom(panel, scene):
    fluid = panel.sections[2]
    press(fluid.preset, "Coffee")
    press(fluid.roast, "Dark")
    assert panel.scene_timer.isActive()
    panel._update_scene()
    assert scene.colour == panel.settings.colour == (0.6, 0.27, 0.2)
    assert fluid.preset.get() == "Coffee"
    fluid.fields["viscosity"].widget.set_value(1.23, by_user=True)
    assert panel.settings.viscosity == 1.23
    assert fluid.preset.get() is None


def test_quality_and_count_stay_in_step(panel):
    particles = panel.sections[4]
    press(particles.quality, "Ultra")
    assert panel.settings.particle_count == 100000
    assert panel.settings.viewport_percent == 100
    assert "100,000" in particles.header.summary
    press(particles.quality, "Extreme")
    assert panel.settings.viewport_percent == 20
    particles.fields["particle_count"].widget.set_share(1.0)
    assert panel.settings.particle_count == 1000000
    assert particles.quality.get() is None


def test_problem_disables_the_button_and_centring_fixes_it(panel):
    panel.emitter.fields["emitter_center"].boxes[0].setValue(9)
    assert not panel.run_button.isEnabled() and "sticks out" in panel.problem.text()
    panel._centre_emitter()
    assert panel.run_button.isEnabled()


def test_fit_to_selection(panel, scene):
    panel._fit_selection()
    assert "Select an object" in panel.status.text()
    scene.bounds = ((0.0, 0.0, 0.0), (4.0, 5.0, 6.0))
    panel._fit_selection()
    assert panel.settings.container_center == pytest.approx((2, 0.2, 3))
    assert panel.settings.container_radius == pytest.approx(1.8)


def test_assets(panel, scene):
    panel.container.set_values({"container_height": 1.0})
    buttons = {
        b.text(): b for b in panel.container.body.findChildren(QtWidgets.QToolButton)
    }
    assert "Machine 1" in buttons and "Mug" not in buttons  # its model is missing
    buttons["Cup"].click()
    assert scene.assets == ["Cup"] and panel.settings.container_height == 3.5


def test_simulate_cancel_and_lock(panel, scene):
    panel.sections[4].set_values({"particle_count": 100})
    panel.sections[5].set_values({"frame_count": 4})
    panel.run_button.click()
    assert panel.run_button.text().startswith("Cancel") and not panel.steps.isEnabled()
    finish(panel)
    assert panel.status.text().startswith("Done") and panel.steps.isEnabled()
    assert scene.frames[-1] == (4, 4)
    panel.run_button.click()
    panel._tick()
    panel.run_button.click()
    assert panel.status.text().startswith("Cancelled") and not panel.timer.isActive()


def test_guides_and_scene_errors(panel, scene):
    panel.guides.click()
    assert set(scene.guides) == {"emitter", "container"}
    panel.guides.click()
    assert scene.guides is None

    def fail(*_):
        raise RuntimeError("no plug-in")

    scene.create_fluid = fail
    panel.run_button.click()
    assert "no plug-in" in panel.status.text() and panel.steps.isEnabled()


def test_reset(panel):
    panel.sections[1].set_values({"container_type": "Box"})
    panel.reset_button.click()
    assert panel.settings == SimulationSettings()


def test_dragging_the_fluid_in_the_preview(panel):
    from PySide6 import QtTest

    panel.widget.resize(420, 900)
    panel.widget.show()
    preview = panel.preview
    x, y, z = panel.settings.emitter_center
    start = preview.to_pixels(x, y).toPoint()
    target = preview.to_pixels(x, y + 1.0).toPoint()
    left = QtCore.Qt.LeftButton
    QtTest.QTest.mousePress(preview, left, pos=start)
    QtTest.QTest.mouseMove(preview, target)
    QtTest.QTest.mouseRelease(preview, left, pos=target)
    assert panel.settings.emitter_center == pytest.approx((x, y + 1.0, z), abs=0.05)
    # Pressing the background must not grab anything.
    QtTest.QTest.mousePress(preview, left, pos=QtCore.QPoint(2, 2))
    QtTest.QTest.mouseMove(preview, target)
    assert panel.settings.emitter_center[1] == pytest.approx(y + 1.0, abs=0.05)
    panel.widget.hide()


def test_value_slider(panel):
    from PySide6 import QtTest

    slider = panel.sections[2].fields["viscosity"].widget
    slider.start_typing()
    slider.editor.setText("7.5")
    QtTest.QTest.keyClick(slider.editor, QtCore.Qt.Key_Return)
    assert panel.settings.viscosity == 7.5 and slider.editor.isHidden()
    QtTest.QTest.keyClick(slider, QtCore.Qt.Key_Right)
    assert panel.settings.viscosity == pytest.approx(7.6)
    slider.start_typing()
    slider.editor.setText("1")
    QtTest.QTest.keyClick(slider.editor, QtCore.Qt.Key_Escape)
    assert panel.settings.viscosity == pytest.approx(7.6) and slider.editor.isHidden()
    for text, expected in (("rubbish", 7.6), ("nan", 7.6), ("99", 10.0)):
        slider.start_typing()
        slider.editor.setText(text)
        slider._finish_typing()
        assert panel.settings.viscosity == pytest.approx(expected)


def test_more_options_and_irrelevant_fields(panel):
    container = panel.sections[1]
    rim = container.fields["container_top_radius"].widget
    assert rim.isHidden()
    container.more.click()
    assert not rim.isHidden()
    press(container.type, "Box")
    assert rim.isHidden() and container.header.summary.startswith("Box")


def test_look_switches_without_simulating(panel, scene):
    look = panel.look
    size, detail = look.fields["particle_size"], look.fields["surface_detail"]
    assert detail.widget.isHidden() and not size.widget.isHidden()
    press(look.kind, "Surface")
    assert size.widget.isHidden() and not detail.widget.isHidden()
    assert look.more.isHidden()  # nothing would appear
    panel._update_scene()
    assert scene.look.display_as == "Surface" and not panel.session.running


def test_copying_the_mesh(panel, scene):
    panel._copy_mesh()
    assert "no fluid" in panel.status.text()
    scene.fluid = object()
    panel._copy_mesh()
    assert panel.status.text() == "Created copy."


def test_lights_follow_the_settings_once_created(panel, scene):
    lights = panel.sections[7]
    press(lights.fields["light_rig"], "Sunlight")
    panel._update_scene()
    assert scene.lights == []
    panel._create_lights()
    assert [light.name for light in scene.lights] == ["sun", "sky"]
    untouched = scene.lights
    panel.sections[2].set_values({"viscosity": 1.0})
    panel._update_scene()
    assert scene.lights is untouched  # manual changes survive unrelated edits
    lights.set_values({"light_brightness": 2.0})
    panel._update_scene()
    assert scene.lights[0].intensity == pytest.approx(2.2)
    scene.lights = []  # deleted by hand
    lights.set_values({"light_brightness": 1.0})
    panel._update_scene()
    assert scene.lights == []
    panel._remove_lights()
    assert "no lights" in panel.status.text()


def test_without_the_fast_engine(app, scene, monkeypatch):
    from fluid_engine import dependencies, simulation
    from fluid_engine.core.solver import SPHSolver

    class Fake(SPHSolver):
        pass

    # A real cache is needed, because installing clears it.
    installed = []
    from functools import lru_cache

    fake = lru_cache()(lambda: Fake if installed else SPHSolver)
    monkeypatch.setattr(simulation, "best_solver", fake)
    monkeypatch.setattr("fluid_engine.ui.panel.best_solver", fake)
    monkeypatch.setattr(dependencies, "install_numba", lambda: installed.append(1))
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question", lambda *_: QtWidgets.QMessageBox.Yes
    )
    panel = FluidPanel(FluidSession(scene))
    assert not panel.turbo_button.isHidden()
    press(panel.sections[4].quality, "Extreme")
    assert "fast engine" in panel.problem.text() and not panel.run_button.isEnabled()
    panel.turbo_button.click()
    assert panel.turbo_button.isHidden() and panel.run_button.isEnabled()


def test_rough_duration():
    assert rough_duration(20) == "under a minute"
    assert rough_duration(62) == "about 1 minute"
    assert rough_duration(1500) == "about 25 minutes"
    assert rough_duration(7200) == "about 2.0 hours"


def test_picking_a_drink_sets_everything_up(panel, scene):
    recipe, container, coffee, spouts = panel.sections[:4]
    press(container.type, "Floor only")
    press(recipe.recipe, "Flat white")
    settings = panel.settings
    assert settings.container_type == "Cup" and settings.display_as == "Surface"
    assert settings.frame_count == 300 and coffee.preset.get() == "Coffee"
    assert panel.run_button.isEnabled() and "50%" in panel.summary.text()
    assert (coffee.header.text(), spouts.header.text()) == ("Coffee", "Spouts")
    assert spouts.fields["emitter_radius"].widget.isHidden()
    assert not spouts.fields["emitter_center"].widget.isHidden()
    assert not recipe.fields["foam_share"].widget.isHidden()
    assert not panel.look.materials.widget.isHidden()
    assert settings.swirl == 0.5
    press(recipe.recipe, "Macchiato")
    assert not recipe.fields["milk_share"].widget.isHidden()
    assert panel.run_button.isEnabled()

    press(recipe.recipe, "Espresso")
    assert recipe.fields["foam_share"].widget.isHidden()
    spouts.set_values({"emitter_center": (9, 9, 9)})
    assert not panel.run_button.isEnabled()
    panel._centre_emitter()
    assert panel.run_button.isEnabled()

    press(recipe.recipe, "Single liquid")
    assert settings.swirl == 0.0
    assert settings.frame_count == 120 and panel.look.materials.widget.isHidden()
    assert (coffee.header.text(), spouts.header.text()) == ("Fluid", "Starting shape")
    assert spouts.fields["emitter_center"].widget.isHidden()
    assert not spouts.fields["emitter_radius"].widget.isHidden()


@pytest.mark.parametrize("name", ["Single liquid", "Espresso", "Flat white", "Macchiato"])
def test_preview_draws_and_moves_every_recipe(panel, name):
    from PySide6 import QtTest

    press(panel.sections[0].recipe, name)
    preview = panel.preview
    preview.resize(420, 190)
    assert not preview.grab().isNull()
    x, y, _ = panel.settings.emitter_center
    left = QtCore.Qt.LeftButton
    QtTest.QTest.mousePress(preview, left, pos=preview.to_pixels(x, y).toPoint())
    QtTest.QTest.mouseMove(preview, preview.to_pixels(x, y + 0.5).toPoint())
    assert panel.settings.emitter_center[1] == pytest.approx(y + 0.5, abs=0.05)


def test_running_a_drink(panel, scene):
    press(panel.sections[0].recipe, "Flat white")
    panel.sections[4].set_values({"particle_count": 150})
    panel.sections[0].set_values({"cup_fill": 0.05})
    panel.sections[5].set_values({"frame_count": 24})
    panel.run_button.click()
    finish(panel)
    assert panel.status.text().startswith("Done") and len(scene.fluid.parts) == 3


def test_models_follow_the_settings_once_added(panel, scene):
    buttons = [button.widget for button in panel.emitter.models]
    assert all(button.isHidden() for button in buttons)
    press(panel.sections[0].recipe, "Flat white")
    assert not any(button.isHidden() for button in buttons)
    assert buttons[0].text() == "Add portafilter and jug"
    panel._update_scene()
    assert scene.models == []
    buttons[0].click()
    assert [model.name for model in scene.models] == ["Portafilter", "Milk jug"]
    assert panel.status.text() == "Added the portafilter and milk jug."
    added = scene.models
    panel.look.set_values({"surface_detail": 2.0})
    panel._update_scene()
    assert scene.models is added
    press(panel.sections[0].recipe, "Espresso")
    panel._update_scene()
    assert [model.name for model in scene.models] == ["Portafilter"]
    assert buttons[0].text() == "Add portafilter"
    buttons[1].click()
    assert scene.models == [] and "removed" in panel.status.text()
    panel.emitter.set_values({"emitter_center": (0.367, 5.0, 0.347)})
    panel._update_scene()
    assert scene.models == []
