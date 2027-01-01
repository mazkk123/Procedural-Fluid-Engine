"""The steps of the panel, in the order they are used."""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Callable, Dict

from ..core.colliders import COLLIDERS
from ..core.emitters import DISTRIBUTIONS, EMITTERS
from ..scene.assets import Asset, assets_of_kind
from ..settings import (
    COFFEE_ROASTS,
    FLUID_PRESETS,
    MAX_PARTICLES,
    MIN_PARTICLES,
    QUALITY_LEVELS,
    SimulationSettings,
)
from ..shapes import PARTICLE_SHAPES
from ..surface import Surface
from .fields import (
    ChoiceField,
    ColourField,
    Field,
    FrameField,
    NumberField,
    VectorField,
)
from .qt import QtCore, QtGui, QtWidgets


class Section(ABC):
    """A collapsible step that edits part of the settings.

    ``fields`` maps the name of a setting to the field that edits it, so that
    loading and storing work without any code in the subclasses.
    """

    title = ""
    expanded = True

    def __init__(self):
        self.on_change: Callable[[], None] = lambda: None
        self.fields: Dict[str, Field] = {}
        self.widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = QtWidgets.QToolButton()
        self.header.setObjectName("sectionHeader")
        self.header.setText(self.title)
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed
        )
        self.header.toggled.connect(self._set_expanded)
        layout.addWidget(self.header)

        self.body = QtWidgets.QWidget()
        self.form = QtWidgets.QFormLayout(self.body)
        self.form.setContentsMargins(10, 8, 6, 12)
        self.form.setSpacing(6)
        self.form.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        layout.addWidget(self.body)

        self._build()
        self.header.setChecked(self.expanded)
        self._set_expanded(self.expanded)

    @abstractmethod
    def _build(self) -> None:
        """Add this section's fields to the form."""

    def refresh(self) -> None:
        """Update anything that depends on the current values."""

    def load(self, settings: SimulationSettings) -> None:
        for name, field in self.fields.items():
            field.set(getattr(settings, name))
        self.refresh()

    def store(self, settings: SimulationSettings) -> None:
        for name, field in self.fields.items():
            setattr(settings, name, field.get())

    def set_values(self, values: Dict[str, object]) -> None:
        """Change several settings as if the user had edited them."""
        for name, value in values.items():
            self.fields[name].set(value)
        self._changed()

    def add(self, name: str, field: Field) -> Field:
        """Add a field that edits the setting called ``name``."""
        self.fields[name] = field
        return self.add_extra(field, self._changed)

    def add_extra(self, field: Field, on_change: Callable[[], None]) -> Field:
        """Add a field that is a shortcut rather than a setting of its own."""
        label = QtWidgets.QLabel(field.label)
        label.setToolTip(field.widget.toolTip())
        self.form.addRow(label, field.widget)
        field.on_change = on_change
        return field

    def add_button(self, text: str, tip: str, action: Callable[[], None]) -> None:
        button = QtWidgets.QPushButton(text)
        button.setToolTip(tip)
        button.clicked.connect(lambda *_: action())
        self.form.addRow("", button)

    def set_visible(self, field: Field, visible: bool) -> None:
        field.widget.setVisible(visible)
        self.form.labelForField(field.widget).setVisible(visible)

    def _changed(self) -> None:
        self.refresh()
        self.on_change()

    def _set_expanded(self, expanded: bool) -> None:
        self.body.setVisible(expanded)
        self.header.setArrowType(
            QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow
        )


class ContainerSection(Section):
    """The models in the scene and the walls the fluid collides with."""

    title = "1  Container"

    def __init__(
        self, load_asset: Callable[[Asset], bool], fit_selection: Callable[[], None]
    ):
        self._load_asset = load_asset
        self._fit_selection = fit_selection
        super().__init__()

    def _build(self):
        self._add_assets("Machine", "machine")
        self._add_assets("Cup", "cup")
        self.type = self.add(
            "container_type",
            ChoiceField("Collide with", COLLIDERS, "Shape of the invisible walls."),
        )
        self.add_button(
            "Fit to selected object",
            "Size the walls to the object selected in the viewport.\n"
            "The walls do not follow the object if you move it afterwards.",
            self._fit_selection,
        )
        self.add(
            "container_center",
            VectorField("Floor centre", "Middle of the container's floor."),
        )
        self.bottom = self.add(
            "container_radius",
            NumberField("Base radius", 0.05, 20.0, tip="Half the width at the floor."),
        )
        self.top = self.add(
            "container_top_radius",
            NumberField("Rim radius", 0.05, 20.0, tip="Half the width at the rim."),
        )
        self.tall = self.add(
            "container_height",
            NumberField("Height", 0.05, 40.0, tip="From the floor to the rim."),
        )

    def _add_assets(self, label, kind):
        holder = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        for asset in assets_of_kind(kind):
            button = QtWidgets.QToolButton()
            button.setText(asset.name)
            button.setIcon(QtGui.QIcon(asset.thumbnail_path))
            button.setIconSize(QtCore.QSize(48, 48))
            button.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            button.setEnabled(asset.available)
            button.setToolTip(
                "Load the {} into the scene.".format(asset.name.lower())
                if asset.available
                else "Not installed: artefacts/MayaScene/{} is missing.".format(
                    os.path.basename(asset.model)
                )
            )
            button.clicked.connect(lambda *_, a=asset: self._asset_clicked(a))
            layout.addWidget(button)
        layout.addStretch(1)
        self.form.addRow(label, holder)

    def _asset_clicked(self, asset):
        if self._load_asset(asset) and asset.settings:
            self.set_values(asset.settings)

    def refresh(self):
        kind = self.type.get()
        self.set_visible(self.bottom, kind != "Floor only")
        self.set_visible(self.top, kind == "Cup")
        self.set_visible(self.tall, kind != "Floor only")


class FluidSection(Section):
    """What the liquid is and how it behaves."""

    title = "2  Fluid"

    def _build(self):
        self.preset = self.add_extra(
            ChoiceField("Liquid", FLUID_PRESETS, "Sets every value in this step."),
            self._preset_chosen,
        )
        self.roast = self.add_extra(
            ChoiceField("Roast", COFFEE_ROASTS, "Sets the colour of the coffee."),
            self._roast_chosen,
        )
        self.add("colour", ColourField("Colour", "Colour of the particles."))
        self.add(
            "viscosity",
            NumberField(
                "Viscosity", 0.0, 10.0, tip="Higher is thicker, like syrup."
            ),
        )
        self.add(
            "surface_tension",
            NumberField(
                "Surface tension",
                0.0,
                0.5,
                4,
                "Higher pulls the fluid together into droplets.",
            ),
        )
        self.add(
            "bounciness",
            NumberField(
                "Bounciness",
                0.0,
                1.0,
                tip="Speed kept after hitting a wall. 0 does not bounce at all.",
            ),
        )
        self.add(
            "buoyancy",
            NumberField(
                "Buoyancy",
                0.0,
                5.0,
                tip="Lifts loose particles off the surface, like vapour.",
            ),
        )
        self.add(
            "stiffness",
            NumberField(
                "Stiffness",
                0.5,
                10.0,
                tip="Resistance to being squashed. Higher is slower to simulate.",
            ),
        )
        self.add(
            "density",
            NumberField(
                "Density",
                100.0,
                2000.0,
                1,
                "Heavier fluids are less affected by viscosity and hold together "
                "more strongly.",
            ),
        )

    def _preset_chosen(self):
        self.roast.set(None)
        self.set_values(FLUID_PRESETS[self.preset.get()].values())

    def _roast_chosen(self):
        self.set_values({"colour": COFFEE_ROASTS[self.roast.get()]})

    def refresh(self):
        """Highlight the liquid whose values are showing, if there is one."""
        match = None
        for name, preset in FLUID_PRESETS.items():
            colours = [preset.colour]
            if name == "Coffee":
                colours += COFFEE_ROASTS.values()
            values = preset.values()
            values.pop("colour")
            if self.fields["colour"].get() in colours and all(
                abs(self.fields[key].get() - value) < 1e-6
                for key, value in values.items()
            ):
                match = name
        self.preset.set(match)
        self.set_visible(self.roast, match == "Coffee")


class EmitterSection(Section):
    """Where the fluid starts."""

    title = "3  Emitter"

    def __init__(self, centre_over_container: Callable[[], None]):
        self._centre = centre_over_container
        super().__init__()

    def _build(self):
        self.add("emitter_shape", ChoiceField("Shape", EMITTERS))
        self.add(
            "distribution",
            ChoiceField(
                "Spread", DISTRIBUTIONS, "Neat rows, or a natural looking scatter."
            ),
        )
        self.add(
            "emitter_center", VectorField("Centre", "Middle of the block of fluid.")
        )
        self.add_button(
            "Centre over container",
            "Place the fluid above the middle of the container,\n"
            "and narrow it if it is too wide to fall in.",
            self._centre,
        )
        self.add(
            "emitter_radius",
            NumberField("Radius", 0.05, 20.0, tip="Half the width of the fluid."),
        )
        self.add(
            "emitter_height",
            NumberField("Height", 0.05, 40.0, tip="Height of the block of fluid."),
        )
        self.add(
            "initial_velocity",
            VectorField("Velocity", "Speed and direction at the first frame."),
        )


class ParticleSection(Section):
    """How many particles there are and how they look."""

    title = "4  Particles"

    def _build(self):
        self.quality = self.add_extra(
            ChoiceField(
                "Quality",
                QUALITY_LEVELS,
                "Start with a draft, then raise the quality for the final result.",
            ),
            self._quality_chosen,
        )
        self.add(
            "particle_count",
            NumberField(
                "Count",
                MIN_PARTICLES,
                MAX_PARTICLES,
                0,
                "More particles add detail to the same amount of fluid.\n"
                "Their size and mass adjust by themselves.",
            ),
        )
        self.add(
            "particle_size",
            NumberField(
                "Size",
                0.1,
                3.0,
                tip="Drawn size only. At 1 neighbouring particles just touch.",
            ),
        )
        self.add(
            "particle_shape",
            ChoiceField(
                "Shape",
                PARTICLE_SHAPES,
                "Fast plays back quickest with many particles.\n"
                "Render is the roundest. Surface is one liquid skin.\n"
                "You can switch after simulating.",
            ),
        )
        self.add(
            "surface_smoothing",
            NumberField(
                "Smoothing",
                0.5,
                4.0,
                tip="Higher hides the particles, but rounds off splashes.",
            ),
        )
        self.add(
            "surface_detail",
            NumberField(
                "Detail",
                0.5,
                3.0,
                tip="Higher uses smaller faces, but plays back slower.",
            ),
        )
        self.add(
            "neighbour_range",
            NumberField(
                "Cluster radius",
                1.5,
                3.0,
                tip="How far particles affect each other, in particle spacings.\n"
                "Higher is smoother but slower.",
            ),
        )

    def _quality_chosen(self):
        self.set_values({"particle_count": QUALITY_LEVELS[self.quality.get()]})

    def refresh(self):
        count = self.fields["particle_count"].get()
        names = [name for name, value in QUALITY_LEVELS.items() if value == count]
        self.quality.set(names[0] if names else None)
        shape = PARTICLE_SHAPES[self.fields["particle_shape"].get()]
        for name in ("surface_smoothing", "surface_detail"):
            self.set_visible(self.fields[name], isinstance(shape, Surface))


class SimulationSection(Section):
    """Timing and world settings."""

    title = "5  Timing"
    expanded = False

    def _build(self):
        self.add("start_frame", FrameField("Start frame", -100000, 100000))
        self.add("frame_count", FrameField("Frames", 2, 2000, "Length of the result."))
        self.add(
            "time_step",
            NumberField(
                "Seconds per frame",
                0.001,
                0.05,
                3,
                "Lower is slow motion. Higher is faster fluid, but takes longer.",
            ),
        )
        self.add("gravity", VectorField("Gravity", "Normally 0, -9.8, 0."))
