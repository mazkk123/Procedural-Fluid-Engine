"""A live side view of the setup: where the fluid starts and where it lands."""
from __future__ import annotations

from ..core.geometry import silhouette
from ..settings import SimulationSettings
from ..recipes import blended_colour, make_collider, make_recipe
from ..simulation import Summary
from .qt import QtCore, QtGui, QtWidgets, Signal, mouse_position
from .widgets import WARNING, faded, start_painting

Point = QtCore.QPointF


class SetupPreview(QtWidgets.QWidget):
    """Shows where the fluid comes from, above the container. Drag it to move it."""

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
        recipe, collider = make_recipe(settings), make_collider(settings)
        self._ingredients = recipe.ingredients()
        # Every block or spout is a pair of levels: its lower and upper end.
        self._shapes = []
        for source in recipe.sources():
            levels = silhouette(source.outline)
            for start in range(0, len(levels), 2):
                self._shapes.append((source, levels[start : start + 2]))
        self._emitter = [level for _, levels in self._shapes for level in levels]
        self._container = silhouette(collider.outline())
        froth = [item.share for item in self._ingredients if item.mobility < 1.0]
        self._froth_level = collider.level(recipe.volume() * (1.0 - sum(froth)))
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
        box = QtCore.QRectF()
        for _, levels in self._shapes:
            box = box.united(self._polygon(levels).boundingRect())
        # Spouts are too thin to hit without a little help.
        return box.adjusted(-6, -6, 6, 6).contains(point)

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
        self._draw_settled_fluid(painter, text)
        self._draw_container(painter, text)
        self._draw_sources(painter, text)

    def _mixed_colour(self):
        """Colour of everything that blends, once it has."""
        items = [item for item in self._ingredients if item.mobility == 1.0]
        tint = sum(item.tint * item.share for item in items)
        return blended_colour(
            self._ingredients[0].preset.colour,
            self._ingredients[-1].preset.colour,
            tint / sum(item.share for item in items),
        )

    def _draw_settled_fluid(self, painter, text):
        if not self._summary.fill:
            return
        surface = self._inside(self._summary.level)
        painter.setPen(QtCore.Qt.NoPen)
        several = len(self._ingredients) > 1
        colours = [self._mixed_colour(), self._ingredients[-1].preset.colour]
        levels = [self._container[0], surface]
        if several:
            levels.insert(1, self._inside(self._froth_level))
        for lower, upper, colour in zip(levels, levels[1:], colours):
            liquid = QtGui.QColor.fromRgbF(*colour)
            painter.setBrush(faded(liquid, 220 if several else 90))
            painter.drawPolygon(self._polygon([lower, upper]))
        edge = self.to_pixels(surface[1], surface[2])
        self._label(painter, edge, "settles here", text)

    def _inside(self, height):
        """Left, right and y of the container at a height above its floor."""
        (left, right, floor), (rim_left, rim_right, rim) = self._container
        blend = height / (rim - floor)
        return (
            left + (rim_left - left) * blend,
            right + (rim_right - right) * blend,
            floor + height,
        )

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

    def _draw_sources(self, painter, text):
        trouble = bool(self._summary.problems)
        # Later streams are further back, so they do not hide the first ones.
        for source, levels in reversed(self._shapes):
            colour = self._ingredients[source.ingredient].preset.colour
            liquid = QtGui.QColor.fromRgbF(*colour)
            if source.pours:
                left, right, _ = levels[0]
                floor = self._container[0][2] + self._summary.level
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(faded(liquid, 110))
                painter.drawPolygon(self._polygon([(left, right, floor), levels[0]]))
            painter.setPen(
                QtGui.QPen(WARNING if trouble else text, 2 if trouble else 1)
            )
            painter.setBrush(liquid)
            painter.drawPolygon(self._polygon(levels))
        source, levels = self._shapes[0]
        right = max(level[1] for level in self._emitter)
        middle = 0.5 * (levels[0][2] + levels[-1][2])
        words = "pours from here" if source.pours else "starts here"
        self._label(painter, self.to_pixels(right, middle), words, text)

    def _label(self, painter, point, words, text):
        """Words to the right of a point, if they fit inside the widget."""
        width = self.fontMetrics().boundingRect(words).width()
        if point.x() + width + 28 > self.width():
            return
        painter.setPen(faded(text, 120))
        painter.drawLine(point + Point(4, 0), point + Point(18, 0))
        painter.setPen(faded(text, 200))
        painter.drawText(point + Point(22, 4), words)
