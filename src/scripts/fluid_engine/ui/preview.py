"""A live side view of the setup: where the fluid starts and where it lands."""
from __future__ import annotations

from ..core.geometry import silhouette
from ..settings import SimulationSettings
from ..simulation import Summary, make_collider, make_emitter
from .qt import QtCore, QtGui, QtWidgets, Signal, mouse_position
from .widgets import WARNING, faded, start_painting

Point = QtCore.QPointF


class SetupPreview(QtWidgets.QWidget):
    """Shows the emitter above the container. Drag the fluid to move it."""

    # New X and Y of the emitter's centre.
    emitter_moved = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(190)
        self.setMinimumWidth(200)
        self.setAccessibleName("Side view of the setup")
        self.setToolTip(
            "Side view of the setup. Drag the fluid to move where it starts."
        )
        self._settings = None
        self._summary = None
        self._view = None  # Scene x and y of the middle, and pixels per unit.
        self._grabbed = None

    def show_setup(self, settings: SimulationSettings, summary: Summary) -> None:
        self._settings, self._summary = settings.copy(), summary
        self._emitter = silhouette(make_emitter(settings).outline())
        self._container = silhouette(make_collider(settings).outline())
        # Zooming while dragging would make the fluid run away from the mouse.
        if self._grabbed is None:
            self._view = None
        self.update()

    def resizeEvent(self, event):
        self._view = None

    def to_pixels(self, x: float, y: float):
        middle_x, middle_y, scale = self._fitted_view()
        return Point(
            0.5 * self.width() + (x - middle_x) * scale,
            0.5 * self.height() - (y - middle_y) * scale,
        )

    def to_scene(self, point):
        middle_x, middle_y, scale = self._fitted_view()
        return (
            middle_x + (point.x() - 0.5 * self.width()) / scale,
            middle_y - (point.y() - 0.5 * self.height()) / scale,
        )

    def _fitted_view(self):
        if self._view is None:
            levels = self._emitter + self._container
            left, right = min(s[0] for s in levels), max(s[1] for s in levels)
            low, high = min(s[2] for s in levels), max(s[2] for s in levels)
            scale = min(
                (self.width() - 40) / max(right - left, 1e-3),
                (self.height() - 36) / max(high - low, 1e-3),
            )
            self._view = (0.5 * (left + right), 0.5 * (low + high), max(scale, 1e-3))
        return self._view

    def _polygon(self, levels):
        left = [self.to_pixels(level[0], level[2]) for level in levels]
        right = [self.to_pixels(level[1], level[2]) for level in reversed(levels)]
        return QtGui.QPolygonF(left + right)

    # Dragging

    def _over_emitter(self, point) -> bool:
        return self._polygon(self._emitter).boundingRect().contains(point)

    def mousePressEvent(self, event):
        if (
            self._settings
            and event.button() == QtCore.Qt.LeftButton
            and self._over_emitter(mouse_position(event))
        ):
            x, y = self.to_scene(mouse_position(event))
            centre = self._settings.emitter_center
            self._grabbed = (centre[0] - x, centre[1] - y)

    def mouseMoveEvent(self, event):
        if self._grabbed:
            x, y = self.to_scene(mouse_position(event))
            self.emitter_moved.emit(x + self._grabbed[0], y + self._grabbed[1])

    def mouseReleaseEvent(self, event):
        self._grabbed = None
        self._view = None
        self.update()

    # Drawing

    def paintEvent(self, event):
        painter = start_painting(self)
        text = self.palette().color(QtGui.QPalette.WindowText)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(self.palette().color(QtGui.QPalette.Base))
        painter.drawRoundedRect(self.rect(), 4, 4)
        if self._settings is None:
            return
        painter.setClipRect(self.rect())
        liquid = QtGui.QColor.fromRgbF(*self._settings.colour)
        self._draw_settled_fluid(painter, liquid, text)
        self._draw_container(painter, text)
        self._draw_emitter(painter, liquid, text)

    def _draw_settled_fluid(self, painter, liquid, text):
        if not self._summary.fill:
            return
        (left, right, floor), (rim_left, rim_right, rim) = self._container
        level = floor + self._summary.level
        blend = self._summary.level / (rim - floor)
        surface = (
            left + (rim_left - left) * blend,
            right + (rim_right - right) * blend,
            level,
        )
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(faded(liquid, 90))
        painter.drawPolygon(self._polygon([self._container[0], surface]))
        edge = self.to_pixels(surface[1], level)
        self._label(painter, edge, "settles here", text)

    def _draw_container(self, painter, text):
        painter.setPen(QtGui.QPen(text, 2))
        painter.setBrush(QtCore.Qt.NoBrush)
        left, right, floor = self._container[0]
        points = [self.to_pixels(left, floor), self.to_pixels(right, floor)]
        if len(self._container) > 1:
            rim_left, rim_right, rim = self._container[1]
            points.insert(0, self.to_pixels(rim_left, rim))
            points.append(self.to_pixels(rim_right, rim))
        painter.drawPolyline(QtGui.QPolygonF(points))

    def _draw_emitter(self, painter, liquid, text):
        shape = self._polygon(self._emitter)
        trouble = bool(self._summary.problems)
        painter.setPen(QtGui.QPen(WARNING if trouble else text, 2 if trouble else 1))
        painter.setBrush(liquid)
        painter.drawPolygon(shape)
        box = shape.boundingRect()
        self._label(painter, Point(box.right(), box.center().y()), "starts here", text)

    def _label(self, painter, point, words, text):
        """Words to the right of a point, if they fit inside the widget."""
        width = self.fontMetrics().boundingRect(words).width()
        if point.x() + width + 28 > self.width():
            return
        painter.setPen(faded(text, 120))
        painter.drawLine(point + Point(4, 0), point + Point(18, 0))
        painter.setPen(faded(text, 200))
        painter.drawText(point + Point(22, 4), words)
