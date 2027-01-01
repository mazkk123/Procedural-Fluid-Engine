# Procedural Fluid Engine

A particle fluid tool for Autodesk Maya, based on smoothed particle hydrodynamics
(SPH). You choose the liquid, the shape it starts in and the container it falls
into, and watch it simulate in the viewport from a dockable panel called
**Coffee Works**.

Version 2 is a rewrite of the original script for current versions of Maya:

| | Version 1 | Version 2 |
| --- | --- | --- |
| Maya | Python 2 only | 2022 and later (Python 3) |
| Particles | up to about 2,500 | up to 1,000,000 |
| In the scene | one keyframed sphere and material per particle | particles or a liquid surface, as one mesh driven by a cache file |
| Lights | none | three ready-made setups |
| Interface | seven tabs in a fixed window | one dockable panel, in the order you use it |

## Installing

1. Put this folder somewhere permanent.
2. Drag `drag_into_maya.py` from your file browser into a Maya viewport.

This adds a **Coffee Works** button to the current shelf and opens the panel. If
Maya does not have NumPy and Numba yet, the tool offers to install them. If you
move the folder later, drag the file in again.

Numba compiles the standard solver, which uses every processor core. If it cannot
be installed, the tool falls back to a slower solver that stops at 100,000
particles, and the panel shows a button to try again.

To run it without installing, see the top of `src/main.py`.

## Using it

The picture at the top is a side view of your setup: where the fluid starts and
roughly how high it will settle. Drag the fluid in it to move it. Below that, work
down the steps:

1. **Container**: add a machine and cup, or select any object and press *Fit to
   selected object*.
2. **Fluid**: pick water, milk or coffee, then adjust the thickness and bounce.
3. **Starting shape**: the block of fluid at the first frame.
4. **Detail**: pick a quality. Start with *Draft*.
5. **Timing**: length and speed.
6. **Look**: show the result as separate *Particles* or as one liquid *Surface*.
   You can switch without simulating again. *Copy this frame to a mesh* makes an
   ordinary mesh for modelling or export.
7. **Lights**: pick a studio, sunlight or spotlight setup and press *Create lights*.
   It fits itself around your container and switches the viewports to scene
   lighting. Changing its values afterwards replaces the lights.

Then press **Simulate**. The fluid appears frame by frame with the time left, and
*Cancel* keeps the frames that are finished. Each step shows its current choice in
its title bar, and hides the finer controls under *More options*. Drag a slider to
change it, or double-click it to type a number.

Good to know:

- More particles add detail to the *same amount* of fluid. Particle mass and
  spacing follow from the count. Make the emitter bigger for more fluid.
- *Shown* (under Look) is the percentage of particles that are drawn. *Extreme*
  lowers it to keep playback usable, so set it back to 100 before rendering.
- The surface is always built from all of the particles. Its number of vertices
  changes from frame to frame, so renderers cannot add motion blur to it.
- *Surface* still uses a dense grid. When a spill spreads very wide (beyond about 20
  units at 100,000 particles) the mesh gets coarser and small droplets can vanish.
  *Particles* has no such limit.
- *Clarity* (under Fluid) makes the surface see-through. For realistic refraction,
  assign your renderer's own glass or liquid material instead.
- The lights are standard Maya spot and directional lights, without distance decay.
- The container is a simple shape, not the model itself, and it does not follow
  the model if you move it.
- The result is saved with the scene and can be rendered or exported to Alembic.
  It needs its cache file, in `cache/coffeeWorks` of the Maya project. Every run
  writes a new file, so delete old ones when you no longer need them.
- `mug.obj`, `glass.obj` and `sec_coffee_machine.obj` are not in this repository,
  so they are not offered. Put the files in `artefacts/MayaScene` to add them.

Solver time per frame, measured on four processor cores outside Maya with the fast
engine and default settings. Drawing in Maya comes on top of this.

| Quality | Particles | Time per frame | 120 frames on disk |
| --- | --- | --- | --- |
| Medium | 5,000 | 0.03 s | 7 MB |
| High | 25,000 | 0.2 s | 36 MB |
| Ultra | 100,000 | 1 s | 144 MB |
| Extreme | 500,000 | 7 s | 720 MB |
| The most | 1,000,000 | 18 s | 1.4 GB |

Building the surface took another 0.1 s at 100,000 particles and 0.5 s at 500,000.

The compiled solver looks neighbours up in a dense grid while the fluid is compact
and in a hash table once it has spread out, so large open spills (*Floor only*) cost
no more per step than compact ones. It chooses by itself on every step.

Splashes are finer and livelier at higher qualities, so check the timing with
*Medium* rather than *Draft* if they matter.

## How the code is organised

Each part of the tool has an abstract base class. To extend it, write a subclass
and, where there is one, add it to the dictionary at the end of the file. New
emitters, containers, particle shapes and light setups then appear in the panel by themselves.

| Base class | File in `src/scripts/fluid_engine` | Implementations |
| --- | --- | --- |
| `Kernel` | `core/kernels.py` | poly6, spiky, viscosity, cohesion |
| `NeighbourSearch` | `core/neighbours.py` | grid, brute force (for tests) |
| `BodyForce`, `PairForce` | `core/forces.py` | gravity, buoyancy, pressure, viscosity, surface tension |
| `Emitter`, `Distribution` | `core/emitters.py` | cylinder, box; uniform, random |
| `Collider` | `core/colliders.py` | cup, box, floor |
| `FluidSolver` | `core/solver.py` | SPH, and the compiled version in `core/turbo.py` |
| `Representation` | `representations.py` | particles, surface |
| `Surfacer`, `Splatter` | `core/surfacing.py`, `core/splatting.py` | surface nets; NumPy and compiled |
| `LightRig` | `lighting.py` | studio, sunlight, spotlight |
| `CellLayout` | `core/cells.py` | dense grid, hash grid, automatic |
| `ParticleShape` | `shapes.py` | octahedron, icosahedron, icosphere |
| `SceneAdapter` | `scene/base.py` | Maya |
| `Field`, `Section` | `ui/fields.py`, `ui/sections.py` | the panel's controls and steps |
| `Glyph` | `ui/glyphs.py` | the drawings on the buttons |
| `DockHost` | `ui/dock.py` | Maya workspace control |

The custom painted widgets are in `ui/widgets.py` and `ui/preview.py`. Forces added to
`SPHSolver` are not used by the compiled solver, which has the standard ones built in.

Only `scene/maya_scene.py`, `ui/dock.py`, `dependencies.py` and the plug-in
`src/plug-ins/fluidCacheNode.py` use Maya. Everything else runs and is tested
without it:

    pip install numpy numba pytest PySide6
    python -m pytest tests

The report on the original algorithm is in `docs/report.pdf`. `docs/html`
describes version 1.
