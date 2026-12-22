"""Wax blobs that warm, rise, cool and sink, merging as they meet."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import gradient, lookup
from ..draw import smoothstep
from .base import Mode


class LavaLamp(Mode):
    name = "lava_lamp"
    defaults = {"speed": 1.0, "blobs": 0}

    def setup(self) -> None:
        self._time = 0.0
        aspect = self.width / self.height
        count = self.settings["blobs"] or int(round(3.5 + 2.4 * aspect))
        h = self.height
        self._x = (np.arange(count) + self.rng.uniform(0.2, 0.8, count)) / count * self.width
        self._home = self._x.copy()
        self._y = self.rng.uniform(0.1 * h, 0.95 * h, count)
        self._vy = np.zeros(count)
        self._heat = self.rng.uniform(0.2, 0.8, count)
        self._radius = self.rng.uniform(0.10, 0.19, count) * h
        self._phase = self.rng.uniform(0, 6.28, count)

        # Hot and yellow at the base, deep red by the top.
        self._wax = gradient([(0.0, (190, 10, 48)), (0.35, (240, 42, 22)), (0.7, (255, 118, 10)), (1.0, (255, 186, 48))])
        depth = self.Y / h
        self._liquid = lookup(gradient([(0.0, (15, 2, 34)), (0.55, (40, 3, 44)), (1.0, (96, 14, 30))]), depth)
        self._depth = depth

    def update(self, dt: float) -> None:
        dt *= self.settings["speed"]
        self._time += dt
        h = self.height
        # Wax only trades heat at the ends: it warms on the base and cools at the
        # cap. In between it keeps going the way it was going.
        height = self._y / h
        rate = np.where((height > 0.80) | (height < 0.20), 0.30 * (1 + 0.45 * np.sin(self._phase)), 0.0)
        around = (height > 0.5).astype(float)
        self._heat += (around - self._heat) * rate * dt + np.sign(self._heat - 0.5) * 0.02 * dt
        self._heat = np.clip(self._heat, 0, 1)
        lift = (self._heat - 0.5) * h * 0.21
        self._vy += (-lift - self._vy * 0.9) * dt
        self._y += self._vy * dt
        beyond = np.clip(self._y, 0.02 * h, 1.0 * h)
        self._vy[self._y != beyond] *= 0.5
        self._y = beyond
        self._x = self._home + np.sin(self._time * 0.11 + self._phase) * h * 0.32

    def render(self, canvas: Canvas) -> None:
        field = self._field()
        wax = smoothstep(0.86, 1.12, field)

        # The slope of the field acts as a surface normal, which gives soft 3D shading.
        slope_y, slope_x = np.gradient(np.minimum(field, 2.4))
        steepness = np.sqrt(slope_x ** 2 + slope_y ** 2 + 0.02)
        shine = np.clip((slope_x * 0.45 + slope_y * 0.9) / steepness, 0, 1) ** 2 * smoothstep(0.02, 0.3, steepness)

        warmth = np.clip(self._depth * 0.95 + 0.10 * np.clip(field - 1, 0, 1.5), 0, 1)
        colors = lookup(self._wax, warmth)
        colors = colors * (0.80 + 0.10 * np.minimum(field, 2.0))[..., None]
        colors += shine[..., None] * np.array((45, 62, 34), np.float32)

        glow = np.clip(field, 0, 1)[..., None] ** 2 * np.array((62, 12, 22), np.float32)
        image = self._liquid + glow
        image += wax[..., None] * (colors - image)
        canvas.put(image)

    def _field(self) -> np.ndarray:
        """Sum of (r^2/d^2)^1.5 from every blob. The wax surface is where this equals 1.

        The extra power makes influence fall off faster, so blobs only reach for
        each other once they are close.
        """
        dx = self.X[None] - self._x[:, None, None]
        # Moving blobs stretch along their path, like real wax.
        stretch = (1 + np.clip(np.abs(self._vy) / (self.height * 0.25), 0, 0.5))[:, None, None]
        dy = (self.Y[None] - self._y[:, None, None]) / stretch
        squared = (dx * dx + dy * dy) * stretch + 0.5
        ratio = self._radius[:, None, None] ** 2 / squared
        field = (ratio * np.sqrt(ratio)).sum(axis=0)

        # The pool of wax at the bottom, gently uneven.
        swell = 1 + 0.35 * np.sin(self.X * 0.13 + self._time * 0.25) + 0.25 * np.sin(self.X * 0.071 - self._time * 0.17)
        pool = self.height * 0.07 * swell
        return field + np.exp((self.Y - (self.height - pool)) / (self.height * 0.055))
