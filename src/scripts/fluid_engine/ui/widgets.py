"""Custom painted widgets. They know nothing about fluids or settings."""
from __future__ import annotations

from .qt import QtCore, QtGui, QtWidgets, Signal, mouse_position

ACCENT = QtGui.QColor("#4a7fa8")
WARNING = QtGui.QColor("#f0a050")


def faded(colour, alpha: int):
    """A copy of ``colour`` that is partly see-through."""
    result = QtGui.QColor(colour)
    result.setAlpha(alpha)
    return result


def start_painting(widget):
    painter = QtGui.QPainter(widget)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    if not widget.isEnabled():
        painter.setOpacity(0.45)
    return painter


def draw_box(widget, painter, fill, highlighted=False) -> None:
    """A rounded background, outlined when the widget has keyboard focus."""
    rect = QtCore.QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    outlined = highlighted or widget.hasFocus()
    painter.setPen(QtGui.QPen(ACCENT.lighter(150)) if outlined else QtCore.Qt.NoPen)
    painter.setBrush(fill)
    painter.drawRoundedRect(rect, 3, 3)


class _NumberEditor(QtWidgets.QLineEdit):
    """Keeps Enter and Escape from also reaching the slider underneath."""

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
        event.accept()


class ValueSlider(QtWidgets.QWidget):
    """A number shown inside its own slider.

    Drag to change it, double-click to type, or use the arrow keys. Words at
    either end say what low and high mean.
    """

    edited = Signal()

    def __init__(self, low, high, decimals=2, low_text="", high_text="", power=1):
        super().__init__()
        self.low, self.high, self.decimals = low, high, decimals
        self.low_text, self.high_text = low_text, high_text
        # A power above 1 gives finer control at the low end of a wide range.
        self.power = power
        self._value = low
        self.setMinimumSize(110, 24)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setCursor(QtCore.Qt.SizeHorCursor)
        self.editor = _NumberEditor(self)
        self.editor.setAlignment(QtCore.Qt.AlignCenter)
        self.editor.hide()
        self.editor.editingFinished.connect(self._finish_typing)

    def sizeHint(self):
        return QtCore.QSize(200, 24)

    def value(self):
        return self._value

    def set_value(self, value, by_user=False) -> None:
        value = min(max(value, self.low), self.high)
        value = round(value, self.decimals) if self.decimals else int(round(value))
        if value == self._value:
            return
        self._value = value
        self.update()
        if by_user:
            self.edited.emit()

    def text(self) -> str:
        return "{:,.{}f}".format(self._value, self.decimals)

    def share(self) -> float:
        """Position of the value along the slider, from 0 to 1."""
        linear = (self._value - self.low) / float(self.high - self.low)
        return linear ** (1.0 / self.power)

    def set_share(self, share: float) -> None:
        share = min(max(share, 0.0), 1.0) ** self.power
        self.set_value(self.low + share * (self.high - self.low), by_user=True)

    def start_typing(self) -> None:
        self.editor.setGeometry(self.rect())
        self.editor.setText(self.text().replace(",", ""))
        self.editor.selectAll()
        self.editor.show()
        self.editor.setFocus()

    def _finish_typing(self):
        # Hiding takes the focus away, which would finish the edit again.
        if self.editor.isHidden():
            return
        self.editor.hide()
        self.setFocus()
        try:
            value = float(self.editor.text().replace(",", ""))
        except ValueError:
            return
        if value == value:  # Not "nan".
            self.set_value(value, by_user=True)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self._drag_to(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.LeftButton:
            self._drag_to(event)

    def mouseDoubleClickEvent(self, event):
        self.start_typing()

    def _drag_to(self, event):
        self.set_share(mouse_position(event).x() / float(max(self.width() - 1, 1)))

    def wheelEvent(self, event):
        # Otherwise scrolling the panel would change whatever it passes over.
        if not self.hasFocus():
            event.ignore()
            return
        self.set_share(self.share() + (0.01 if event.angleDelta().y() > 0 else -0.01))

    def keyPressEvent(self, event):
        steps = {
            QtCore.Qt.Key_Left: -0.01,
            QtCore.Qt.Key_Down: -0.01,
            QtCore.Qt.Key_Right: 0.01,
            QtCore.Qt.Key_Up: 0.01,
        }
        if event.key() in steps:
            self.set_share(self.share() + steps[event.key()])
        elif event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            self.start_typing()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = start_painting(self)
        palette = self.palette()
        draw_box(self, painter, palette.color(QtGui.QPalette.Base))
        filled = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        filled.setWidth(filled.width() * self.share())
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(faded(ACCENT, 170))
        painter.drawRoundedRect(filled, 2, 2)

        text = palette.color(QtGui.QPalette.Text)
        inner = self.rect().adjusted(8, 0, -8, 0)
        painter.setPen(text)
        painter.drawText(inner, QtCore.Qt.AlignCenter, self.text())
        # The words are dropped when there is no room for them.
        metrics = self.fontMetrics()
        words = (self.low_text, self.high_text)
        widest = max(metrics.boundingRect(word).width() for word in words)
        number = metrics.boundingRect(self.text()).width()
        if 2 * widest + number + 24 <= inner.width():
            painter.setPen(faded(text, 150))
            middle = QtCore.Qt.AlignVCenter
            painter.drawText(inner, QtCore.Qt.AlignLeft | middle, self.low_text)
            painter.drawText(inner, QtCore.Qt.AlignRight | middle, self.high_text)


class CardButton(QtWidgets.QAbstractButton):
    """A choice with an optional drawing above and small print below its name."""

    def __init__(self, text, glyph=None, caption=""):
        super().__init__()
        self.setText(text)
        self.glyph, self.caption = glyph, caption
        self.setCheckable(True)
        self.setAccessibleName(text)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def sizeHint(self):
        metrics = self.fontMetrics()
        texts = (self.text(), self.caption)
        width = max(metrics.boundingRect(text).width() for text in texts)
        lines = 2 if self.caption else 1
        height = lines * metrics.height() + 8 + (28 if self.glyph else 0)
        return QtCore.QSize(width + 10, height)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = start_painting(self)
        fill = self.palette().color(QtGui.QPalette.Button)
        if self.isChecked():
            fill = ACCENT
        elif self.underMouse():
            fill = fill.lighter(115)
        draw_box(self, painter, fill, highlighted=self.isChecked())

        text = QtGui.QColor("white")
        if not self.isChecked():
            text = self.palette().color(QtGui.QPalette.ButtonText)
        line = self.fontMetrics().height()
        top = 4
        if self.glyph:
            square = QtCore.QRectF(0.5 * self.width() - 12, top + 1, 24, 24)
            self.glyph.paint(painter, square, text)
            top += 28
        painter.setPen(text)
        row = QtCore.QRect(0, top, self.width(), line)
        painter.drawText(row, QtCore.Qt.AlignCenter, self.text())
        if self.caption:
            painter.setPen(faded(text, 170))
            painter.drawText(
                row.translated(0, line), QtCore.Qt.AlignCenter, self.caption
            )


class StepHeader(QtWidgets.QAbstractButton):
    """Title bar of a step: its number, its name and what is currently set."""

    def __init__(self, number: int, title: str):
        super().__init__()
        self.number = number
        self.summary = ""
        self.setText(title)
        self.setCheckable(True)
        self.setFixedHeight(32)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip("Click to open or close this step.")

    def sizeHint(self):
        return QtCore.QSize(200, 32)

    def set_summary(self, text: str) -> None:
        self.summary = text
        self.setAccessibleDescription(text)
        self.update()

    def paintEvent(self, event):
        painter = start_painting(self)
        text = self.palette().color(QtGui.QPalette.WindowText)
        draw_box(self, painter, faded(text, 45 if self.underMouse() else 28))

        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(ACCENT)
        badge = QtCore.QRectF(8, 6, 20, 20)
        painter.drawEllipse(badge)
        bold = QtGui.QFont(self.font())
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(QtGui.QColor("white"))
        painter.drawText(badge, QtCore.Qt.AlignCenter, str(self.number))
        painter.setPen(text)
        row = self.rect().adjusted(38, 0, -28, 0)
        painter.drawText(row, QtCore.Qt.AlignVCenter, self.text())

        used = QtGui.QFontMetrics(bold).boundingRect(self.text()).width() + 16
        painter.setFont(self.font())
        painter.setPen(faded(text, 170))
        row.adjust(used, 0, 0, 0)
        summary = self.fontMetrics().elidedText(
            self.summary, QtCore.Qt.ElideRight, row.width()
        )
        painter.drawText(row, QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, summary)

        x, y, size = self.width() - 15, 16, 4
        arrow = [(-size, -2), (0, 2), (size, -2)]
        if not self.isChecked():
            arrow = [(-2, -size), (2, 0), (-2, size)]
        painter.setPen(QtGui.QPen(text, 1.6))
        painter.drawPolyline(
            QtGui.QPolygonF([QtCore.QPointF(x + dx, y + dy) for dx, dy in arrow])
        )


class RunButton(QtWidgets.QAbstractButton):
    """The main button, which fills up as the work progresses."""

    def __init__(self, text: str):
        super().__init__()
        self.progress = 0.0
        self.setText(text)
        self.setFixedHeight(38)
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def sizeHint(self):
        return QtCore.QSize(200, 38)

    def show_progress(self, text: str, progress: float) -> None:
        self.progress = progress
        self.setText(text)
        self.update()

    def paintEvent(self, event):
        painter = start_painting(self)
        fill = ACCENT.lighter(112) if self.underMouse() else ACCENT
        busy = self.progress > 0.0
        draw_box(self, painter, faded(fill, 90) if busy else fill)
        if busy:
            done = QtCore.QRectF(self.rect())
            done.setWidth(done.width() * min(self.progress, 1.0))
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(done, 3, 3)
        font = QtGui.QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor("white"))
        painter.drawText(self.rect(), QtCore.Qt.AlignCenter, self.text())
