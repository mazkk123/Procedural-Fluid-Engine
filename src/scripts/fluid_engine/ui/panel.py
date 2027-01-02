"""The main panel. It contains no Maya code, only a session and a scene."""
from __future__ import annotations

import time

from .. import dependencies
from ..core.surfacing import best_splatter
from ..lighting import make_lights
from ..models import make_models
from ..recipes import RECIPES, is_drink
from ..scene.assets import Asset
from ..session import FluidSession
from ..settings import SimulationSettings
from ..simulation import best_solver, summarise, turbo_available
from .preview import SetupPreview
from .qt import QtCore, QtWidgets
from .sections import (
    ContainerSection,
    EmitterSection,
    FluidSection,
    LightSection,
    LookSection,
    ParticleSection,
    RecipeSection,
    SimulationSection,
)
from .widgets import RunButton

STYLE = """
QPushButton#link { border: none; color: #7fb4dc; text-align: left; padding: 2px; }
QPushButton#link:hover { text-decoration: underline; }
QLabel#error { color: #f0a050; }
"""


def rough_duration(seconds: float) -> str:
    """A duration in words, no more precise than an estimate deserves."""
    if seconds < 60:
        return "under a minute"
    if seconds < 5400:
        minutes = int(round(seconds / 60.0))
        return "about {} minute{}".format(minutes, "" if minutes == 1 else "s")
    return "about {:.1f} hours".format(seconds / 3600.0)


class Follower:
    """Keeps something in the scene in step, but only once the user has added it."""

    def __init__(self, make, create, exists):
        self._make, self._create, self._exists = make, create, exists
        self._current = None

    def add(self, settings: SimulationSettings) -> list:
        self._current = self._make(settings)
        self._create(self._current)
        return self._current

    def update(self, settings: SimulationSettings) -> None:
        if self._current is None:
            return
        items = self._make(settings)
        if items == self._current:
            return  # Leave any changes that were made by hand.
        if self._exists():
            self.add(settings)
        else:
            self.forget()  # Deleted by hand, so leave it at that.

    def forget(self) -> None:
        self._current = None


class FluidPanel:
    """Lays out the sections and runs the simulation from a timer."""

    def __init__(self, session: FluidSession):
        self.session = session
        self.scene = scene = session.scene
        self.lights = Follower(make_lights, scene.create_lights, scene.has_lights)
        self.models = Follower(make_models, scene.create_models, scene.has_models)
        self.settings = SimulationSettings()

        self.container = ContainerSection(2, self._load_asset, self._fit_selection)
        self.emitter = EmitterSection(
            4, self._centre_emitter, self._create_models, self._remove_models
        )
        self.look = LookSection(7, self._copy_mesh)
        self.sections = [
            RecipeSection(1, self._recipe_chosen),
            self.container,
            FluidSection(3),
            self.emitter,
            ParticleSection(5, self._limit_drawing),
            SimulationSection(6),
            self.look,
            LightSection(8, self._create_lights, self._remove_lights),
        ]

        self.widget = QtWidgets.QWidget()
        self.widget.setObjectName("coffeeWorksPanel")
        self.widget.setStyleSheet(STYLE)
        layout = QtWidgets.QVBoxLayout(self.widget)
        layout.setContentsMargins(6, 6, 6, 6)
        self.preview = SetupPreview()
        self.preview.emitter_moved.connect(self._emitter_dragged)
        layout.addWidget(self.preview)
        layout.addWidget(self._build_sections(), 1)
        layout.addWidget(self._build_footer())

        self.timer = QtCore.QTimer(self.widget)
        self.timer.timeout.connect(self._tick)
        # Scene updates wait for a pause, so that dragging a slider is smooth.
        self.scene_timer = QtCore.QTimer(self.widget)
        self.scene_timer.setSingleShot(True)
        self.scene_timer.setInterval(80)
        self.scene_timer.timeout.connect(self._update_scene)
        for section in self.sections:
            section.on_change = self._settings_changed
        self._load_settings(self.settings)

    def _build_sections(self):
        # Kept as an attribute so that it can be locked during a simulation.
        self.steps = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.steps)
        layout.setContentsMargins(0, 0, 4, 0)
        for section in self.sections:
            layout.addWidget(section.widget)
        layout.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(self.steps)
        # The labels of every section line up in one column.
        items = [
            section.form.itemAt(row, QtWidgets.QFormLayout.LabelRole)
            for section in self.sections
            for row in range(section.form.rowCount())
        ]
        labels = [item.widget() for item in items if item is not None]
        width = max(label.sizeHint().width() for label in labels)
        for label in labels:
            label.setMinimumWidth(width)
        return scroll

    def _build_footer(self):
        footer = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(footer)
        layout.setContentsMargins(0, 4, 0, 0)

        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.problem = QtWidgets.QLabel()
        self.problem.setObjectName("error")
        self.problem.setWordWrap(True)
        layout.addWidget(self.problem)

        self.turbo_button = QtWidgets.QPushButton("Install the fast engine...")
        self.turbo_button.setToolTip(
            "Adds Numba, which makes simulations many times faster\n"
            "and allows up to a million particles."
        )
        self.turbo_button.clicked.connect(lambda *_: self._install_turbo())
        self.turbo_button.setVisible(not turbo_available())
        layout.addWidget(self.turbo_button)

        self.run_button = RunButton("Simulate")
        self.run_button.clicked.connect(self._run_clicked)
        layout.addWidget(self.run_button)

        row = QtWidgets.QHBoxLayout()
        self.guides = QtWidgets.QCheckBox("Show guides")
        self.guides.setToolTip("Draw the emitter and container in the viewport.")
        self.guides.toggled.connect(lambda *_: self._attempt(self._update_guides))
        row.addWidget(self.guides)
        row.addStretch(1)
        self.delete_button = QtWidgets.QPushButton("Delete fluid")
        self.delete_button.clicked.connect(lambda *_: self._delete_fluid())
        row.addWidget(self.delete_button)
        self.reset_button = QtWidgets.QPushButton("Reset settings")
        self.reset_button.clicked.connect(lambda *_: self._reset())
        row.addWidget(self.reset_button)
        layout.addLayout(row)

        self.status = QtWidgets.QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        return footer

    # Settings

    def _load_settings(self, settings: SimulationSettings) -> None:
        for section in self.sections:
            section.load(settings)
        self._settings_changed()

    def _settings_changed(self) -> None:
        for section in self.sections:
            section.store(self.settings)
        for section in self.sections:
            section.adapt(self.settings)
        self._update_summary()
        self.scene_timer.start()

    def _update_scene(self) -> None:
        self._attempt(self.scene.update_look, self.settings)
        self._attempt(self.lights.update, self.settings)
        self._attempt(self.models.update, self.settings)
        if self.guides.isChecked():
            self._attempt(self._update_guides)

    def _update_summary(self) -> None:
        summary = summarise(self.settings)
        self.preview.show_setup(self.settings, summary)
        fill = "Fills {:.0%} of the container.  ".format(summary.fill)
        self.summary.setText(
            "{}{:,} particles, {} frames, {:,.0f} MB on disk".format(
                fill if summary.fill else "",
                self.settings.particle_count,
                self.settings.frame_count,
                max(summary.cache_bytes / 1e6, 1.0),
            )
        )
        self.problem.setText("\n".join(summary.problems))
        self.problem.setVisible(bool(summary.problems))
        self.run_button.setEnabled(not summary.problems)

    def _recipe_chosen(self, name: str) -> None:
        """Start from settings that suit the recipe."""
        for section in self.sections:
            section.store(self.settings)
        for key, value in RECIPES[name].suggestions.items():
            setattr(self.settings, key, value)
        if is_drink(name) and self.settings.container_type == "Floor only":
            self.settings.container_type = "Cup"
        self._load_settings(self.settings)
        if is_drink(name) and summarise(self.settings).problems:
            self._centre_emitter()
        self.status.setText(RECIPES[name].summary)

    def _reset(self) -> None:
        self._load_settings(SimulationSettings())
        self.status.setText("Settings reset. The scene was not changed.")

    # Scene actions

    def _attempt(self, action, *arguments) -> bool:
        """Run a scene action, showing any failure instead of raising it."""
        try:
            action(*arguments)
        except Exception as error:  # Maya commands raise many different types.
            self.status.setText("Error: {}".format(error))
            return False
        return True

    def _load_asset(self, asset: Asset) -> bool:
        loaded = self._attempt(self.scene.load_asset, asset)
        if loaded:
            self.status.setText("Loaded {}.".format(asset.name.lower()))
            if asset.kind == "cup" and not asset.settings:
                self.status.setText(
                    "Loaded {}. Select it and press Fit to selected object.".format(
                        asset.name.lower()
                    )
                )
        return loaded

    def _fit_selection(self) -> None:
        bounds = self.scene.selection_bounds()
        if bounds is None:
            self.status.setText("Select an object in the viewport first.")
            return
        low, high = bounds
        width = min(high[0] - low[0], high[2] - low[2])
        height = high[1] - low[1]
        if width <= 0.0 or height <= 0.0:
            self.status.setText("The selected object is flat, so it cannot hold fluid.")
            return
        wall = 0.05 * width  # An allowance for the thickness of the model.
        self.container.set_values(
            {
                "container_center": (
                    0.5 * (low[0] + high[0]),
                    low[1] + min(wall, 0.5 * height),
                    0.5 * (low[2] + high[2]),
                ),
                "container_radius": 0.5 * width - wall,
                "container_top_radius": 0.5 * width - wall,
                "container_height": height - min(wall, 0.5 * height),
            }
        )
        if self.settings.container_type == "Floor only":
            self.container.set_values({"container_type": "Cup"})
        self.status.setText("Container fitted. Turn on Show guides to check it.")

    def _centre_emitter(self) -> None:
        settings = self.settings
        x, floor, z = settings.container_center
        walls = [settings.container_radius]
        if settings.container_type == "Cup":
            walls.append(settings.container_top_radius)
        values = {}
        poured = is_drink(settings.recipe)
        if settings.container_type != "Floor only" and not poured:
            values["emitter_radius"] = min(settings.emitter_radius, 0.9 * min(walls))
        base = floor
        if settings.container_type != "Floor only":
            base += settings.container_height
        # Spouts are a little above the rim, and a block stands on it.
        above = 0.3 * settings.container_height if poured else settings.emitter_height / 2
        values["emitter_center"] = (x, base + above, z)
        self.emitter.set_values(values)

    def _emitter_dragged(self, x: float, y: float) -> None:
        z = self.settings.emitter_center[2]
        self.emitter.set_values({"emitter_center": (x, y, z)})

    def _install_turbo(self) -> None:
        answer = QtWidgets.QMessageBox.question(
            self.widget,
            "Install the fast engine",
            "Download and install Numba (about 100 MB)?\n\n"
            "Maya will be unresponsive until it is done.",
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        if self._attempt(dependencies.install_numba):
            best_solver.cache_clear()
            best_splatter.cache_clear()
            ready = turbo_available()
            self.turbo_button.setVisible(not ready)
            self._update_summary()
            self.status.setText(
                "The fast engine is ready."
                if ready
                else "The fast engine does not work in this version of Maya."
            )

    def _limit_drawing(self, percent: int) -> None:
        self.look.set_values({"viewport_percent": percent})

    def _copy_mesh(self) -> None:
        def copy():
            self.status.setText("Created {}.".format(self.scene.copy_mesh()))

        self._attempt(copy)

    def _create_lights(self) -> None:
        def create():
            count = len(self.lights.add(self.settings))
            self.status.setText("Created {} lights.".format(count))

        self._attempt(create)

    def _remove_lights(self) -> None:
        def remove():
            found = self.scene.delete_lights()
            self.lights.forget()
            self.status.setText("Lights removed." if found else "There are no lights.")

        self._attempt(remove)

    def _create_models(self) -> None:
        def create():
            models = self.models.add(self.settings)
            words = " and ".join(model.name.lower() for model in models)
            self.status.setText("Added the {}.".format(words))

        self._attempt(create)

    def _remove_models(self) -> None:
        def remove():
            found = self.scene.delete_models()
            self.models.forget()
            self.status.setText("Models removed." if found else "There are no models.")

        self._attempt(remove)

    def _update_guides(self) -> None:
        if self.guides.isChecked():
            self.session.show_guides(self.settings)
        else:
            self.scene.hide_guides()

    def _delete_fluid(self) -> None:
        def delete():
            found = self.scene.delete_fluid()
            self.status.setText("Fluid deleted." if found else "There is no fluid.")

        self._attempt(delete)

    # Simulation

    def _run_clicked(self) -> None:
        if self.session.running:
            self.session.cancel()
            self._finish("Cancelled. The finished frames can still be played.")
            return
        if self._attempt(self.session.start, self.settings):
            self._set_running(True)
            self.status.setText("Starting. The first run can take a few seconds.")
            self._started = time.time()
            self.timer.start(0)

    def _tick(self) -> None:
        try:
            progress = self.session.tick()
        except Exception as error:
            self._finish("Simulation stopped: {}".format(error))
            return
        if progress is None:
            self._finish("Done. Press play in the timeline to watch the result.")
            return
        fraction = progress.fraction
        self.run_button.show_progress("Cancel  ({:.0%})".format(fraction), fraction)
        words = "Frame {} of {}".format(progress.frames_done, progress.frame_count)
        elapsed = time.time() - self._started
        if fraction > 0.02 and elapsed > 3.0:
            left = rough_duration(elapsed * (1.0 - fraction) / fraction)
            words += ", {} left".format(left)
        self.status.setText(words)

    def _finish(self, message: str) -> None:
        self.timer.stop()
        self._set_running(False)
        self.status.setText(message)

    def _set_running(self, running: bool) -> None:
        for widget in (
            self.preview,
            self.steps,
            self.turbo_button,
            self.delete_button,
            self.reset_button,
            self.guides,
        ):
            widget.setEnabled(not running)
        self.run_button.show_progress("Cancel" if running else "Simulate", 0.0)
