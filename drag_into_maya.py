"""Installer: drag this file from your file browser into a Maya viewport.

It registers this folder as a Maya module, adds a shelf button and opens the
tool. Keep the folder where it is afterwards, or drag the file in again.
"""
import os
import sys

MODULE_NAME = "ProceduralFluidEngine"
MODULE_VERSION = "2.0"
SHELF_LABEL = "Coffee Works"
SHELF_COMMAND = "import fluid_engine\nfluid_engine.show()"


def write_module_file(modules_folder, root):
    """Tell future Maya sessions where the scripts and the plug-in are."""
    if not os.path.isdir(modules_folder):
        os.makedirs(modules_folder)
    path = os.path.join(modules_folder, MODULE_NAME + ".mod")
    with open(path, "w") as module_file:
        module_file.write("+ {} {} {}/src\n".format(MODULE_NAME, MODULE_VERSION, root))
    return path


def add_shelf_button(cmds, mel, icon):
    """Add a button to the current shelf, unless it is already there."""
    top = mel.eval("$coffeeWorksShelf = $gShelfTopLevel")
    shelf = cmds.tabLayout(top, query=True, selectTab=True)
    for button in cmds.shelfLayout(shelf, query=True, childArray=True) or []:
        if cmds.objectTypeUI(button) == "shelfButton" and (
            cmds.shelfButton(button, query=True, label=True) == SHELF_LABEL
        ):
            return
    cmds.shelfButton(
        parent=shelf,
        label=SHELF_LABEL,
        annotation="Open Coffee Works, the particle fluid tool",
        image=icon,
        imageOverlayLabel="Fluid",
        command=SHELF_COMMAND,
        sourceType="python",
    )


def onMayaDroppedPythonFile(*_):
    """Called by Maya when this file is dropped into a viewport."""
    from maya import cmds, mel

    root = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
    if sys.version_info < (3, 7):
        cmds.confirmDialog(
            title=SHELF_LABEL,
            message="Coffee Works needs Maya 2022 or later, running Python 3.",
        )
        return

    modules = os.path.join(cmds.internalVar(userAppDir=True), "modules")
    path = write_module_file(modules, root)
    print("Coffee Works: installed {}".format(path))

    scripts = root + "/src/scripts"
    if scripts not in sys.path:
        sys.path.append(scripts)
    add_shelf_button(cmds, mel, "particle.png")

    import fluid_engine

    fluid_engine.show()
