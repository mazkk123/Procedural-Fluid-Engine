"""Installs the Python packages that Maya does not ship with.

NumPy is required. Numba is optional: it compiles the fast solver.
"""
from __future__ import annotations

import importlib
import os
import site
import subprocess
import sys
from typing import List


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


def ensure_numpy() -> bool:
    """Return True once NumPy is importable, offering to install it if not."""
    if has_package("numpy"):
        return True

    from maya import cmds

    answer = cmds.confirmDialog(
        title="Coffee Works needs two Python packages",
        message="NumPy runs the fluid solver, and Numba makes it many times faster.\n"
        "This Maya does not have them yet.\n\n"
        "Download and install them now? This takes about 100 MB, and Maya will "
        "be unresponsive until it is done.",
        button=["Install", "Cancel"],
        defaultButton="Install",
        cancelButton="Cancel",
        dismissString="Cancel",
    )
    if answer != "Install":
        return False
    try:
        try:
            install("numpy", "numba")
        except RuntimeError:
            install("numpy")  # Enough to work, only slower.
    except RuntimeError as error:
        cmds.warning(str(error))
        return False
    if not has_package("numpy"):
        cmds.warning("NumPy was installed. Restart Maya to finish.")
        return False
    return True
