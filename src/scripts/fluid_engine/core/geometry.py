"""Shared helpers for outlines, which are lists of polylines."""
from __future__ import annotations

import numpy as np


def ring(center, radius: float, height: float, segments: int = 32) -> np.ndarray:
    """A closed horizontal circle, ``height`` above ``center``."""
    angle = np.linspace(0.0, 2.0 * np.pi, segments + 1)
    return np.column_stack(
        (
            center[0] + radius * np.cos(angle),
            np.full(segments + 1, center[1] + height),
            center[2] + radius * np.sin(angle),
        )
    )


def square(center, half_width: float, height: float) -> np.ndarray:
    """A closed horizontal square, ``height`` above ``center``."""
    corners = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)], dtype=float)
    return np.column_stack(
        (
            center[0] + half_width * corners[:, 0],
            np.full(5, center[1] + height),
            center[2] + half_width * corners[:, 1],
        )
    )


def silhouette(outline: list) -> list:
    """Side view of an outline: (left, right, y) of each horizontal loop."""
    return [
        (float(line[:, 0].min()), float(line[:, 0].max()), float(line[0, 1]))
        for line in outline
        if len(line) > 2
    ]


def joined(lower: np.ndarray, upper: np.ndarray, step: int) -> list:
    """Two closed loops plus the vertical edges between them."""
    edges = [np.array([lower[i], upper[i]]) for i in range(0, len(lower) - 1, step)]
    return [lower, upper] + edges
