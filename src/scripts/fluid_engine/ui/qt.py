"""Qt bindings: PySide6 in Maya 2025 and later, PySide2 before that."""
try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
    from shiboken2 import wrapInstance

Signal = QtCore.Signal


def mouse_position(event):
    """Where a mouse event happened in its widget, as a QPointF."""
    return event.position() if hasattr(event, "position") else event.localPos()


__all__ = ["QtCore", "QtGui", "QtWidgets", "Signal", "mouse_position", "wrapInstance"]
