"""Procedural Fluid Engine: an SPH particle fluid tool for Autodesk Maya.

Nothing heavy is imported here, so that the launcher can check for NumPy
before any module that needs it is loaded.
"""

__version__ = "2.0.0"


def show():
    """Open the dockable Coffee Works panel inside Maya."""
    from .dependencies import ensure_numpy

    if not ensure_numpy():
        return None
    from .ui.dock import MayaDock

    return MayaDock().show()
