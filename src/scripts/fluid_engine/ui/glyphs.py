"""Small vector drawings that show what a choice means."""
from __future__ import annotations

from abc import ABC, abstractmethod

from .qt import QtCore, QtGui

Point = QtCore.QPointF


class Glyph(ABC):
    """A drawing inside a unit square, with y pointing down."""

    def __init__(self, colour=None):
        self.colour = QtGui.QColor.fromRgbF(*colour) if colour else None

    def paint(self, painter, rect, text_colour) -> None:
        """Draw into ``rect``. Glyphs without a colour use that of the text."""
        painter.save()
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width(), rect.height())
        painter.setPen(QtGui.QPen(text_colour, 0.05))
        painter.setBrush(self.colour or QtCore.Qt.NoBrush)
        self._draw(painter)
        painter.restore()

    @abstractmethod
    def _draw(self, painter) -> None:
        """Draw within (0, 0) to (1, 1)."""


class DropGlyph(Glyph):
    def _draw(self, painter):
        path = QtGui.QPainterPath(Point(0.5, 0.05))
        path.cubicTo(0.55, 0.3, 0.85, 0.45, 0.85, 0.65)
        path.cubicTo(0.85, 0.85, 0.68, 0.96, 0.5, 0.96)
        path.cubicTo(0.32, 0.96, 0.15, 0.85, 0.15, 0.65)
        path.cubicTo(0.15, 0.45, 0.45, 0.3, 0.5, 0.05)
        painter.drawPath(path)


class CupGlyph(Glyph):
    def _draw(self, painter):
        points = [(0.1, 0.15), (0.25, 0.9), (0.75, 0.9), (0.9, 0.15)]
        painter.drawPolyline(QtGui.QPolygonF([Point(*p) for p in points]))


class TankGlyph(Glyph):
    def _draw(self, painter):
        points = [(0.1, 0.2), (0.1, 0.9), (0.9, 0.9), (0.9, 0.2)]
        painter.drawPolyline(QtGui.QPolygonF([Point(*p) for p in points]))


class FloorGlyph(Glyph):
    def _draw(self, painter):
        painter.drawLine(Point(0.0, 0.8), Point(1.0, 0.8))


class CylinderGlyph(Glyph):
    def _draw(self, painter):
        painter.drawEllipse(QtCore.QRectF(0.2, 0.08, 0.6, 0.22))
        painter.drawLine(Point(0.2, 0.19), Point(0.2, 0.81))
        painter.drawLine(Point(0.8, 0.19), Point(0.8, 0.81))
        painter.drawArc(QtCore.QRectF(0.2, 0.7, 0.6, 0.22), 180 * 16, 180 * 16)


class BoxGlyph(Glyph):
    def _draw(self, painter):
        painter.drawRect(QtCore.QRectF(0.1, 0.32, 0.58, 0.58))
        points = [(0.1, 0.32), (0.32, 0.1), (0.9, 0.1), (0.9, 0.68), (0.68, 0.9)]
        painter.drawPolyline(QtGui.QPolygonF([Point(*p) for p in points]))
        painter.drawLine(Point(0.68, 0.32), Point(0.9, 0.1))


class DotsGlyph(Glyph):
    """Nine dots, optionally nudged out of line."""

    NUDGES = [
        (4, -6), (-7, 3), (6, 6), (-5, -4), (7, 5), (2, -8), (5, 4), (-8, 6), (3, -3),
    ]  # fmt: skip

    def __init__(self, scattered: bool):
        super().__init__()
        self.scattered = scattered

    def _draw(self, painter):
        painter.setBrush(painter.pen().color())
        for index, (dx, dy) in enumerate(self.NUDGES):
            amount = 0.014 if self.scattered else 0.0
            x = 0.2 + 0.3 * (index % 3) + amount * dx
            y = 0.2 + 0.3 * (index // 3) + amount * dy
            painter.drawEllipse(Point(x, y), 0.05, 0.05)


class WaveGlyph(Glyph):
    """A smooth, continuous surface."""

    def _draw(self, painter):
        path = QtGui.QPainterPath(Point(0.05, 0.45))
        path.cubicTo(0.25, 0.1, 0.35, 0.1, 0.5, 0.45)
        path.cubicTo(0.65, 0.8, 0.75, 0.8, 0.95, 0.45)
        path.lineTo(0.95, 0.9)
        path.lineTo(0.05, 0.9)
        path.closeSubpath()
        painter.drawPath(path)


class StudioGlyph(Glyph):
    """Three lights around a subject."""

    def _draw(self, painter):
        painter.drawEllipse(Point(0.5, 0.55), 0.14, 0.14)
        painter.setBrush(painter.pen().color())
        for x, y in ((0.12, 0.85), (0.88, 0.85), (0.5, 0.1)):
            painter.drawEllipse(Point(x, y), 0.07, 0.07)


class SunGlyph(Glyph):
    def _draw(self, painter):
        painter.drawEllipse(Point(0.5, 0.5), 0.2, 0.2)
        for _ in range(8):
            painter.translate(0.5, 0.5)
            painter.rotate(45)
            painter.translate(-0.5, -0.5)
            painter.drawLine(Point(0.5, 0.05), Point(0.5, 0.18))


class SpotGlyph(Glyph):
    """A cone of light from above."""

    def _draw(self, painter):
        points = [(0.4, 0.1), (0.6, 0.1), (0.85, 0.85), (0.15, 0.85)]
        painter.drawPolygon(QtGui.QPolygonF([Point(*p) for p in points]))


class EspressoGlyph(Glyph):
    """Two streams that run into a small cup."""

    def _draw(self, painter):
        for x in (0.4, 0.6):
            painter.drawLine(Point(x, 0.0), Point(x, 0.6))
        draw_filled_cup(painter, 0.68, (0.5, 0.3, 0.1))


class FlatWhiteGlyph(Glyph):
    """A fuller cup of milky coffee with foam on top."""

    def _draw(self, painter):
        draw_filled_cup(painter, 0.45, (0.79, 0.6, 0.4))
        painter.setBrush(QtGui.QColor("white"))
        painter.drawEllipse(Point(0.5, 0.42), 0.2, 0.07)


class MacchiatoGlyph(Glyph):
    """Coffee that runs into milk and leaves a dark layer in it."""

    def _draw(self, painter):
        draw_filled_cup(painter, 0.45, (0.97, 0.93, 0.87))
        painter.save()
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor.fromRgbF(0.5, 0.3, 0.1))
        band = [(0.18, 0.55), (0.82, 0.55), (0.78, 0.7), (0.22, 0.7)]
        painter.drawPolygon(QtGui.QPolygonF([Point(*p) for p in band]))
        painter.restore()
        for x in (0.4, 0.6):
            painter.drawLine(Point(x, 0.0), Point(x, 0.45))


def draw_filled_cup(painter, level: float, colour) -> None:
    """A cup that is filled up to ``level``, where 0.9 is its floor."""
    lean = 0.17 * (0.9 - level) / 0.6
    liquid = [(0.28 - lean, level), (0.72 + lean, level), (0.72, 0.9), (0.28, 0.9)]
    painter.save()
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor.fromRgbF(*colour))
    painter.drawPolygon(QtGui.QPolygonF([Point(*p) for p in liquid]))
    painter.restore()
    cup = [(0.11, 0.3), (0.28, 0.9), (0.72, 0.9), (0.89, 0.3)]
    painter.drawPolyline(QtGui.QPolygonF([Point(*p) for p in cup]))


class StirredGlyph(Glyph):
    """Two colours that fade into each other."""

    def _draw(self, painter):
        shades = QtGui.QLinearGradient(Point(0.0, 0.1), Point(0.0, 0.9))
        shades.setColorAt(0.0, QtGui.QColor("white"))
        shades.setColorAt(1.0, QtGui.QColor.fromRgbF(0.5, 0.3, 0.1))
        painter.setBrush(shades)
        painter.drawRect(QtCore.QRectF(0.15, 0.1, 0.7, 0.8))


class LayersGlyph(Glyph):
    """Two colours with a sharp edge between them."""

    def _draw(self, painter):
        painter.setBrush(QtGui.QColor("white"))
        painter.drawRect(QtCore.QRectF(0.15, 0.1, 0.7, 0.35))
        painter.setBrush(QtGui.QColor.fromRgbF(0.5, 0.3, 0.1))
        painter.drawRect(QtCore.QRectF(0.15, 0.45, 0.7, 0.45))
