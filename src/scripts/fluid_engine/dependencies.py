"""Installs the Python packages that Maya does not ship with.

Numba compiles the standard solver. Only NumPy is strictly required, because
there is a slower solver for versions of Maya that Numba does not support.
"""
from __future__ import annotations

import importlib
import os
import site
import subprocess
import sys
from typing import List

# Ask about Numba only once in each Maya session.
_numba_declined = False


def has_package(name: str) -> bool:
    try:
        importlib.import_module(name)
    except ImportError:
        return False
    return True


def mayapy_path() -> str:
    """Path of the Python interpreter that belongs to the running Maya."""
    name = "mayapy.exe" if os.name == "nt" else "mayapy"
    beside_maya = os.path.join(os.path.dirname(sys.executable), name)
    if os.path.exists(beside_maya):
        return beside_maya
    return os.path.join(os.environ.get("MAYA_LOCATION", ""), "bin", name)


def install(*packages: str) -> None:
    """Install packages for the current user. Raises RuntimeError on failure."""
    command: List[str] = [mayapy_path(), "-m", "pip", "install", "--user", *packages]
    try:
        subprocess.run(
            command, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
    except (OSError, subprocess.CalledProcessError) as error:
        output = getattr(error, "output", None) or b""
        print(output.decode("utf-8", "replace"))
        raise RuntimeError(
            "Could not install {} (see the Script Editor).".format(packages[0])
        ) from error
    site.addsitedir(site.getusersitepackages())
    importlib.invalidate_caches()


def install_numba() -> None:
    """Install Numba without replacing the NumPy that is already in use."""
    import numpy

    install("numba", "numpy=={}".format(numpy.__version__))
    if not has_package("numba"):
        raise RuntimeError("Numba was installed. Restart Maya to use it.")


def ensure_packages() -> bool:
    """Offer to install whatever is missing. Returns True if the tool can run.

    Numba is the standard engine, but the tool still works without it, so
    declining it or failing to install it only leads to the slower solver.
    """
    global _numba_declined
    needs_numpy = not has_package("numpy")
    if not needs_numpy and (_numba_declined or has_package("numba")):
        return True

    from maya import cmds

    answer = cmds.confirmDialog(
        title="Set up Coffee Works",
        message="Coffee Works uses the Python packages NumPy and Numba to simulate "
        "quickly on every processor core.\nThis Maya does not have {} yet.\n\n"
        "Download and install now? This takes about 100 MB, and Maya will be "
        "unresponsive until it is done.".format(
            "them" if needs_numpy else "Numba"
        ),
        button=["Install", "Not now"],
        defaultButton="Install",
        cancelButton="Not now",
        dismissString="Not now",
    )
    if answer != "Install":
        _numba_declined = True
        return not needs_numpy

    try:
        if needs_numpy:
            _install_both()
        else:
            install_numba()
    except RuntimeError as error:
        _numba_declined = True
        cmds.warning("{} Using the slower solver for now.".format(error))
    if not has_package("numpy"):
        cmds.warning("NumPy is not available yet. Restart Maya and try again.")
        return False
    return True


def _install_both() -> None:
    try:
        install("numpy", "numba")
    except RuntimeError:
        install("numpy")  # Enough to work, only slower.
        raise
