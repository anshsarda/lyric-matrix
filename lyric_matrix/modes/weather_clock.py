"""The time, in front of whatever the sky is doing outside."""
from __future__ import annotations

from datetime import datetime

import numpy as np

from ..canvas import Canvas
from ..color import gradient, lookup
from ..draw import disc, glow_points, paint, smoothstep
from ..fonts import load_font
from ..noise import fbm_texture, sample
from ..services.weather import Weather
from .base import Mode

DAY_SKIES = {
    "clear": ((20, 92, 190), (90, 165, 225)), "partly": ((26, 88, 170), (105, 160, 205)),
    "cloudy": ((48, 60, 78), (88, 98, 112)), "fog": ((70, 76, 84), (96, 100, 104)),
    "rain": ((18, 28, 46), (40, 56, 76)), "snow": ((46, 58, 82), (98, 112, 136)),
    "thunder": ((12, 12, 28), (36, 32, 58)),
}
NIGHT_SKIES = {
    "clear": ((2, 3, 20), (10, 16, 46)), "partly": ((3, 5, 22), (14, 20, 46)),
    "cloudy": ((8, 10, 18), (22, 25, 36)), "fog": ((16, 18, 24), (32, 34, 40)),
    "rain": ((4, 7, 18), (14, 20, 34)), "snow": ((10, 14, 28), (32, 40, 58)),
    "thunder": ((4, 3, 14), (18, 14, 34)),
}


class WeatherClock(Mode):
    name = "weather_clock"
    defaults = {"hour_format": 12, "force_condition": ""}

    def can_run(self) -> bool:
        return self._reading() is not None

    def _reading(self) -> Weather | None:
        forced = self.settings["force_condition"]
        if forced:
            hour = datetime.now().hour
            return Weather(64.0, forced, 7 <= hour < 19, 12.0)
        return self.services.weather.current() if self.services.weather else None

    def setup(self) -> None:
        self._time = 0.0
        self._weather = self._reading() or Weather(0.0, "cloudy", True, 0.0)
        self._digits = load_font("10x20")
        self._paint_sky()
        self._clouds = [fbm_texture(64, 128, 4, 5, self.rng, 3) for _ in range(2)]

        area = self.width * self.height
        count = int(area / 26)
        self._drops = self.rng.uniform((0, 0), (self.width, self.height), (count, 2))
        self._pace = self.rng.uniform(0.7, 1.25, count)
        self._sway = self.rng.uniform(0, 6.28, count)
        self._splashes = np.zeros((0, 3))       # x, age, size
        self._stars = self.rng.uniform((0, 0), (self.width, self.height), (int(area / 45), 2))
        self._star_phase = self.rng.uniform(0, 6.28, len(self._stars))
        self._flash = 0.0
        self._next_flash = float(self.rng.uniform(2, 5))

    def _paint_sky(self) -> None:
        skies = DAY_SKIES if self._weather.is_day else NIGHT_SKIES
        top, bottom = skies.get(self._weather.condition, skies["cloudy"])
        self._sky = lookup(gradient([(0.0, top), (1.0, bottom)]), self.Y / self.height)

    def update(self, dt: float) -> None:
        self._time += dt
        latest = self._reading()
        if latest and latest != self._weather:
            self._weather = latest
            self._paint_sky()
        condition = self._weather.condition
        if condition in ("rain", "thunder"):
            self._move_rain(dt)
        elif condition == "snow":
            self._move_snow(dt)
        if condition == "thunder":
            self._flash = max(self._flash - dt * 4, 0)
            self._next_flash -= dt
            if self._next_flash <= 0:
                self._flash = 1.0
                # Real lightning often flickers twice.
                self._next_flash = 0.16 if self.rng.random() < 0.45 else float(self.rng.uniform(3, 9))

    def _wind(self) -> float:
        """Sideways push, as a fraction of falling speed."""
        return float(np.clip(self._weather.wind_kmh / 70, 0.05, 0.6))

    def _move_rain(self, dt: float) -> None:
        fall = self.height * 1.9 * self._pace * dt
        self._drops[:, 1] += fall
        self._drops[:, 0] = (self._drops[:, 0] + fall * self._wind()) % self.width
        landed = self._drops[:, 1] > self.height - 1
        if landed.any():
            sizes = self.rng.uniform(1.2, 2.8, int(landed.sum()))
            fresh = np.column_stack([self._drops[landed, 0], np.zeros(len(sizes)), sizes])
            self._splashes = np.vstack([self._splashes, fresh])
            self._drops[landed, 1] = self.rng.uniform(-self.height * 0.4, 0, len(sizes))
            self._drops[landed, 0] = self.rng.uniform(0, self.width, len(sizes))
        self._splashes[:, 1] += dt * 3.6
        self._splashes = self._splashes[self._splashes[:, 1] < 1]

    def _move_snow(self, dt: float) -> None:
        self._drops[:, 1] = (self._drops[:, 1] + self.height * 0.16 * self._pace * dt) % self.height
        drift = np.sin(self._time * 0.9 + self._sway) * 2.6 + self._wind() * self.height * 0.12
        self._drops[:, 0] = (self._drops[:, 0] + drift * dt) % self.width

    # ---- drawing --------------------------------------------------------

    def render(self, canvas: Canvas) -> None:
        image = self._sky.copy()
        condition, is_day = self._weather.condition, self._weather.is_day
        if not is_day and condition in ("clear", "partly"):
            self._draw_night(image)
        elif is_day and condition in ("clear", "partly"):
            self._draw_sun(image)
        cover = {"partly": 0.50, "cloudy": 0.30, "fog": 0.18, "rain": 0.40, "thunder": 0.34, "snow": 0.42}
        if condition in cover:
            self._draw_clouds(image, cover[condition])
        if condition in ("rain", "thunder"):
            self._draw_rain(image)
        elif condition == "snow":
            self._draw_snow(image)
        if self._flash > 0:
            image += self._flash ** 2 * np.array((120, 120, 170), np.float32)
        self._draw_time(canvas, image)

    def _draw_sun(self, image: np.ndarray) -> None:
        x, y, r = self.width * 0.88, self.height * 0.18, self.height * 0.17
        dx, dy = self.X - x, self.Y - y
        distance = np.hypot(dx, dy)
        angle = np.arctan2(dy, dx)
        rays = (0.5 + 0.5 * np.cos(angle * 10 + self._time * 0.5)) * (0.6 + 0.4 * np.cos(angle * 6 - self._time * 0.33))
        reach = np.exp(-np.maximum(distance - r, 0) / (self.height * 0.42))
        image += (reach * (0.22 + 0.78 * rays))[..., None] * np.array((205, 140, 40), np.float32)
        paint(image, np.clip(r + 0.5 - distance, 0, 1), (255, 222, 90))

    def _draw_night(self, image: np.ndarray) -> None:
        level = 55 + 75 * (0.5 + 0.5 * np.sin(self._time * 1.3 + self._star_phase)) ** 2
        glow_points(image, self._stars[:, 0], self._stars[:, 1], level[:, None] * np.ones(3))
        x, y, r = self.width * 0.89, self.height * 0.22, self.height * 0.17
        halo = np.exp(-np.hypot(self.X - x, self.Y - y) / (self.height * 0.3))
        image += halo[..., None] * np.array((40, 44, 66), np.float32)
        crescent = disc(self.X, self.Y, x, y, r) * (1 - disc(self.X, self.Y, x - r * 0.55, y - r * 0.25, r * 0.95))
        paint(image, crescent, (240, 236, 212))

    def _draw_clouds(self, image: np.ndarray, threshold: float) -> None:
        t = self._time
        scale = 32 / self.height
        far = sample(self._clouds[0], self.Y * scale * 1.1, self.X * scale * 0.8 - t * 1.2)
        near = sample(self._clouds[1], self.Y * scale * 1.5 + 9, self.X * scale * 1.05 - t * 2.6)
        day = self._weather.is_day
        fog = self._weather.condition == "fog"
        top_heavy = 1.0 if fog else 1 - 0.6 * smoothstep(0.25, 1.0, self.Y / self.height)
        for density, shade in ((far, 0.68), (near, 1.0)):
            amount = smoothstep(threshold, threshold + 0.34, density) * top_heavy
            color = np.array((205, 212, 224) if day else (52, 58, 78), np.float32) * shade
            if self._weather.condition in ("rain", "thunder"):
                color *= 0.42 if day else 0.6
            # Undersides are darker.
            paint(image, amount * 0.8, color * (0.72 + 0.5 * density[..., None]))

    def _draw_rain(self, image: np.ndarray) -> None:
        steps = np.arange(4)
        for step in steps:
            x = self._drops[:, 0] - step * self._wind()
            y = self._drops[:, 1] - step
            glow_points(image, x, y, np.array((95, 135, 185)) * (0.95 - 0.23 * step))
        if len(self._splashes):
            x, age, size = self._splashes.T
            ground = self.height - 0.8
            lift = np.sin(age * np.pi) * size * 0.9
            for side in (-1, 1):
                glow_points(image, x + side * age * size, ground - lift, ((1 - age) * 150)[:, None] * np.array((0.7, 0.9, 1.1)))
        image[-1] += np.array((14, 22, 34), np.float32)

    def _draw_snow(self, image: np.ndarray) -> None:
        near = self._pace > 0.98
        glow_points(image, self._drops[~near, 0], self._drops[~near, 1], np.array((95, 105, 125)))
        glow_points(image, self._drops[near, 0], self._drops[near, 1], np.array((225, 232, 250)))
        # A soft drift settled along the bottom.
        bank = self.height - 1.6 - np.sin(self.X * 0.12) * 0.7 - np.sin(self.X * 0.31 + 1) * 0.4
        paint(image, np.clip(self.Y - bank + 0.5, 0, 1), (190, 200, 222))

    def _draw_time(self, canvas: Canvas, image: np.ndarray) -> None:
        now = datetime.now()
        hour = now.strftime("%H") if self.settings["hour_format"] == 24 else str(int(now.strftime("%I")))
        digits = self._time_mask(hour, now.strftime("%M"), colon=now.microsecond < 500_000)
        degrees = f"{round(self._weather.temperature)}\u00b0"

        layer = np.zeros((self.height, self.width), bool)
        small = self.main_font
        if self.width >= 96:
            gap = 6
            detail_w = max(small.width(degrees), small.width(now.strftime("%a %d")))
            left = (self.width - digits.shape[1] - gap - detail_w) // 2
            top = (self.height - digits.shape[0]) // 2
            self._stamp(layer, digits, left, top)
            x = left + digits.shape[1] + gap
            block = small.height * 2 + 1
            self._stamp(layer, small.render(degrees), x, (self.height - block) // 2)
            self._stamp(layer, small.render(now.strftime("%a %d")), x, (self.height - block) // 2 + small.height + 1)
        else:
            tall = self.height >= 48
            detail = small.render(f"{now.strftime('%a')} {degrees}") if tall else self.small_font.render(degrees)
            block = digits.shape[0] + detail.shape[0] + 1
            top = max((self.height - block) // 2, 0)
            self._stamp(layer, digits, (self.width - digits.shape[1]) // 2, top)
            self._stamp(layer, detail, (self.width - detail.shape[1]) // 2, top + digits.shape[0] + 1)

        # Darken the sky around the characters so they read against anything.
        halo = layer.copy()
        for shift in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            halo |= np.roll(layer, shift, axis=(0, 1))
        image = np.clip(image, 0, 255)
        image[halo] *= 0.22
        warm = np.array((255, 252, 240) if self._weather.is_day else (228, 226, 255), np.float32)
        image[layer] = warm
        canvas.put(image)

    def _time_mask(self, hour: str, minute: str, colon: bool) -> np.ndarray:
        """H:MM with a narrow colon, cropped to the ink."""
        font = self._digits
        ink = font.render("0123456789").any(axis=1)
        first, last = np.flatnonzero(ink)[[0, -1]]
        h = last - first + 1
        dots = np.zeros((h, 4), bool)
        if colon:
            for y in (h // 3 - 1, 2 * h // 3):
                dots[y:y + 2, 1:3] = True
        return np.hstack([font.render(hour)[first:last + 1], dots, font.render(minute)[first:last + 1]])

    @staticmethod
    def _stamp(layer: np.ndarray, mask: np.ndarray, x: int, y: int) -> None:
        region = layer[max(y, 0):y + mask.shape[0], max(x, 0):x + mask.shape[1]]
        region |= mask[:region.shape[0], :region.shape[1]]
