# Procedural Fluid Engine

A particle fluid tool for Autodesk Maya, based on smoothed particle hydrodynamics
(SPH). You choose the liquid, the shape it starts in and the container it falls
into, and watch it simulate in the viewport from a dockable panel called
**Coffee Works**.

Version 2 is a rewrite of the original script for current versions of Maya:

| | Version 1 | Version 2 |
| --- | --- | --- |
| Maya | Python 2 only | 2022 and later (Python 3) |
| Particles | up to about 2,500 | 1,000 to 100,000 |
| In the scene | one keyframed sphere and material per particle | one mesh of particles or liquid surface, driven by a cache file |
| Interface | seven tabs in a fixed window | one dockable panel, in the order you use it |

## Installing

1. Put this folder somewhere permanent.
2. Drag `drag_into_maya.py` from your file browser into a Maya viewport.

This adds a **Coffee Works** button to the current shelf and opens the panel. If
Maya does not have NumPy yet, the tool offers to install it. If you move the
folder later, drag the file in again.

To run it without installing, see the top of `src/main.py`.

## Using it

Work down the panel:

1. **Container**: load a machine and cup, or select any object and press *Fit to
   selected object*.
2. **Fluid**: pick water, milk or coffee, then adjust the values if you like.
3. **Emitter**: the block of fluid at the first frame. *Centre over container*
   places it for you.
4. **Particles**: pick a quality. Start with *Draft*.
5. **Timing**: length, speed and gravity.

Then press **Simulate**. The fluid appears frame by frame, and *Cancel* keeps the
frames that are finished. *Show guides* draws the emitter and container in the
viewport. Rest the mouse on any label for an explanation.

To see liquid instead of particles, set **Shape** to **Surface** in the Particles
step. You can switch after simulating, without running it again. *Smoothing*
hides the particles and *Detail* makes the faces smaller. These two and the shape
are also on the `coffeeWorks_fluid_cache` node, where smoothing can be keyed.

Good to know:

- The surface gets a new set of faces on every frame, so Maya cannot motion blur
  it. With 50,000 particles it takes about 0.2 s per frame to build.
- More particles add detail to the *same amount* of fluid. Particle mass and
  spacing follow from the count. Make the emitter bigger for more fluid.
- The container is a simple shape, not the model itself, and it does not follow
  the model if you move it.
- The result is saved with the scene and can be rendered or exported to Alembic.
  It needs its cache file, in `cache/coffeeWorks` of the Maya project. Every run
  writes a new file, so delete old ones when you no longer need them.
- `mug.obj`, `glass.obj` and `sec_coffee_machine.obj` are not in this repository,
  so their buttons are disabled. Put the files in `artefacts/MayaScene` to
  enable them.

Solver time, measured on one core outside Maya with the default settings:

| Quality | Particles | Time per frame |
| --- | --- | --- |
| Medium | 5,000 | 0.1 s |
| High | 15,000 | 0.6 s |
| Ultra | 50,000 | 3.2 s |

## How the code is organised

Each part of the tool has an abstract base class. To extend it, write a subclass
and, where there is one, add it to the dictionary at the end of the file. New
emitters, containers and particle shapes then appear in the panel by themselves.

| Base class | File in `src/scripts/fluid_engine` | Implementations |
| --- | --- | --- |
| `Kernel` | `core/kernels.py` | poly6, spiky, viscosity, cohesion |
| `NeighbourSearch` | `core/neighbours.py` | grid, brute force (for tests) |
| `BodyForce`, `PairForce` | `core/forces.py` | gravity, buoyancy, pressure, viscosity, surface tension |
| `Emitter`, `Distribution` | `core/emitters.py` | cylinder, box; uniform, random |
| `Collider` | `core/colliders.py` | cup, box, floor |
| `FluidSolver` | `core/solver.py` | SPH |
| `ParticleShape` | `shapes.py` | octahedron, icosahedron, icosphere |
| `Surface` | `surface.py` | smooth surface |
| `SceneAdapter` | `scene/base.py` | Maya |
| `Field`, `Section` | `ui/fields.py`, `ui/sections.py` | the panel's controls and steps |
| `DockHost` | `ui/dock.py` | Maya workspace control |

Only `scene/maya_scene.py`, `ui/dock.py`, `dependencies.py` and the plug-in
`src/plug-ins/fluidCacheNode.py` use Maya. Everything else runs and is tested
without it:

    pip install numpy pytest PySide6
    python -m pytest tests

The report on the original algorithm is in `docs/report.pdf`. `docs/html`
describes version 1.
