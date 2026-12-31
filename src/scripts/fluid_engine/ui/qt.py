"""Qt bindings: PySide6 in Maya 2025 and later, PySide2 before that."""
try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
    from shiboken2 import wrapInstance

__all__ = ["QtCore", "QtGui", "QtWidgets", "wrapInstance"]
