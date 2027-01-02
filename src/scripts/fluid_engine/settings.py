"""User-facing settings and liquid presets. No Maya, Qt or NumPy needed."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Tuple

Vector = Tuple[float, float, float]


@dataclass
class SimulationSettings:
    """Everything the user can control. The defaults pour water into the cup.

    Lengths are in scene units and angles in degrees.
    """

    # Recipe. The shares of milk and foam are of the drink and of the milk.
    recipe: str = "Single liquid"
    cup_fill: float = 0.6
    milk_share: float = 0.67
    foam_share: float = 0.15
    blending: float = 0.5
    swirl: float = 0.0

    # Container. The centre is the middle of the container's floor.
    container_type: str = "Cup"
    container_center: Vector = (0.367, -0.05, 0.347)
    container_radius: float = 0.91
    container_top_radius: float = 1.32
    container_height: float = 3.5

    # Fluid
    density: float = 998.2
    viscosity: float = 3.5
    stiffness: float = 3.0
    surface_tension: float = 0.0728
    buoyancy: float = 0.0
    bounciness: float = 0.1
    colour: Vector = (0.0, 0.0, 1.0)
    clarity: float = 0.5

    # Emitter. The centre is the middle of the block of fluid.
    emitter_shape: str = "Cylinder"
    distribution: str = "Uniform"
    emitter_center: Vector = (0.367, 4.5, 0.347)
    emitter_radius: float = 0.8
    emitter_height: float = 3.0
    initial_velocity: Vector = (0.0, 0.0, 0.0)

    # Particles
    particle_count: int = 5000
    neighbour_range: float = 2.0

    # Simulation
    start_frame: int = 1
    frame_count: int = 120
    time_step: float = 0.01
    gravity: Vector = (0.0, -9.8, 0.0)

    # Look
    display_as: str = "Particles"
    materials: str = "Blended"
    particle_size: float = 1.0
    particle_shape: str = "Smooth"
    viewport_percent: int = 100
    surface_detail: float = 1.5
    surface_smoothing: int = 2
    bubbles: float = 0.0  # share of them that is shown
    bubble_size: float = 1.0

    # Lights
    light_rig: str = "Studio"
    light_brightness: float = 1.0
    light_warmth: float = 0.15
    light_angle: float = 0.0

    def copy(self) -> "SimulationSettings":
        return replace(self)


@dataclass(frozen=True)
class FluidPreset:
    """Physical values, colour and transparency of a named liquid."""

    density: float
    viscosity: float
    stiffness: float
    surface_tension: float
    colour: Vector
    clarity: float
    buoyancy: float = 0.0
    bounciness: float = 0.1

    def values(self) -> Dict[str, object]:
        return dict(self.__dict__)


FLUID_PRESETS: Dict[str, FluidPreset] = {
    "Water": FluidPreset(998.2, 3.5, 3.0, 0.0728, (0.0, 0.0, 1.0), 0.5),
    "Milk": FluidPreset(1036.2, 2.0, 5.0, 0.0728, (1.0, 1.0, 1.0), 0.0),
    "Coffee": FluidPreset(1250.0, 10.0, 2.0, 0.01, (0.58, 0.29, 0.0), 0.1),
}

COFFEE_ROASTS: Dict[str, Vector] = {
    "Light": (0.7, 0.4, 0.1),
    "Medium": (0.5, 0.3, 0.1),
    "Dark": (0.6, 0.27, 0.2),
    "Very dark": (0.35, 0.25, 0.2),
}

# One mesh for everything, or one for each liquid.
MATERIAL_STYLES = ("Blended", "Separate")

# Quality level -> number of particles.
QUALITY_LEVELS: Dict[str, int] = {
    "Draft": 1000,
    "Medium": 5000,
    "High": 25000,
    "Ultra": 100000,
    "Extreme": 500000,
}
MIN_PARTICLES = 100
MAX_PARTICLES = 1000000
# The most that the solver handles sensibly without Numba.
MAX_PARTICLES_WITHOUT_TURBO = 100000
# Choosing a quality level never draws more than this many in the viewport.
COMFORTABLE_VIEWPORT_PARTICLES = 100000
