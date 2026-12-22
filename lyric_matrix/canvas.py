"""The drawing surface that every mode renders into."""
from __future__ import annotations

import numpy as np

from .fonts import Font

Color = tuple[float, float, float]


class Canvas:
    """A height x width x 3 uint8 image, plus a few helpers.

    Modes may write to `px` directly. Most build a float image with numpy and
    finish with `canvas.put(image)`.
    """

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.px = np.zeros((height, width, 3), dtype=np.uint8)

    def clear(self) -> None:
        self.px[:] = 0

    def put(self, image: np.ndarray) -> None:
        """Copy a full-size image in. Float values are clipped to 0..255."""
        if image.dtype == np.uint8:
            self.px[:] = image
        else:
            self.px[:] = np.clip(image, 0, 255)

    def paste(self, image: np.ndarray, x: int, y: int, alpha: float = 1.0) -> None:
        """Draw a smaller image at (x, y), cropping whatever falls outside."""
        region = self._overlap(x, y, image.shape[1], image.shape[0])
        if region is None:
            return
        dst, src = region
        self.px[dst] = self.px[dst] * (1 - alpha) + image[src] * alpha

    def text(self, font: Font, text: str, x: int, y: int, color: Color, alpha: float = 1.0) -> None:
        """Draw one line of text with its top-left corner at (x, y)."""
        self.mask(font.render(text), x, y, color, alpha)

    def mask(self, mask: np.ndarray, x: int, y: int, color: Color, alpha: float = 1.0) -> None:
        """Paint `color` wherever the boolean mask is set."""
        if alpha <= 0:
            return
        region = self._overlap(x, y, mask.shape[1], mask.shape[0])
        if region is None:
            return
        dst, src = region
        cover = mask[src][..., None] * min(alpha, 1.0)
        blended = self.px[dst] * (1 - cover) + np.asarray(color, np.float32) * cover
        self.px[dst] = np.clip(blended, 0, 255)

    def _overlap(self, x: int, y: int, w: int, h: int):
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + w, self.width), min(y + h, self.height)
        if x0 >= x1 or y0 >= y1:
            return None
        dst = (slice(y0, y1), slice(x0, x1))
        src = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
        return dst, src
