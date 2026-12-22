"""Flying through stars, banking now and then, sometimes past a nebula."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..draw import glow_points, smoothstep
from ..noise import fbm_texture, sample
from .base import Mode

FAR, NEAR = 1.0, 0.04
TINTS = np.array([(255, 255, 255), (190, 212, 255), (255, 226, 190), (165, 190, 255), (255, 200, 165)], np.float32)
NEBULAE = [((150, 30, 130), (30, 60, 170)), ((20, 130, 130), (60, 30, 140)), ((170, 60, 30), (110, 20, 100))]
STREAK_SAMPLES = 7


class Starfield(Mode):
    name = "starfield"
    defaults = {"stars": 0, "speed": 1.0, "nebula_every_seconds": 45}

    def setup(self) -> None:
        self._time = 0.0
        count = self.settings["stars"] or int(self.width * self.height / 18)
        # On a wide panel, don't waste stars above and below what it can show.
        self._span = np.array([1.0, min(1.0, 1.7 * self.height / self.width)])
        self._xy = self.rng.uniform(-1, 1, (count, 2)) * self._span
        self._z = self.rng.uniform(NEAR, FAR, count)
        self._tint = TINTS[self.rng.integers(len(TINTS), size=count)]
        self._size = self.rng.uniform(0.45, 1.0, count) ** 1.6
        self._bank = 0.0            # -1 is hard left, 1 is hard right
        self._bank_target = 0.0
        self._bank_timer = float(self.rng.uniform(5, 9))
        self._roll = 0.0
        self._speed = 0.2
        self._clouds = [fbm_texture(64, 128, 3, 4, self.rng, 3) for _ in range(2)]
        self._nebula_age = -float(self.rng.uniform(8, 20))
        self._nebula_colors = NEBULAE[0]

    def update(self, dt: float) -> None:
        self._time += dt
        self._bank_timer -= dt
        if self._bank_timer <= 0:
            straight = self._bank_target != 0
            self._bank_target = 0.0 if straight else float(self.rng.choice([-1, 1]) * self.rng.uniform(0.6, 1))
            self._bank_timer = float(self.rng.uniform(6, 12) if straight else self.rng.uniform(4, 7))
        self._bank += (self._bank_target - self._bank) * min(dt * 0.65, 1)
        self._roll += self._bank * 0.16 * dt

        # Cruise, with an occasional surge.
        surge = max(np.sin(self._time * 0.19), 0) ** 6
        self._speed = (0.17 + 0.40 * surge) * self.settings["speed"]
        self._z -= self._speed * dt
        self._xy[:, 0] -= self._bank * 0.12 * dt
        self._respawn()

        self._nebula_age += dt
        if self._nebula_age > 22:
            self._nebula_age = -float(self.settings["nebula_every_seconds"] * self.rng.uniform(0.6, 1.3))
            self._nebula_colors = NEBULAE[int(self.rng.integers(len(NEBULAE)))]

    def _respawn(self) -> None:
        """Stars that pass us, or drift far off to one side, restart in the distance."""
        gone = (self._z < NEAR) | (np.abs(self._xy[:, 0]) > 1.4)
        count = int(gone.sum())
        if count:
            self._xy[gone] = self.rng.uniform(-1, 1, (count, 2)) * self._span
            self._z[gone] = self.rng.uniform(0.85, FAR, count)

    def render(self, canvas: Canvas) -> None:
        image = self._nebula()
        now_x, now_y = self._project(self._z)
        # Light smears from where the star was a moment ago to where it is.
        then_x, then_y = self._project(self._z + self._speed * 0.085)
        blend = np.linspace(0, 1, STREAK_SAMPLES)[:, None]
        x = (then_x + (now_x - then_x) * blend).ravel()
        y = (then_y + (now_y - then_y) * blend).ravel()

        closeness = np.clip((FAR - self._z) / (FAR - NEAR), 0, 1)
        fade_in = np.clip((FAR - self._z) * 12, 0, 1)
        streak = np.hypot(now_x - then_x, now_y - then_y)
        # A long streak spreads the same light over more pixels, but keep fast stars punchy.
        level = self._size * fade_in * (0.50 + 2.2 * closeness ** 1.3) / (1 + streak * 0.08)
        tail = 0.12 + 0.88 * blend ** 2
        color = (self._tint * level[:, None])[None] * tail[..., None] * self._spread(streak)
        glow_points(image, x, y, color.reshape(-1, 3))
        canvas.put(image)

    @staticmethod
    def _spread(streak: np.ndarray) -> np.ndarray:
        """Share light among the samples of a streak: more overlap on short ones."""
        overlap = np.clip(STREAK_SAMPLES / np.maximum(streak, 1), 1, STREAK_SAMPLES)
        return (2.1 / overlap)[None, :, None]

    def _project(self, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Perspective, with the vanishing point sliding as we bank."""
        cos, sin = np.cos(self._roll), np.sin(self._roll)
        x = self._xy[:, 0] * cos - self._xy[:, 1] * sin
        y = self._xy[:, 0] * sin + self._xy[:, 1] * cos
        zoom = max(self.width, self.height) * 0.30
        center_x = self.width * (0.5 + 0.24 * self._bank)
        center_y = self.height * (0.5 + 0.06 * np.sin(self._time * 0.23))
        return center_x + x / z * zoom, center_y + y / z * zoom

    def _nebula(self) -> np.ndarray:
        image = np.zeros((self.height, self.width, 3), np.float32)
        if self._nebula_age <= 0:
            return image
        strength = smoothstep(0, 7, self._nebula_age) * (1 - smoothstep(14, 22, self._nebula_age))
        scale = 0.42 * 64 / self.height
        shift = self._time * 1.1 + self._bank * 6
        for cloud, color, pace in zip(self._clouds, self._nebula_colors, (1.0, 0.6)):
            density = sample(cloud, self.Y * scale + self._time * 0.25, self.X * scale + shift * pace)
            image += (np.clip(density - 0.36, 0, 1) ** 1.4 * 1.7 * strength)[..., None] * np.array(color, np.float32)
        return image
