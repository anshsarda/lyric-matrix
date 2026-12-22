"""Jupiter, texture-mapped, with bands that slide past each other and its four big moons."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..draw import glow_points, smoothstep
from ..noise import fbm_texture
from .base import Mode

TEXTURE_W, TEXTURE_H = 512, 128
SPOT_LATITUDE = -22.0

# Belt and zone colors by latitude in degrees, south to north.
BANDS = [
    (-90, (92, 88, 96)), (-62, (122, 110, 104)), (-52, (186, 164, 140)), (-44, (142, 104, 78)),
    (-37, (222, 200, 168)), (-30, (232, 214, 184)), (-19, (168, 92, 54)), (-10, (150, 76, 42)),
    (-6, (236, 218, 184)), (0, (248, 234, 206)), (6, (238, 216, 176)), (9, (158, 78, 38)),
    (16, (176, 96, 52)), (20, (232, 208, 168)), (27, (238, 220, 188)), (32, (176, 130, 94)),
    (38, (216, 192, 158)), (48, (150, 124, 108)), (62, (120, 110, 110)), (90, (88, 88, 100)),
]

# name, distance in planet radii, relative speed, color, starting angle
MOONS = [
    ("Io", 1.55, 1.00, (255, 225, 130), 0.6), ("Europa", 2.15, 0.62, (225, 225, 235), 2.6),
    ("Ganymede", 2.9, 0.40, (190, 175, 160), 4.0), ("Callisto", 3.8, 0.24, (140, 130, 130), 5.4),
]


class Jupiter(Mode):
    name = "jupiter"
    defaults = {"rotation_seconds": 40, "tilt_degrees": 8}

    def setup(self) -> None:
        self._time = 0.0
        self._radius = self.height * 0.475
        self._cx, self._cy = self.width / 2, self.height / 2
        # Samples per pixel along each axis. Small planets need more to look smooth.
        self._n = 3 if self.height < 48 else 2
        self._texture = self._paint_texture().reshape(-1, 3)
        self._map_sphere()

        # Each latitude has its own wind. Around the spot the wind is constant, so
        # the bands beside it do not tear.
        latitude = np.linspace(-90, 90, TEXTURE_H)
        wind = 0.055 * np.sin(np.radians(latitude * 9)) + 0.05 * np.exp(-(latitude / 9) ** 2)
        calm = np.exp(-((latitude - SPOT_LATITUDE) / 13) ** 4)
        self._wind = (wind * (1 - calm)).astype(np.float32)

        count = int(self.width * self.height / 70)
        self._stars_x = self.rng.uniform(0, self.width, count)
        self._stars_y = self.rng.uniform(0, self.height, count)
        self._stars_level = self.rng.uniform(15, 105, count)
        self._stars_phase = self.rng.uniform(0, 6.28, count)

    def _paint_texture(self) -> np.ndarray:
        """Unrolled cloud tops: latitude down, longitude across."""
        latitude = np.linspace(-90, 90, TEXTURE_H)[:, None]
        swirl = fbm_texture(TEXTURE_H, TEXTURE_W, 10, 10, self.rng, octaves=3) - 0.5
        streaks = fbm_texture(TEXTURE_H, TEXTURE_W, 32, 6, self.rng, octaves=2) - 0.5

        # Turbulence pushes the band edges north and south.
        wobbled = latitude + swirl * 13 + streaks * 4
        stops = np.array([b[0] for b in BANDS], float)
        colors = np.array([b[1] for b in BANDS], np.float32)
        texture = np.stack([np.interp(wobbled, stops, colors[:, c]) for c in range(3)], axis=2)
        texture *= (1 + streaks * 0.42)[..., None]

        # Blue-gray plumes hanging off the northern belt.
        longitude = np.arange(TEXTURE_W) * 360 / TEXTURE_W
        plume = np.clip(np.sin(np.radians(longitude * 9) + latitude * 0.25), 0, 1) ** 4
        plume = plume * np.exp(-((latitude - 5.5) / 2.8) ** 2) * 0.55
        texture += plume[..., None] * (np.array((95, 105, 130)) - texture)
        return texture.astype(np.float32)

    def _map_sphere(self) -> None:
        """Work out which latitude and longitude every screen sample looks at."""
        n = self._n
        x = (np.arange(self.width * n) + 0.5) / n
        y = (np.arange(self.height * n) + 0.5) / n
        gx, gy = np.meshgrid((x - self._cx) / self._radius, (y - self._cy) / self._radius)
        # Jupiter spins so fast it bulges: about 6% wider than tall.
        gy = gy / 0.95
        tilt = np.radians(self.settings["tilt_degrees"])
        px, py = gx * np.cos(tilt) + gy * np.sin(tilt), -gx * np.sin(tilt) + gy * np.cos(tilt)
        inside = px ** 2 + py ** 2 <= 1
        pz = np.sqrt(np.clip(1 - px ** 2 - py ** 2, 0, 1))

        self._inside = np.flatnonzero(inside)
        self._latitude = np.degrees(np.arcsin(np.clip(-py[inside], -1, 1)))
        self._longitude = np.degrees(np.arctan2(px[inside], pz[inside]))
        self._row = np.rint((self._latitude + 90) / 180 * (TEXTURE_H - 1)).astype(np.intp)
        self._longitude = self._longitude.astype(np.float32)
        self._near_spot = np.flatnonzero(np.abs(self._latitude - SPOT_LATITUDE) < 17)
        self._spot_latitude = ((self._latitude[self._near_spot] - SPOT_LATITUDE) / 9.0).astype(np.float32)

        # Light comes from the left and a little in front, so the right limb falls into shadow.
        sun = np.array([-0.72, -0.16, 0.67])
        facing = gx[inside] * sun[0] + gy[inside] * sun[1] + pz[inside] * sun[2]
        lit = smoothstep(-0.08, 0.62, facing)
        limb = 0.45 + 0.55 * pz[inside] ** 0.55     # edges of a gas giant look darker
        self._light = (0.012 + lit * limb).astype(np.float32)

        cover = inside.reshape(self.height, n, self.width, n).mean(axis=(1, 3))
        self._cover = cover[..., None].astype(np.float32)

    def update(self, dt: float) -> None:
        self._time += dt

    def render(self, canvas: Canvas) -> None:
        image = np.zeros((self.height, self.width, 3), np.float32)
        twinkle = 0.75 + 0.25 * np.sin(self._time * 1.4 + self._stars_phase)
        glow_points(image, self._stars_x, self._stars_y, (self._stars_level * twinkle)[:, None] * np.array((0.9, 0.95, 1.1)))
        moons = [self._moon_position(m) for m in MOONS]
        self._draw_moons(image, moons, in_front=False)
        image = image * (1 - self._cover) + self._planet(moons)
        self._draw_moons(image, moons, in_front=True)
        canvas.put(image * 1.05)

    def _planet(self, moons) -> np.ndarray:
        turn = self._time * 360 / self.settings["rotation_seconds"]
        longitude = self._longitude - turn

        # Wind shifts each row by its own growing amount. sin() brings it back
        # after a few minutes, so the bands never smear into noise.
        drift = (self._wind * np.float32(np.sin(self._time / 90) * 90 * 8))[self._row]
        column = ((longitude + drift) * (TEXTURE_W / 360)).astype(np.intp) % TEXTURE_W
        colors = np.take(self._texture, self._row * TEXTURE_W + column, axis=0)
        self._add_red_spot(colors, longitude)
        light = self._light * self._moon_shadows(moons)
        colors *= light[:, None]

        n = self._n
        full = np.zeros((self.height * n * self.width * n, 3), np.float32)
        full[self._inside] = colors
        return full.reshape(self.height, n, self.width, n, 3).mean(axis=(1, 3))

    def _add_red_spot(self, colors: np.ndarray, longitude: np.ndarray) -> None:
        east = (longitude[self._near_spot] + 40 + 180) % 360 - 180
        distance = np.hypot(east / 15.5, self._spot_latitude)
        near = colors[self._near_spot]
        hollow = np.exp(-((distance - 1.28) / 0.26) ** 2) * 0.75     # the pale moat around it
        near += hollow[:, None] * (np.array((246, 230, 202), np.float32) - near)
        spot = 1 - smoothstep(0.82, 1.12, distance)
        core = 1 - smoothstep(0.0, 0.8, distance)
        red = np.array((214, 78, 40), np.float32) + core[:, None] * np.array((-26, -30, -14), np.float32)
        near += spot[:, None] * (red - near)
        colors[self._near_spot] = near

    # ---- moons ----------------------------------------------------------

    def _moon_position(self, moon) -> tuple[float, float, float]:
        """Screen x and y, and depth (positive is nearer than the planet)."""
        _, distance, speed, _, start = moon
        # Squeeze the orbits on narrow panels so that every moon stays visible.
        reach = min(distance, distance * (self.width / 2 - 2) / (MOONS[-1][1] * self._radius))
        reach = max(reach, 1.15) * self._radius
        angle = start + self._time * speed * 0.28
        x = np.cos(angle) * reach
        depth = np.sin(angle)
        return self._cx + x, self._cy + x * 0.12 + depth * self._radius * 0.10, depth

    def _draw_moons(self, image: np.ndarray, positions, in_front: bool) -> None:
        for (_, _, _, color, _), (x, y, depth) in zip(MOONS, positions):
            if (depth > 0) == in_front:
                glow_points(image, np.array([x]), np.array([y]), np.array(color, np.float32) * 1.15)

    def _moon_shadows(self, positions) -> np.ndarray:
        """A small dark dot on the clouds trailing each moon that crosses in front."""
        shade = np.ones(len(self._inside), np.float32)
        n = self._n
        row, column = np.divmod(self._inside, self.width * n)
        for x, y, depth in positions:
            if depth > 0 and abs(x - self._cx) < self._radius * 1.3:
                away = np.hypot((column + 0.5) / n - x - 2.2, (row + 0.5) / n - y - 0.6)
                shade *= 0.25 + 0.75 * smoothstep(0.5, 1.4, away)
        return shade
