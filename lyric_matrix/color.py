"""Color lookup tables and album-art palettes."""
from __future__ import annotations

import colorsys

import numpy as np
from PIL import Image

RGB = tuple[int, int, int]


def gradient(stops: list[tuple[float, RGB]], size: int = 256) -> np.ndarray:
    """Build a size x 3 lookup table from (position 0..1, color) stops."""
    positions = [p for p, _ in stops]
    colors = np.array([c for _, c in stops], dtype=np.float32)
    x = np.linspace(0, 1, size)
    return np.stack([np.interp(x, positions, colors[:, i]) for i in range(3)], axis=1).astype(np.float32)


def lookup(table: np.ndarray, value: np.ndarray) -> np.ndarray:
    """Map an array of 0..1 values through a lookup table."""
    index = np.clip(value * (len(table) - 1), 0, len(table) - 1).astype(np.intp)
    return table[index]


def vivid(color: RGB, min_value: float = 0.85, max_saturation: float = 0.8) -> RGB:
    """Brighten a color so that text in it reads on black LEDs."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in color))
    if s < 0.12:
        s = 0.0  # near-gray: go white rather than invent a hue
    r, g, b = colorsys.hsv_to_rgb(h, min(s, max_saturation), max(v, min_value))
    return round(r * 255), round(g * 255), round(b * 255)


def dominant_colors(image: Image.Image, count: int = 3) -> list[RGB]:
    """Pick the most characteristic colors of an album cover.

    Ranks by area weighted toward saturation, so a small red logo on a black
    cover wins over the black.
    """
    small = image.convert("RGB").resize((48, 48))
    quantized = small.quantize(colors=10, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette()
    ranked = []
    for area, index in quantized.getcolors():
        rgb = tuple(palette[index * 3:index * 3 + 3])
        _, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        ranked.append((area ** 0.5 * (0.08 + s) * (0.1 + v), rgb))
    ranked.sort(reverse=True)

    chosen: list[RGB] = []
    for _, rgb in ranked:
        if all(sum(abs(a - b) for a, b in zip(rgb, other)) > 90 for other in chosen):
            chosen.append(rgb)
        if len(chosen) == count:
            break
    while len(chosen) < count:
        chosen.append(chosen[-1])
    return chosen
