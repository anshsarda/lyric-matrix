"""Soft-edged shapes for float images.

Each shape function returns "coverage": how much of each pixel the shape fills,
0..1. At this resolution soft edges are what make motion look smooth.
"""
from __future__ import annotations

import numpy as np


def pixel_grid(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """X and Y coordinates of every pixel center."""
    x = np.arange(width, dtype=np.float32) + 0.5
    y = np.arange(height, dtype=np.float32) + 0.5
    return np.meshgrid(x, y)


def smoothstep(low: float, high: float, value):
    t = np.clip((value - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def disc(X, Y, cx: float, cy: float, radius: float) -> np.ndarray:
    return np.clip(radius + 0.5 - np.hypot(X - cx, Y - cy), 0, 1)


def ring(X, Y, cx: float, cy: float, radius: float, thickness: float = 1.0) -> np.ndarray:
    return np.clip(thickness / 2 + 0.5 - np.abs(np.hypot(X - cx, Y - cy) - radius), 0, 1)


def line(X, Y, x0: float, y0: float, x1: float, y1: float, thickness: float = 1.0) -> np.ndarray:
    dx, dy = x1 - x0, y1 - y0
    t = np.clip(((X - x0) * dx + (Y - y0) * dy) / max(dx * dx + dy * dy, 1e-6), 0, 1)
    return np.clip(thickness / 2 + 0.5 - np.hypot(X - x0 - t * dx, Y - y0 - t * dy), 0, 1)


def box(X, Y, x0: float, y0: float, x1: float, y1: float, corner: float = 0.0) -> np.ndarray:
    qx = np.abs(X - (x0 + x1) / 2) - (x1 - x0) / 2 + corner
    qy = np.abs(Y - (y0 + y1) / 2) - (y1 - y0) / 2 + corner
    distance = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - corner
    return np.clip(0.5 - distance, 0, 1)


def paint(image: np.ndarray, coverage: np.ndarray, color) -> None:
    """Blend a color (or a full image of colors) over the image, in place."""
    image += coverage[..., None] * (np.asarray(color, np.float32) - image)


def glow_points(image: np.ndarray, x: np.ndarray, y: np.ndarray, color: np.ndarray) -> None:
    """Add light at fractional positions, shared across the four nearest pixels.

    `color` is N x 3, or a single color for all points.
    """
    height, width = image.shape[:2]
    color = np.broadcast_to(np.asarray(color, np.float32), (len(x), 3))
    x, y = x - 0.5, y - 0.5
    x0, y0 = np.floor(x).astype(np.intp), np.floor(y).astype(np.intp)
    fx, fy = x - x0, y - y0
    for dx, dy, weight in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                           (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        px, py = x0 + dx, y0 + dy
        ok = (px >= 0) & (px < width) & (py >= 0) & (py < height)
        np.add.at(image, (py[ok], px[ok]), color[ok] * weight[ok, None])
