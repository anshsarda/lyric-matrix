"""A shark patrolling a sunlit sea, turning at each end."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import gradient, lookup
from ..draw import glow_points, paint, smoothstep
from .base import Mode

# The silhouette, nose (0) to tail tip (1), as heights above and below the
# spine in fractions of body length.
TOP = np.array([
    (0.00, 0.000), (0.03, 0.022), (0.12, 0.058), (0.25, 0.085), (0.355, 0.095),
    (0.40, 0.155), (0.455, 0.225), (0.475, 0.215), (0.495, 0.088),            # dorsal fin
    (0.60, 0.068), (0.70, 0.045), (0.725, 0.062), (0.745, 0.036), (0.85, 0.022),
    (0.885, 0.040), (0.95, 0.150), (1.00, 0.215),                             # upper tail
])
BOTTOM = np.array([
    (0.00, 0.000), (0.04, 0.020), (0.14, 0.050), (0.30, 0.075), (0.45, 0.075),
    (0.60, 0.052), (0.66, 0.040), (0.69, 0.056), (0.71, 0.032), (0.85, 0.018),
    (0.885, 0.030), (0.925, 0.105), (0.945, 0.060), (0.965, -0.060), (1.00, -0.190),  # lower tail
])


class Shark(Mode):
    name = "shark"
    defaults = {"speed": 1.0}

    def setup(self) -> None:
        self._time = float(self.rng.uniform(0, 100))
        self._length = min(self.width * (0.62 if self.wide else 0.75), self.height * 1.75)
        self._x = self.width * 0.5             # middle of the body
        self._heading = 1.0                    # 1 swims right, -1 left, between is mid-turn
        self._target = 1.0
        self._swim = 0.0                       # phase of the tail beat
        depth = (self.Y / self.height).astype(np.float32)
        self._depth = depth
        self._water = lookup(gradient([
            (0.0, (38, 150, 178)), (0.25, (12, 92, 140)), (0.6, (5, 40, 92)), (1.0, (2, 10, 38)),
        ]), depth)
        self._make_particles()

    def _make_particles(self) -> None:
        """Three depth layers. Nearer specks are brighter and drift faster."""
        self._layers = []
        area = self.width * self.height
        for share, speed, brightness in ((0.011, 1.2, 26), (0.006, 2.8, 52), (0.0025, 6.0, 95)):
            count = max(3, int(area * share))
            position = self.rng.uniform((0, 0), (self.width, self.height), (count, 2))
            self._layers.append((position, speed, brightness, self.rng.uniform(0, 6.28, count)))

    def update(self, dt: float) -> None:
        self._time += dt
        margin = self._length * 0.45
        if self._x > self.width - margin:
            self._target = -1.0
        elif self._x < margin:
            self._target = 1.0
        # A turn takes about a second and a half. The body foreshortens through it.
        self._heading += np.clip(self._target - self._heading, -1.35 * dt, 1.35 * dt)
        turning = 1 - abs(self._heading)
        speed = self.settings["speed"] * self.height * 0.30
        self._x += self._heading * speed * dt
        self._swim += dt * (5.2 + 4.0 * turning) * self.settings["speed"]

        for position, layer_speed, _, phase in self._layers:
            position[:, 0] -= (0.6 + self._heading * 0.8) * layer_speed * dt
            position[:, 1] += np.sin(self._time * 0.7 + phase) * 0.6 * dt
            position[:, 0] %= self.width
            position[:, 1] %= self.height

    def render(self, canvas: Canvas) -> None:
        light = self._caustics()
        image = self._water + light[..., None] * np.array((70, 125, 120), np.float32)
        self._draw_particles(image, self._layers[:2])
        self._draw_shark(image, light)
        self._draw_particles(image, self._layers[2:])
        canvas.put(image)

    def _caustics(self) -> np.ndarray:
        """Slanted bands of sunlight that shift and fade with depth."""
        t = self._time
        x = self.X + self.Y * 0.55
        k = 2 * np.pi / max(self.height, 32)
        bands = (np.sin(x * k * 1.3 + t * 0.35) + np.sin(x * k * 2.1 - t * 0.5 + 1.3)
                 + np.sin(x * k * 3.4 + t * 0.8 + np.sin(t * 0.3) * 2))
        rays = np.clip(bands / 3 + 0.12, 0, 1) ** 1.6 * (1 - self._depth) ** 1.1
        # Thin bright ripples right at the surface.
        surface_y = 0.9 + np.sin(self.X * k * 3 + t * 1.7) * 0.6 + np.sin(self.X * k * 5.3 - t * 1.1) * 0.4
        return rays + 0.75 * np.clip(1.4 - np.abs(self.Y - surface_y), 0, 1)

    def _draw_particles(self, image: np.ndarray, layers) -> None:
        for position, _, brightness, _ in layers:
            glow_points(image, position[:, 0], position[:, 1], np.array((0.6, 0.9, 1.0)) * brightness)

    def _draw_shark(self, image: np.ndarray, light: np.ndarray) -> None:
        facing = 1.0 if self._heading >= 0 else -1.0
        stretch = 0.20 + 0.80 * smoothstep(0, 0.9, abs(self._heading))
        length = self._length * stretch
        size = self._length

        # u runs along the body for every pixel column, 0 at the nose.
        x = np.arange(self.width) + 0.5
        u = 0.5 - facing * (x - self._x) / length
        inside = (u >= -0.02) & (u <= 1.0)

        # The body wave grows toward the tail, like a real carangiform swimmer.
        cruise = self.height * 0.53 + np.sin(self._time * 0.45) * self.height * 0.07
        wave = np.sin(u * 5.5 - self._swim) * (0.006 + 0.045 * np.clip(u, 0, 1) ** 2) * size
        spine = cruise + wave

        top = spine - np.interp(u, TOP[:, 0], TOP[:, 1]) * size
        bottom = spine + np.interp(u, BOTTOM[:, 0], BOTTOM[:, 1]) * size
        cover = np.clip(self.Y - top + 0.5, 0, 1) * np.clip(bottom - self.Y + 0.5, 0, 1) * inside
        cover = np.maximum(cover, self._pectoral_fin(u, spine, size) * inside)

        # Countershading: slate back, pale belly, plus whatever light falls on it.
        height = np.clip((self.Y - spine) / (0.075 * size), -1.5, 1.2)
        belly = smoothstep(0.05, 0.75, height) * (u > 0.03) * (u < 0.66)
        back = np.array((24, 38, 52), np.float32)
        colors = back + belly[..., None] * (np.array((150, 172, 180), np.float32) - back)
        rim = np.clip(1.6 - (self.Y - top), 0, 1)     # sunlight along the top edge
        colors += (light * (0.55 + 0.45 * rim) * 0.75 + rim * 0.12)[..., None] * np.array((95, 150, 160), np.float32)
        paint(image, cover, colors)
        self._draw_face(image, spine, facing, length, size, stretch)

    def _pectoral_fin(self, u: np.ndarray, spine: np.ndarray, size: float) -> np.ndarray:
        """A swept-back fin under the chest that dips with the swimming rhythm."""
        reach = (0.17 + 0.015 * np.sin(self._swim * 0.5)) * size
        down = (self.Y - spine) / reach
        leading = 0.30 + down * 0.15
        trailing = 0.41 + down * 0.055
        columns = np.clip((u - leading) * size + 0.5, 0, 1) * np.clip((trailing - u) * size + 0.5, 0, 1)
        return columns * (down > 0.1) * np.clip((1 - down) * reach + 0.5, 0, 1)

    def _draw_face(self, image: np.ndarray, spine: np.ndarray, facing: float, length: float,
                   size: float, stretch: float) -> None:
        if stretch < 0.55:
            return

        def pixel(u: float, lift: float) -> tuple[int, int]:
            column = int(self._x + facing * (0.5 - u) * length)
            return int(spine[np.clip(column, 0, self.width - 1)] - lift * size), column

        marks = [(0.095, 0.022, (225, 240, 240), 0.9)]                         # eye
        marks += [(g, lift, (8, 14, 22), 0.55) for g in (0.235, 0.265) for lift in (0.0, 0.02)]   # gills
        for u, lift, color, strength in marks:
            row, column = pixel(u, lift)
            if 0 <= row < self.height and 0 <= column < self.width:
                image[row, column] += (np.array(color, np.float32) - image[row, column]) * strength
