"""Smoothing kernels, which weight a neighbour by its distance."""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class Kernel(ABC):
    """A radial weighting function that is zero beyond ``radius``.

    Callers only pass distances in the range [0, radius].
    """

    def __init__(self, radius: float):
        self.radius = float(radius)

    @abstractmethod
    def evaluate(self, distance: np.ndarray) -> np.ndarray:
        """Kernel value for each distance."""


class Poly6Kernel(Kernel):
    """General purpose kernel, used for density and velocity smoothing."""

    def evaluate(self, distance):
        scale = 315.0 / (64.0 * np.pi * self.radius**9)
        return scale * (self.radius**2 - distance**2) ** 3


class SpikyGradientKernel(Kernel):
    """Slope of the spiky kernel. It stays strong at short range, so pressure
    keeps particles apart."""

    def evaluate(self, distance):
        scale = -45.0 / (np.pi * self.radius**6)
        return scale * (self.radius - distance) ** 2


class ViscosityLaplacianKernel(Kernel):
    """Always positive, so viscosity can only ever remove energy."""

    def evaluate(self, distance):
        return 45.0 / (np.pi * self.radius**6) * (self.radius - distance)


class CohesionKernel(Kernel):
    """Attracts at medium range and repels at short range (Akinci et al. 2013)."""

    def evaluate(self, distance):
        h = self.radius
        shape = (h - distance) ** 3 * distance**3
        near = 2.0 * shape - h**6 / 64.0
        return 32.0 / (np.pi * h**9) * np.where(2.0 * distance > h, shape, near)
