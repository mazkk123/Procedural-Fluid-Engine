"""Checks for NumPy, which Maya does not ship with."""
from __future__ import annotations

import importlib
import os
import site
import subprocess
import sys


def has_numpy() -> bool:
    try:
        importlib.import_module("numpy")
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


def ensure_numpy() -> bool:
    """Return True once NumPy is importable, offering to install it if not."""
    if has_numpy():
        return True

    from maya import cmds

    command = [mayapy_path(), "-m", "pip", "install", "--user", "numpy"]
    answer = cmds.confirmDialog(
        title="NumPy is required",
        message="The fluid solver needs NumPy, which this Maya does not have.\n\n"
        "Install it now? Maya will be unresponsive for a moment while this runs:\n\n"
        + " ".join(command),
        button=["Install", "Cancel"],
        defaultButton="Install",
        cancelButton="Cancel",
        dismissString="Cancel",
    )
    if answer != "Install":
        return False

    try:
        subprocess.run(
            command, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
    except (OSError, subprocess.CalledProcessError) as error:
        output = getattr(error, "output", None) or b""
        print(output.decode("utf-8", "replace"))
        cmds.warning("Could not install NumPy: {} (see Script Editor)".format(error))
        return False

    site.addsitedir(site.getusersitepackages())
    importlib.invalidate_caches()
    if not has_numpy():
        cmds.warning("NumPy was installed. Restart Maya to finish.")
        return False
    return True
