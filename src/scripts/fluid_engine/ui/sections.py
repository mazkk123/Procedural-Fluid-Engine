"""The steps of the panel, in the order they are used."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Dict, List, NamedTuple, Union

from ..core.colliders import COLLIDERS
from ..core.emitters import DISTRIBUTIONS, EMITTERS
from ..lighting import LIGHT_RIGS
from ..recipes import RECIPES, has_milk, is_drink, make_recipe
from ..representations import SKINS
from ..scene.assets import Asset, assets_of_kind
from ..settings import (
    COFFEE_ROASTS,
    COMFORTABLE_VIEWPORT_PARTICLES,
    FLUID_PRESETS,
    MATERIAL_STYLES,
    MAX_PARTICLES,
    MIN_PARTICLES,
    QUALITY_LEVELS,
    SimulationSettings,
)
from ..shapes import PARTICLE_SHAPES
from .fields import (
    ChoiceField,
    ColourField,
    Field,
    FrameField,
    NumberField,
    VectorField,
)
from .glyphs import (
    BoxGlyph,
    CupGlyph,
    CylinderGlyph,
    DotsGlyph,
    DropGlyph,
    EspressoGlyph,
    FlatWhiteGlyph,
    FloorGlyph,
    LayersGlyph,
    MacchiatoGlyph,
    SpotGlyph,
    StirredGlyph,
    StudioGlyph,
    SunGlyph,
    TankGlyph,
    WaveGlyph,
)
from .qt import QtCore, QtGui, QtWidgets
from .widgets import StepHeader


class ButtonRow(NamedTuple):
    """A button in a form, which can be hidden just like a field."""

    widget: QtWidgets.QPushButton


class Section(ABC):
    """A collapsible step that edits part of the settings.

    ``fields`` maps the name of a setting to the field that edits it, so that
    loading and storing work without any code in the subclasses. Fields added
    as ``advanced`` stay out of sight until the user asks for more options.
    """

    title = ""
    expanded = True

    def __init__(self, number: int):
        self.on_change: Callable[[], None] = lambda: None
        self.fields: Dict[str, Field] = {}
        self._advanced: List[QtWidgets.QWidget] = []
        self._irrelevant: List[QtWidgets.QWidget] = []
        self.widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = StepHeader(number, self.title)
        layout.addWidget(self.header)
        self.body = QtWidgets.QWidget()
        self.form = QtWidgets.QFormLayout(self.body)
        self.form.setContentsMargins(8, 8, 4, 10)
        self.form.setSpacing(6)
        self.form.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        layout.addWidget(self.body)

        self.more = QtWidgets.QPushButton()
        self.more.setObjectName("link")
        self.more.setCheckable(True)
        self.more.toggled.connect(lambda *_: self._update_rows())
        self._build()
        self.form.addRow("", self.more)
        self._update_rows()

        self.header.toggled.connect(self.body.setVisible)
        self.header.setChecked(self.expanded)
        self.body.setVisible(self.expanded)

    @abstractmethod
    def _build(self) -> None:
        """Add this section's fields to the form."""

    @abstractmethod
    def describe(self) -> str:
        """The current choice in a few words, for the header."""

    def refresh(self) -> None:
        """Update anything that depends on the current values."""

    def adapt(self, settings: SimulationSettings) -> None:
        """React to settings in other sections, such as the recipe."""

    def load(self, settings: SimulationSettings) -> None:
        for name, field in self.fields.items():
            field.set(getattr(settings, name))
        self._refresh()

    def store(self, settings: SimulationSettings) -> None:
        for name, field in self.fields.items():
            setattr(settings, name, field.get())

    def set_values(self, values: Dict[str, object]) -> None:
        """Change several settings as if the user had edited them."""
        for name, value in values.items():
            self.fields[name].set(value)
        self._changed()

    def add(self, name: str, field: Field, advanced=False) -> Field:
        """Add a field that edits the setting called ``name``."""
        self.fields[name] = field
        self.add_extra(field, self._changed)
        if advanced:
            self._advanced.append(field.widget)
        return field

    def add_extra(self, field: Field, on_change: Callable[[], None]) -> Field:
        """Add a field that is a shortcut rather than a setting of its own."""
        label = QtWidgets.QLabel(field.label)
        label.setToolTip(field.widget.toolTip())
        self.form.addRow(label, field.widget)
        field.on_change = on_change
        return field

    def add_button(self, text: str, tip: str, action: Callable[[], None]) -> ButtonRow:
        button = QtWidgets.QPushButton(text)
        button.setToolTip(tip)
        button.clicked.connect(lambda *_: action())
        self.form.addRow("", button)
        return ButtonRow(button)

    def set_relevant(self, field: Union[Field, ButtonRow], relevant: bool) -> None:
        """Hide a field completely while it has no effect."""
        if field.widget in self._irrelevant:
            self._irrelevant.remove(field.widget)
        if not relevant:
            self._irrelevant.append(field.widget)

    def _changed(self) -> None:
        self._refresh()
        self.on_change()

    def _refresh(self) -> None:
        self.refresh()
        self.header.set_summary(self.describe())
        self._update_rows()

    def _update_rows(self) -> None:
        self.more.setVisible(
            any(widget not in self._irrelevant for widget in self._advanced)
        )
        self.more.setText(
            "Fewer options" if self.more.isChecked() else "More options..."
        )
        for row in range(self.form.rowCount()):
            label = self.form.itemAt(row, QtWidgets.QFormLayout.LabelRole)
            item = self.form.itemAt(row, QtWidgets.QFormLayout.FieldRole)
            widget = item.widget() if item else None
            if widget in (None, self.more):
                continue
            shown = widget not in self._irrelevant and (
                self.more.isChecked() or widget not in self._advanced
            )
            widget.setVisible(shown)
            if label:
                label.widget().setVisible(shown)


class RecipeSection(Section):
    """What to make. The other steps start from values that suit it."""

    title = "Drink"

    def __init__(self, number: int, recipe_chosen: Callable[[str], None]):
        self._recipe_chosen = recipe_chosen
        super().__init__(number)

    def _build(self):
        self.recipe = self.add(
            "recipe",
            ChoiceField(
                "Make",
                RECIPES,
                "\n".join(
                    "{}: {}".format(name, recipe.summary)
                    for name, recipe in RECIPES.items()
                )
                + "\nPicking one also sets the liquid, timing and look to suit it.",
                {
                    "Single liquid": DropGlyph(),
                    "Espresso": EspressoGlyph(),
                    "Flat white": FlatWhiteGlyph(),
                    "Macchiato": MacchiatoGlyph(),
                },
            ),
        )
        self.recipe.on_change = self._picked
        self.fill = self.add(
            "cup_fill",
            NumberField(
                "Cup fill",
                0.05,
                0.95,
                2,
                "How full the cup is at the end, by volume.",
                ends=("Shot", "Brimming"),
            ),
        )
        self.milk = [
            self.add(
                "milk_share",
                NumberField(
                    "Milk",
                    0.1,
                    0.95,
                    2,
                    "Share of the drink that is milk. A flat white has about\n"
                    "two parts of milk to one of espresso.",
                    ends=("Strong", "Milky"),
                ),
            ),
            self.add(
                "foam_share",
                NumberField(
                    "Foam",
                    0.02,
                    0.6,
                    2,
                    "Share of the milk that is foam. It is poured last and floats.",
                    ends=("Flat", "Frothy"),
                ),
            ),
        ]
        self.blending = self.add(
            "blending",
            NumberField(
                "Blending",
                0.0,
                1.0,
                2,
                "How quickly the liquids mix where they swirl around each other.\n"
                "Where the drink is still, they stay in layers.",
                ends=("Layered", "Stirred"),
            ),
        )
        self.add(
            "swirl",
            NumberField(
                "Swirl",
                0.0,
                1.0,
                2,
                "Keeps eddies spinning for longer, which stirs the cup.",
                ends=("Calm", "Lively"),
            ),
        )

    def _picked(self):
        self._refresh()
        self._recipe_chosen(self.recipe.get())

    def refresh(self):
        name = self.recipe.get()
        poured = is_drink(name)
        self.set_relevant(self.fill, poured)
        self.set_relevant(self.blending, poured)
        for field in self.milk:
            self.set_relevant(field, has_milk(name))

    def describe(self):
        return self.recipe.get()


class ContainerSection(Section):
    """The models in the scene and the walls the fluid collides with."""

    title = "Container"

    def __init__(
        self,
        number: int,
        load_asset: Callable[[Asset], bool],
        fit_selection: Callable[[], None],
    ):
        self._load_asset = load_asset
        self._fit_selection = fit_selection
        super().__init__(number)

    def _build(self):
        self._add_assets()
        self.type = self.add(
            "container_type",
            ChoiceField(
                "Walls",
                COLLIDERS,
                "The invisible shape that holds the fluid.",
                {"Cup": CupGlyph(), "Box": TankGlyph(), "Floor only": FloorGlyph()},
            ),
        )
        self.add_button(
            "Fit to selected object",
            "Size the walls to the object selected in the viewport.\n"
            "The walls do not follow the object if you move it afterwards.",
            self._fit_selection,
        )
        self.bottom = self.add(
            "container_radius",
            NumberField(
                "Base radius", 0.05, 20.0, 2, "Half the width at the floor.", power=2
            ),
            advanced=True,
        )
        self.top = self.add(
            "container_top_radius",
            NumberField(
                "Rim radius", 0.05, 20.0, 2, "Half the width at the rim.", power=2
            ),
            advanced=True,
        )
        self.tall = self.add(
            "container_height",
            NumberField("Height", 0.05, 40.0, 2, "From floor to rim.", power=2),
            advanced=True,
        )
        self.add(
            "container_center",
            VectorField("Floor centre", "Middle of the container's floor."),
            advanced=True,
        )

    def _add_assets(self):
        holder = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        # Models that are not on disk are left out rather than shown disabled.
        for asset in assets_of_kind("machine") + assets_of_kind("cup"):
            if not asset.available:
                continue
            button = QtWidgets.QToolButton()
            button.setText(asset.name)
            button.setIcon(QtGui.QIcon(asset.thumbnail_path))
            button.setIconSize(QtCore.QSize(48, 48))
            button.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            button.setToolTip(
                "Add the {} to the scene.".format(asset.name.lower())
            )
            button.clicked.connect(lambda *_, a=asset: self._asset_clicked(a))
            layout.addWidget(button)
        layout.addStretch(1)
        self.form.addRow(QtWidgets.QLabel("Add model"), holder)

    def _asset_clicked(self, asset):
        if self._load_asset(asset) and asset.settings:
            self.set_values(asset.settings)

    def refresh(self):
        kind = self.type.get()
        self.set_relevant(self.bottom, kind != "Floor only")
        self.set_relevant(self.top, kind == "Cup")
        self.set_relevant(self.tall, kind != "Floor only")

    def describe(self):
        if self.type.get() == "Floor only":
            return "Floor only"
        return "{}, {:g} high".format(self.type.get(), self.tall.get())


class FluidSection(Section):
    """What the liquid is and how it behaves."""

    title = "Fluid"

    def _build(self):
        self.preset = self.add_extra(
            ChoiceField(
                "Liquid",
                FLUID_PRESETS,
                "Sets every value in this step.",
                {name: DropGlyph(p.colour) for name, p in FLUID_PRESETS.items()},
            ),
            self._preset_chosen,
        )
        self.roast = self.add_extra(
            ChoiceField(
                "Roast",
                COFFEE_ROASTS,
                "Sets the colour of the coffee.",
                {name: DropGlyph(colour) for name, colour in COFFEE_ROASTS.items()},
            ),
            self._roast_chosen,
        )
        self.add("colour", ColourField("Colour", "Click to pick another colour."))
        self.add(
            "clarity",
            NumberField(
                "Clarity",
                0.0,
                1.0,
                2,
                "How see-through the liquid is when it is shown as a surface.",
                ends=("Solid", "Clear"),
            ),
        )
        self.add(
            "viscosity",
            NumberField(
                "Thickness", 0.0, 10.0, 2, "Viscosity.", ends=("Runny", "Syrupy")
            ),
        )
        self.add(
            "bounciness",
            NumberField(
                "Bounce",
                0.0,
                1.0,
                2,
                "Speed kept after hitting a wall.",
                ends=("Dead", "Lively"),
            ),
        )
        self.add(
            "surface_tension",
            NumberField(
                "Surface tension",
                0.0,
                0.5,
                4,
                "How strongly the fluid pulls itself into droplets.",
                ends=("Spreads", "Beads"),
            ),
            advanced=True,
        )
        self.add(
            "buoyancy",
            NumberField(
                "Buoyancy",
                0.0,
                5.0,
                2,
                "Lifts loose particles off the surface.",
                ends=("Liquid", "Vapour"),
            ),
            advanced=True,
        )
        self.add(
            "stiffness",
            NumberField(
                "Stiffness",
                0.5,
                10.0,
                2,
                "Resistance to being squashed. Higher is slower to simulate.",
                ends=("Squashy", "Firm"),
            ),
            advanced=True,
        )
        self.add(
            "density",
            NumberField(
                "Density",
                100.0,
                2000.0,
                1,
                "Heavier fluids are less affected by thickness and hold together "
                "more strongly.",
                ends=("Light", "Heavy"),
            ),
            advanced=True,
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
        self.set_relevant(self.roast, match == "Coffee")

    def adapt(self, settings):
        # In a drink this is only the first of the liquids.
        self.header.setText("Coffee" if is_drink(settings.recipe) else self.title)

    def describe(self):
        return self.preset.get() or "Custom"


class EmitterSection(Section):
    """Where the fluid starts."""

    title = "Starting shape"

    _poured = False

    def __init__(
        self,
        number: int,
        centre_over_container: Callable[[], None],
        create_models: Callable[[], None],
        remove_models: Callable[[], None],
    ):
        self._centre = centre_over_container
        self._create_models, self._remove_models = create_models, remove_models
        super().__init__(number)

    def _build(self):
        self.add(
            "emitter_shape",
            ChoiceField(
                "Shape",
                EMITTERS,
                "The block of fluid at the first frame.",
                {"Cylinder": CylinderGlyph(), "Box": BoxGlyph()},
            ),
        )
        self.add(
            "emitter_radius",
            NumberField(
                "Width",
                0.05,
                20.0,
                2,
                "Half the width of the fluid.",
                ends=("Narrow", "Wide"),
                power=2,
            ),
        )
        self.add(
            "emitter_height",
            NumberField(
                "Height",
                0.05,
                40.0,
                2,
                "Taller means more fluid.",
                ends=("Short", "Tall"),
                power=2,
            ),
        )
        self.add_button(
            "Centre over container",
            "Place it above the middle of the container, and make it\n"
            "narrower if it is too wide to fall in.",
            self._centre,
        )
        self.models = [
            self.add_button(
                "Add portafilter and jug",
                "Add models of what the drink is poured from. They fit the spouts\n"
                "and the cup, take turns as it is poured, and follow any changes\n"
                "to the settings.",
                self._create_models,
            ),
            self.add_button("Remove models", "Remove only these.", self._remove_models),
        ]
        self.add(
            "distribution",
            ChoiceField(
                "Spread",
                DISTRIBUTIONS,
                "Neat rows, or a natural looking scatter.",
                {"Uniform": DotsGlyph(False), "Random": DotsGlyph(True)},
            ),
            advanced=True,
        )
        self.add(
            "emitter_center",
            VectorField("Centre", "Middle of the block of fluid, or of the spouts."),
            advanced=True,
        )
        self.add(
            "initial_velocity",
            VectorField("Velocity", "Speed and direction at the first frame."),
            advanced=True,
        )

    def adapt(self, settings):
        self._poured = is_drink(settings.recipe)
        self.header.setText("Spouts" if self._poured else self.title)
        for name, field in self.fields.items():
            if name != "emitter_center":
                self.set_relevant(field, not self._poured)
        for button in self.models:
            self.set_relevant(button, self._poured)
        names = [use.tool.split()[-1].lower() for use in make_recipe(settings).tools()]
        self.models[0].widget.setText("Add " + " and ".join(names))
        # It is all there is to set for spouts, so it should not be tucked away.
        centre = self.fields["emitter_center"].widget
        self._advanced = [widget for widget in self._advanced if widget is not centre]
        if not self._poured:
            self._advanced.append(centre)
        self._refresh()

    def describe(self):
        if self._poured:
            return "{:g} high".format(self.fields["emitter_center"].get()[1])
        return "{}, {:g} high".format(
            self.fields["emitter_shape"].get(), self.fields["emitter_height"].get()
        )


class ParticleSection(Section):
    """How many particles there are."""

    title = "Detail"

    def __init__(self, number: int, limit_drawing: Callable[[int], None]):
        self._limit_drawing = limit_drawing
        super().__init__(number)

    def _build(self):
        captions = {
            name: "{:g}k".format(count / 1000.0)
            for name, count in QUALITY_LEVELS.items()
        }
        self.quality = self.add_extra(
            ChoiceField(
                "Quality",
                QUALITY_LEVELS,
                "Start with a draft, then raise the quality for the final result.",
                captions=captions,
            ),
            self._quality_chosen,
        )
        self.add(
            "particle_count",
            NumberField(
                "Particles",
                MIN_PARTICLES,
                MAX_PARTICLES,
                0,
                "More particles add detail to the same amount of fluid.\n"
                "Their size and mass adjust by themselves.",
                ends=("Quick", "Detailed"),
                power=4,
            ),
        )
        self.add(
            "neighbour_range",
            NumberField(
                "Cluster radius",
                1.5,
                3.0,
                2,
                "How far particles affect each other, in particle spacings.",
                ends=("Quick", "Smooth"),
            ),
            advanced=True,
        )

    def _quality_chosen(self):
        count = QUALITY_LEVELS[self.quality.get()]
        percent = min(100, 100 * COMFORTABLE_VIEWPORT_PARTICLES // count)
        self.set_values({"particle_count": count})
        self._limit_drawing(percent)

    def refresh(self):
        count = self.fields["particle_count"].get()
        names = [name for name, value in QUALITY_LEVELS.items() if value == count]
        self.quality.set(names[0] if names else None)

    def describe(self):
        return "{:,} particles".format(self.fields["particle_count"].get())


class SimulationSection(Section):
    """Timing and world settings."""

    title = "Timing"
    expanded = False

    def _build(self):
        self.add("frame_count", FrameField("Frames", 2, 2000, "Length of the result."))
        self.add(
            "time_step",
            NumberField(
                "Speed",
                0.001,
                0.05,
                3,
                "Simulated seconds per frame. Faster takes longer to simulate.",
                ends=("Slow motion", "Fast"),
            ),
        )
        self.add(
            "start_frame", FrameField("Start frame", -100000, 100000), advanced=True
        )
        self.add(
            "gravity", VectorField("Gravity", "Normally 0, -9.8, 0."), advanced=True
        )

    def describe(self):
        return "{} frames".format(self.fields["frame_count"].get())


class LookSection(Section):
    """How the result is drawn. Everything here works without simulating again."""

    title = "Look"

    def __init__(self, number: int, copy_mesh: Callable[[], None]):
        self._copy_mesh = copy_mesh
        self._drink = False
        super().__init__(number)

    def _build(self):
        self.kind = self.add(
            "display_as",
            ChoiceField(
                "Show as",
                SKINS,
                "Separate particles, or one continuous liquid mesh.\n"
                "You can switch at any time without simulating again.",
                {"Particles": DotsGlyph(True), "Surface": WaveGlyph()},
            ),
        )
        self.materials = self.add(
            "materials",
            ChoiceField(
                "Materials",
                MATERIAL_STYLES,
                "Blended: one mesh, with a colour that follows the mix of liquids.\n"
                "Separate: a mesh and a material for each liquid, to style by hand.",
                {"Blended": StirredGlyph(), "Separate": LayersGlyph()},
            ),
        )
        self.particle_fields = [
            self.add(
                "particle_size",
                NumberField(
                    "Size",
                    0.1,
                    3.0,
                    2,
                    "At 1 neighbouring particles just touch.",
                    ends=("Fine", "Chunky"),
                ),
            ),
            self.add(
                "viewport_percent",
                NumberField(
                    "Shown",
                    1,
                    100,
                    0,
                    "Percentage of the particles to draw. Lower it for smooth\n"
                    "playback and set it back to 100 before rendering.",
                    ends=("Fast playback", "All"),
                ),
            ),
            self.add(
                "particle_shape",
                ChoiceField(
                    "Shape",
                    PARTICLE_SHAPES,
                    "How round each particle is.",
                    captions={
                        name: "{} faces".format(len(shape.faces))
                        for name, shape in PARTICLE_SHAPES.items()
                    },
                ),
                advanced=True,
            ),
        ]
        self.surface_fields = [
            self.add(
                "surface_detail",
                NumberField(
                    "Mesh detail",
                    0.5,
                    4.0,
                    2,
                    "Polygons per particle. Higher plays back more slowly.",
                    ends=("Coarse", "Fine"),
                ),
            ),
            self.add(
                "surface_smoothing",
                NumberField(
                    "Smoothing",
                    0,
                    20,
                    0,
                    "Evens out bumps. A lot of it also shrinks small droplets.",
                    ends=("Bumpy", "Glassy"),
                ),
            ),
        ]
        self.bubble_fields = [
            self.add(
                "bubbles",
                NumberField(
                    "Bubbles",
                    0.0,
                    1.0,
                    2,
                    "How many of the bubbles to show. They form where a stream\n"
                    "hits the drink, float together as froth and pop.",
                    ends=("None", "Frothy"),
                ),
            ),
            self.add(
                "bubble_size",
                NumberField(
                    "Bubble size",
                    0.3,
                    3.0,
                    2,
                    "At 1 most are as fine as those of a fresh coffee.",
                    ends=("Fine", "Large"),
                ),
                advanced=True,
            ),
        ]
        self.add_button(
            "Copy this frame to a mesh",
            "Make an ordinary mesh of the fluid as it is now,\n"
            "which you can model, sculpt or export.",
            self._copy_mesh,
        )

    def refresh(self):
        surface = self.kind.get() == "Surface"
        for field in self.particle_fields:
            self.set_relevant(field, not surface)
        for field in self.surface_fields:
            self.set_relevant(field, surface)
        for field in self.bubble_fields:
            self.set_relevant(field, surface and self._drink)

    def adapt(self, settings):
        self._drink = is_drink(settings.recipe)
        self.set_relevant(self.materials, is_drink(settings.recipe))
        self._refresh()

    def describe(self):
        return self.kind.get()


class LightSection(Section):
    """Ready-made lighting for the setup."""

    title = "Lights"

    def __init__(
        self, number: int, create: Callable[[], None], remove: Callable[[], None]
    ):
        self._create, self._remove = create, remove
        super().__init__(number)

    def _build(self):
        self.add(
            "light_rig",
            ChoiceField(
                "Setup",
                LIGHT_RIGS,
                "Studio: key, fill and rim light.\n"
                "Sunlight: hard, with a little blue sky.\n"
                "Spotlight: a single light from above.",
                {
                    "Studio": StudioGlyph(),
                    "Sunlight": SunGlyph(),
                    "Spotlight": SpotGlyph(),
                },
            ),
        )
        self.add(
            "light_brightness",
            NumberField("Brightness", 0.0, 5.0, 2, ends=("Dim", "Bright"), power=2),
        )
        self.add(
            "light_warmth",
            NumberField("Colour", -1.0, 1.0, 2, ends=("Cool", "Warm")),
        )
        self.add(
            "light_angle",
            NumberField(
                "Direction",
                -180.0,
                180.0,
                0,
                "Turns all of the lights around the setup.",
                ends=("Left", "Right"),
            ),
        )
        self.add_button(
            "Create lights",
            "Add these lights to the scene and use them in the viewport.\n"
            "Changing a value above then replaces them, including any changes\n"
            "you made to them by hand.",
            self._create,
        )
        self.add_button("Remove lights", "Remove only these lights.", self._remove)

    def describe(self):
        return self.fields["light_rig"].get()
