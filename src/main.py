"""Opens Coffee Works in Maya.

Use drag_into_maya.py for a normal installation. To run without installing,
execute this in the Script Editor (Python tab), with your own path:

    import runpy
    runpy.run_path("/path/to/Procedural-Fluid-Engine/src/main.py", run_name="__main__")
"""
import os
import sys


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    scripts = os.path.join(here, "scripts").replace("\\", "/")
    if scripts not in sys.path:
        sys.path.append(scripts)
    import fluid_engine

    return fluid_engine.show()


if __name__ == "__main__":
    main()
