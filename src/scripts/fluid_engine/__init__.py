"""Procedural Fluid Engine: an SPH particle fluid tool for Autodesk Maya.

Nothing heavy is imported here, so that the launcher can check for NumPy
and Numba before any module that needs them is loaded.
"""

__version__ = "2.0.0"


def show():
    """Open the dockable Coffee Works panel inside Maya."""
    from .dependencies import ensure_packages

    if not ensure_packages():
        return None
    from .ui.dock import MayaDock

    return MayaDock().show()
