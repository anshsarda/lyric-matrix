"""Northern lights: folded curtains of green and violet over a dark treeline."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import gradient, lookup
from ..draw import glow_points
from ..noise import fbm_texture, perlin_texture, sample
from .base import Mode


class Aurora(Mode):
    name = "aurora"
    defaults = {"drift": 1.0, "curtains": 3}

    def setup(self) -> None:
        self._time = float(self.rng.uniform(0, 200))
        rng = self.rng
        self._folds = perlin_texture(128, 256, 8, 8, rng)
        self._glow = fbm_texture(128, 256, 8, 10, rng, 2)
        self._rays = fbm_texture(128, 256, 10, 64, rng, 2)
        self._texture = fbm_texture(64, 128, 6, 12, rng, 2)
        # Oxygen glows green low down. Higher up it gives way to violet and red.
        self._palette = gradient([
            (0.00, (150, 255, 170)), (0.10, (40, 255, 110)), (0.32, (8, 215, 120)),
            (0.55, (36, 120, 170)), (0.78, (120, 40, 190)), (1.00, (110, 10, 110)),
        ])
        self._sky = lookup(gradient([(0.0, (2, 2, 14)), (0.7, (3, 9, 26)), (1.0, (6, 20, 32))]), self.Y / self.height)

        count = int(self.width * self.height / 42)
        self._star_x, self._star_y = rng.uniform(0, self.width, count), rng.uniform(0, self.height * 0.92, count)
        self._star_level = rng.uniform(0.1, 1, count) ** 2.2 * 190
        self._star_phase = rng.uniform(0, 6.28, count)
        self._land = self._make_treeline()

    def _make_treeline(self) -> np.ndarray:
        """Coverage of rolling hills with a ragged row of pines."""
        x = np.arange(self.width) + 0.5
        h = self.height
        hills = h * 0.08 + h * 0.045 * np.sin(x / h * 1.7 + 1) + h * 0.03 * np.sin(x / h * 3.9)
        trees = np.zeros(self.width)
        at = 0.0
        while at < self.width:
            tall = float(self.rng.uniform(0.05, 0.13)) * h
            trees = np.maximum(trees, tall - np.abs(x - at) * 1.7)
            at += float(self.rng.uniform(1.5, 5.5))
        return np.clip(self.Y - (h - hills - trees) + 0.5, 0, 1)

    def update(self, dt: float) -> None:
        self._time += dt * self.settings["drift"]

    def render(self, canvas: Canvas) -> None:
        light = self._curtains()
        image = self._sky.copy()
        twinkle = 0.8 + 0.2 * np.sin(self._time * 2.1 + self._star_phase)
        glow_points(image, self._star_x, self._star_y, (self._star_level * twinkle)[:, None] * np.array((0.85, 0.92, 1.0)))
        image *= 1 - 0.55 * np.clip(light.max(axis=2, keepdims=True) / 255, 0, 1)
        image += light
        # Snow on the ground picks up a little of the color overhead.
        overhead = light[:int(self.height * 0.8)].mean(axis=0)
        ground = np.array((2, 4, 8), np.float32) + overhead * 0.055
        image += self._land[..., None] * (ground[None] - image)
        canvas.put(image)

    def _curtains(self) -> np.ndarray:
        h, t = self.height, self._time
        x = np.arange(self.width, dtype=np.float32) / h * 32    # same fold size on any panel
        total = np.zeros((h, self.width, 3), np.float32)
        for i in range(self.settings["curtains"]):
            row = 37.0 * i
            slide = t * (0.75 + 0.4 * i) * (1 if i % 2 else -1)

            # Where the curtain's lower hem hangs, and how folds bunch the light together.
            fold = sample(self._folds, row + t * 0.32, x * 1.4 + slide)
            wiggle = sample(self._folds, row + 60 + t * 0.55, x * 4.0 + slide * 1.6)
            hem = h * (0.60 + 0.07 * i + 0.24 * fold + 0.055 * wiggle)

            patches = np.clip(sample(self._glow, row + t * 0.42, x * 1.7 + slide) * 2.1 - 0.62, 0, 1)
            rays = 0.42 + 0.95 * sample(self._rays, row + t * 1.6, x * 3.4 + slide * 1.2) ** 1.5
            reach = h * (0.30 + 0.42 * sample(self._glow, row + 50 + t * 0.6, x * 2.2 - slide))

            above = hem[None] - self.Y
            falloff = np.where(above > 0, np.exp(-above / reach[None]), np.exp(above / (0.045 * h)))
            # Brightness also varies up the height, so curtains shimmer instead of fading evenly.
            shimmer = 0.62 + 0.76 * sample(self._texture, above * 0.6 - t * 2.6 + row, self.X * 0.5 + slide)
            strength = falloff * shimmer * (patches * rays)[None]
            color = lookup(self._palette, np.clip(above / (h * 0.62), 0, 1))
            total += color * (strength * (1.12 - 0.2 * i))[..., None]
        return total
