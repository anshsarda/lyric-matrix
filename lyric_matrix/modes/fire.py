"""Classic heat-diffusion fire, with embers and a wind that changes its mind."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import gradient, lookup
from ..draw import glow_points
from ..noise import fbm_texture, sample
from .base import Mode

STEP = 1 / 45       # the simulation runs at its own fixed rate, whatever the frame rate
HIDDEN_ROWS = 3     # fuel rows below the visible area


class Fire(Mode):
    name = "fire"
    defaults = {"intensity": 1.0, "wind": 1.0}

    def setup(self) -> None:
        self._time = float(self.rng.uniform(0, 100))
        self._pending = 0.0
        self._heat = np.zeros((self.height + HIDDEN_ROWS, self.width), np.float32)
        self._previous = self._heat.copy()
        self._fuel = fbm_texture(256, 256, 16, 32, self.rng, 2)
        self._palette = gradient([
            (0.00, (0, 0, 0)), (0.12, (24, 0, 0)), (0.30, (130, 8, 0)), (0.50, (228, 52, 0)),
            (0.70, (255, 130, 8)), (0.86, (255, 205, 60)), (1.00, (255, 248, 205)),
        ], 1024)
        # Taller panels need slower cooling for the flames to climb as far.
        self._cooling = 0.60 / self.height / self.settings["intensity"]
        self._embers = np.zeros((0, 5))      # x, y, vx, vy, life
        self._ember_debt = 0.0
        for _ in range(self.height * 2):     # start already burning
            self._step()

    def _wind(self) -> float:
        """Pixels of sideways drift per row climbed. Reverses over 20 to 30 seconds."""
        t = self._time
        return self.settings["wind"] * (0.34 * np.sin(t * 0.23) + 0.20 * np.sin(t * 0.61 + 1.0))

    def _step(self) -> None:
        self._time += STEP
        heat = self._heat
        self._previous = heat.copy()

        # Fuel flares and dies along the base instead of burning evenly.
        x = np.arange(self.width)
        flare = sample(self._fuel, self._time * 26, x * 1.05 + self._time * 3)
        slow = sample(self._fuel, 100 + self._time * 5, x * 0.33)
        base = np.clip((flare * 0.85 + slow * 0.75 - 0.36) * 1.75, 0, 1.12) * self.settings["intensity"] ** 0.3
        heat[-HIDDEN_ROWS:] = base * self.rng.uniform(0.86, 1.0, (HIDDEN_ROWS, self.width))

        # Heat rises one row, spreads to its neighbors, and leans with the wind.
        below = heat[1:]
        spread = 0.5 * below + 0.25 * np.roll(below, 1, axis=1) + 0.25 * np.roll(below, -1, axis=1)
        wind = self._wind() + self.rng.normal(0, 0.12)
        whole = int(np.floor(wind))
        part = wind - whole
        blown = (1 - part) * np.roll(spread, whole, axis=1) + part * np.roll(spread, whole + 1, axis=1)
        cooling = self._cooling * self.rng.uniform(0.0, 3.6, blown.shape)
        heat[:-1] = np.maximum(blown * 0.992 - cooling, 0)

    def update(self, dt: float) -> None:
        self._pending += dt
        while self._pending >= STEP:
            self._pending -= STEP
            self._step()
        self._move_embers(dt)

    def _move_embers(self, dt: float) -> None:
        self._ember_debt += dt * self.width / 26 * self.settings["intensity"]
        while self._ember_debt >= 1:
            self._ember_debt -= 1
            column = int(self.rng.integers(self.width))
            row = float(self.rng.uniform(0.55, 0.9)) * self.height
            if self._heat[int(row), column] > 0.35:
                ember = [column + 0.5, row, 0.0, -float(self.rng.uniform(0.35, 0.8)) * self.height, 1.0]
                self._embers = np.vstack([self._embers, ember])
        e = self._embers
        if len(e):
            gust = self._wind() * self.height * 0.9
            e[:, 2] += (gust - e[:, 2]) * dt * 2 + self.rng.normal(0, 14, len(e)) * dt ** 0.5
            e[:, 0] += e[:, 2] * dt
            e[:, 1] += e[:, 3] * dt
            e[:, 4] -= dt * 0.75
            self._embers = e[(e[:, 4] > 0) & (e[:, 1] > -1)]

    def render(self, canvas: Canvas) -> None:
        # Blend between simulation steps, so motion is smooth at any frame rate.
        t = self._pending / STEP
        heat = self._previous * (1 - t) + self._heat * t
        image = lookup(self._palette, heat[:self.height]).copy()
        if len(self._embers):
            life = self._embers[:, 4:5]
            glow_points(image, self._embers[:, 0], self._embers[:, 1], np.array((255, 150, 45)) * (0.35 + 0.65 * life))
        canvas.put(image)
