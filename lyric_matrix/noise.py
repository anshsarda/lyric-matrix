"""Perlin noise, baked into tiling textures.

Computing noise every frame is too slow on a Pi. Building a texture once and
sliding over it looks the same and costs one lookup per pixel.
"""
from __future__ import annotations

import numpy as np


def perlin_texture(height: int, width: int, cells_y: int, cells_x: int, rng: np.random.Generator) -> np.ndarray:
    """One octave of Perlin noise in roughly -1..1 that tiles in both directions."""
    angles = rng.uniform(0, 2 * np.pi, (cells_y, cells_x))
    grad_x, grad_y = np.cos(angles), np.sin(angles)
    y = np.arange(height) * cells_y / height
    x = np.arange(width) * cells_x / width
    yi, xi = y.astype(int), x.astype(int)
    fy, fx = (y - yi)[:, None], (x - xi)[None, :]

    def corner(dy: int, dx: int) -> np.ndarray:
        rows, cols = (yi + dy) % cells_y, (xi + dx) % cells_x
        grid = np.ix_(rows, cols)
        return grad_x[grid] * (fx - dx) + grad_y[grid] * (fy - dy)

    def fade(t: np.ndarray) -> np.ndarray:
        return t * t * t * (t * (t * 6 - 15) + 10)

    u, v = fade(fx), fade(fy)
    top = corner(0, 0) * (1 - u) + corner(0, 1) * u
    bottom = corner(1, 0) * (1 - u) + corner(1, 1) * u
    return ((top * (1 - v) + bottom * v) * 1.41).astype(np.float32)


def fbm_texture(height: int, width: int, cells_y: int, cells_x: int, rng: np.random.Generator,
                octaves: int = 3) -> np.ndarray:
    """Layered Perlin noise, normalized to 0..1."""
    total = np.zeros((height, width), dtype=np.float32)
    for octave in range(octaves):
        scale = 2 ** octave
        total += perlin_texture(height, width, cells_y * scale, cells_x * scale, rng) / scale
    total -= total.min()
    return total / total.max()


def sample(texture: np.ndarray, y, x) -> np.ndarray:
    """Read a texture at fractional positions, blending neighbors and wrapping."""
    h, w = texture.shape
    y, x = np.broadcast_arrays(np.asarray(y, np.float32), np.asarray(x, np.float32))
    y0, x0 = np.floor(y), np.floor(x)
    fy, fx = y - y0, x - x0
    y0, x0 = y0.astype(np.intp) % h, x0.astype(np.intp) % w
    y1, x1 = (y0 + 1) % h, (x0 + 1) % w
    top = texture[y0, x0] * (1 - fx) + texture[y0, x1] * fx
    bottom = texture[y1, x0] * (1 - fx) + texture[y1, x1] * fx
    return top * (1 - fy) + bottom * fy
