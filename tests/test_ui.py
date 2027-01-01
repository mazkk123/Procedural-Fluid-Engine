import os

import pytest

pytest.importorskip("PySide6")

from fluid_engine.session import FluidSession  # noqa: E402
from fluid_engine.settings import FLUID_PRESETS, SimulationSettings  # noqa: E402
from fluid_engine.ui.fields import Field  # noqa: E402
from fluid_engine.ui.panel import FluidPanel  # noqa: E402
from fluid_engine.ui.qt import QtWidgets  # noqa: E402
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
    for base in (Field, Section):
        with pytest.raises(TypeError, match="abstract"):
            base()


def test_every_setting_has_exactly_one_field(panel):
    names = [name for section in panel.sections for name in section.fields]
    assert sorted(names) == sorted(SimulationSettings().__dict__)


def test_defaults_survive_the_round_trip(panel):
    for name, value in SimulationSettings().__dict__.items():
        assert getattr(panel.settings, name) == pytest.approx(value), name
    assert panel.sections[1].preset.get() == "Water"


@pytest.mark.parametrize("name", FLUID_PRESETS)
def test_presets(panel, scene, name):
    fluid = panel.sections[1]
    press(fluid.preset, name)
    for key, value in FLUID_PRESETS[name].values().items():
        assert getattr(panel.settings, key) == pytest.approx(value)
    assert fluid.preset.get() == name
    assert fluid.roast.widget.isHidden() == (name != "Coffee")


def test_roast_then_custom(panel, scene):
    fluid = panel.sections[1]
    press(fluid.preset, "Coffee")
    press(fluid.roast, "Dark")
    assert scene.colour == panel.settings.colour == (0.6, 0.27, 0.2)
    assert fluid.preset.get() == "Coffee"
    fluid.fields["viscosity"].box.setValue(1.23)
    assert panel.settings.viscosity == 1.23
    assert fluid.preset.get() is None


def test_quality_and_count_stay_in_step(panel):
    particles = panel.sections[3]
    press(particles.quality, "Ultra")
    assert panel.settings.particle_count == 50000
    assert "50,000" in panel.summary.text()
    particles.fields["particle_count"].slider.setValue(1000)
    assert panel.settings.particle_count == 100000
    assert particles.quality.get() is None


def test_surface_options(panel, scene):
    particles = panel.sections[3]
    smoothing = particles.fields["surface_smoothing"]
    assert scene.shape is None and smoothing.widget.isHidden()
    press(particles.fields["particle_shape"], "Surface")
    assert not smoothing.widget.isHidden()
    assert scene.shape == ("Surface", 1.5, 1.0)
    smoothing.box.setValue(2.5)
    assert scene.shape == ("Surface", 2.5, 1.0)
    scene.shape = None
    particles.fields["particle_size"].box.setValue(2.0)
    assert scene.shape is None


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
    assert buttons["Cup"].isEnabled() and not buttons["Mug"].isEnabled()
    assert os.path.basename("mug.obj") in buttons["Mug"].toolTip()
    buttons["Cup"].click()
    assert scene.assets == ["Cup"] and panel.settings.container_height == 3.5


def test_simulate_cancel_and_lock(panel, scene):
    panel.sections[3].set_values({"particle_count": 100})
    panel.sections[4].set_values({"frame_count": 4})
    panel.run_button.click()
    assert panel.run_button.text() == "Cancel" and not panel.steps.isEnabled()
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
    panel.sections[0].set_values({"container_type": "Box"})
    panel.reset_button.click()
    assert panel.settings == SimulationSettings()
