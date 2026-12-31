"""Fields: one editable value each, with a common interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Iterable

from .qt import QtCore, QtGui, QtWidgets


class _WheelGuard(QtCore.QObject):
    """Lets the panel scroll when the mouse passes over an unfocused field,
    instead of silently changing the field's value."""

    def eventFilter(self, widget, event):
        if event.type() == QtCore.QEvent.Wheel and not widget.hasFocus():
            event.ignore()
            return True
        return False


def ignore_stray_wheel(widget) -> None:
    widget.setFocusPolicy(QtCore.Qt.StrongFocus)
    widget.installEventFilter(_WheelGuard(widget))


class Field(ABC):
    """A labelled value in the panel.

    ``on_change`` is called when the user edits the value, but not when the
    program sets it.
    """

    def __init__(self, label: str, tip: str = ""):
        self.label = label
        self.on_change: Callable[[], None] = lambda: None
        self.widget = self._build()
        self.widget.setToolTip(tip)

    @abstractmethod
    def _build(self) -> QtWidgets.QWidget:
        """Create the widget that edits the value."""

    @abstractmethod
    def get(self):
        """The current value."""

    @abstractmethod
    def _apply(self, value) -> None:
        """Show ``value`` in the widget."""

    def set(self, value) -> None:
        callback, self.on_change = self.on_change, lambda: None
        try:
            self._apply(value)
        finally:
            self.on_change = callback

    def _changed(self, *_):
        self.on_change()


def _row(*widgets) -> QtWidgets.QWidget:
    holder = QtWidgets.QWidget()
    layout = QtWidgets.QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    for widget in widgets:
        layout.addWidget(widget)
    return holder


class NumberField(Field):
    """A number box with a slider for quick changes."""

    STEPS = 1000

    def __init__(self, label, low, high, decimals=2, tip=""):
        self.low, self.high, self.decimals = low, high, decimals
        super().__init__(label, tip)

    def _build(self):
        if self.decimals:
            self.box = QtWidgets.QDoubleSpinBox()
            self.box.setDecimals(self.decimals)
            self.box.setSingleStep((self.high - self.low) / 100.0)
        else:
            self.box = QtWidgets.QSpinBox()
        self.box.setRange(self.low, self.high)
        self.box.setKeyboardTracking(False)
        self.box.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.box.setFixedWidth(68)
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(0, self.STEPS)
        self.slider.setMinimumWidth(60)
        ignore_stray_wheel(self.box)
        ignore_stray_wheel(self.slider)
        self.slider.valueChanged.connect(self._slider_moved)
        self.box.valueChanged.connect(self._box_edited)
        return _row(self.box, self.slider)

    def get(self):
        return self.box.value()

    def _apply(self, value):
        self.box.setValue(value)

    # Slider positions are squared for counts, giving finer control at the
    # low end of a very wide range.
    @property
    def _power(self):
        return 1 if self.decimals else 2

    def _slider_moved(self, position):
        share = (position / float(self.STEPS)) ** self._power
        value = self.low + share * (self.high - self.low)
        self.box.setValue(value if self.decimals else int(round(value)))

    def _box_edited(self, value):
        share = (value - self.low) / float(self.high - self.low)
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(share ** (1.0 / self._power) * self.STEPS)))
        self.slider.blockSignals(False)
        self._changed()


class FrameField(Field):
    """A whole number without a slider."""

    def __init__(self, label, low, high, tip=""):
        self.low, self.high = low, high
        super().__init__(label, tip)

    def _build(self):
        self.box = QtWidgets.QSpinBox()
        self.box.setRange(self.low, self.high)
        self.box.setKeyboardTracking(False)
        self.box.setMaximumWidth(90)
        ignore_stray_wheel(self.box)
        self.box.valueChanged.connect(self._changed)
        return self.box

    def get(self):
        return self.box.value()

    def _apply(self, value):
        self.box.setValue(value)


class VectorField(Field):
    """Three numbers: X, Y and Z."""

    def _build(self):
        self.boxes = []
        for axis in "XYZ":
            box = QtWidgets.QDoubleSpinBox()
            box.setRange(-10000.0, 10000.0)
            box.setDecimals(3)
            box.setSingleStep(0.1)
            box.setKeyboardTracking(False)
            box.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            box.setMinimumWidth(50)
            box.setAccessibleName("{} {}".format(self.label, axis))
            ignore_stray_wheel(box)
            box.valueChanged.connect(self._changed)
            self.boxes.append(box)
        return _row(*self.boxes)

    def get(self):
        return tuple(box.value() for box in self.boxes)

    def _apply(self, value):
        for box, number in zip(self.boxes, value):
            box.setValue(number)


class ChoiceField(Field):
    """A row of buttons of which one is pressed."""

    def __init__(self, label, choices: Iterable[str], tip=""):
        self.choices = list(choices)
        super().__init__(label, tip)

    def _build(self):
        self.group = QtWidgets.QButtonGroup()
        self.buttons = {}
        for choice in self.choices:
            button = QtWidgets.QPushButton(choice)
            button.setCheckable(True)
            button.setObjectName("choice")
            self.group.addButton(button)
            button.clicked.connect(self._changed)
            self.buttons[choice] = button
        return _row(*self.buttons.values())

    def get(self):
        """The pressed choice, or None if there is none."""
        button = self.group.checkedButton()
        return button.text() if button else None

    def _apply(self, value):
        # An exclusive group refuses to release its last pressed button.
        self.group.setExclusive(False)
        for choice, button in self.buttons.items():
            button.setChecked(choice == value)
        self.group.setExclusive(True)


class ColourField(Field):
    """A swatch that opens a colour picker."""

    def _build(self):
        self._value = (0.0, 0.0, 0.0)
        self.button = QtWidgets.QPushButton()
        self.button.setFixedHeight(22)
        self.button.setAccessibleName(self.label)
        self.button.clicked.connect(self._pick)
        return self.button

    def get(self):
        return self._value

    def _apply(self, value):
        self._value = tuple(value)
        self.button.setStyleSheet(
            "background-color: {}; border: 1px solid #222; border-radius: 3px;".format(
                QtGui.QColor.fromRgbF(*self._value).name()
            )
        )

    def _pick(self):
        colour = QtWidgets.QColorDialog.getColor(
            QtGui.QColor.fromRgbF(*self._value), self.button, self.label
        )
        if colour.isValid():
            self._apply((colour.redF(), colour.greenF(), colour.blueF()))
            self._changed()
