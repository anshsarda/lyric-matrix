"""Koi from above, gliding in lazy arcs under rippling water."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..draw import paint, smoothstep
from ..noise import fbm_texture, sample
from .base import Mode

SPINE = 6         # control points that each follow the one ahead
BODY = 15         # points along the smooth curve drawn through them

WHITE, ORANGE, RED, GOLD, INK = (236, 232, 218), (255, 104, 12), (226, 34, 14), (255, 178, 34), (66, 72, 98)
# Each pattern is a color per stretch of body, head to tail.
PATTERNS = [
    [WHITE, RED, RED, WHITE, ORANGE, WHITE],            # kohaku
    [ORANGE] * 6,                                       # plain orange
    [WHITE, WHITE, INK, ORANGE, INK, WHITE],            # sanke
    [GOLD] * 6,                                         # ogon
    [RED, WHITE, WHITE, WHITE, WHITE, WHITE],           # tancho: one red mark on the head
    [INK, ORANGE, INK, ORANGE, INK, INK],               # showa
]


def _spline_weights(controls: int, samples: int) -> np.ndarray:
    """Catmull-Rom weights, so a whole curve is one matrix product."""
    weights = np.zeros((samples, controls), np.float32)
    for row, at in enumerate(np.linspace(0, controls - 1, samples)):
        i = min(int(at), controls - 2)
        t = at - i
        basis = 0.5 * np.array([-t + 2 * t**2 - t**3, 2 - 5 * t**2 + 3 * t**3, t + 4 * t**2 - 3 * t**3, -t**2 + t**3])
        for offset, weight in zip(range(-1, 3), basis):
            weights[row, np.clip(i + offset, 0, controls - 1)] += weight
    return weights


def _taper(X, Y, a: np.ndarray, b: np.ndarray, start: float, end: float) -> np.ndarray:
    """Coverage of a capsule whose radius changes from one end to the other."""
    d = b - a
    t = np.clip(((X - a[0]) * d[0] + (Y - a[1]) * d[1]) / max(d @ d, 1e-6), 0, 1)
    distance = np.hypot(X - a[0] - t * d[0], Y - a[1] - t * d[1])
    return np.clip(start + (end - start) * t + 0.4 - distance, 0, 1)


class Fish:
    def __init__(self, rng: np.random.Generator, width: int, height: int, length: float, pattern: list):
        self.length = length
        self.head = rng.uniform((0.1 * width, 0.15 * height), (0.9 * width, 0.85 * height))
        self.heading = float(rng.uniform(0, 2 * np.pi))
        self.speed = length * float(rng.uniform(0.26, 0.42))
        self.turn_rate = float(rng.uniform(0.10, 0.19))
        self.turn_phase = float(rng.uniform(0, 2 * np.pi))
        self.beat = float(rng.uniform(0, 2 * np.pi))
        self.rise_timer = float(rng.uniform(4, 14))
        back = -np.array([np.cos(self.heading), np.sin(self.heading)])
        self.spine = self.head + back * np.linspace(0, length, SPINE)[:, None]
        stops = np.linspace(0, 1, len(pattern))
        along = np.linspace(0, 1, BODY)
        nearest = np.abs(along[:, None] - stops).argmin(axis=1)
        self.colors = np.array(pattern, np.float32)[nearest]


class KoiPond(Mode):
    name = "koi_pond"
    defaults = {"fish": 0}

    def setup(self) -> None:
        self._time = float(self.rng.uniform(0, 60))
        area = self.width * self.height
        count = self.settings["fish"] or int(np.clip(round(area / 700), 3, 7))
        length = float(np.clip(np.sqrt(area) * 0.32, 13, 30))
        patterns = self.rng.permutation(len(PATTERNS))
        self._fish = [Fish(self.rng, self.width, self.height, length * self.rng.uniform(0.8, 1.15),
                           PATTERNS[patterns[i % len(PATTERNS)]]) for i in range(count)]
        self._weights = _spline_weights(SPINE, BODY)
        along = np.linspace(0, 1, BODY)
        # Blunt head, widest a third of the way back, thin at the tail.
        self._profile = np.interp(along, [0, 0.08, 0.32, 0.65, 0.9, 1], [0.055, 0.088, 0.112, 0.072, 0.028, 0.02])

        self._ripples: list[list[float]] = []   # x, y, age, strength
        self._noise = [fbm_texture(64, 64, 4, 4, self.rng, 2) for _ in range(2)]
        bed = sample(self._noise[0], self.Y * 0.9, self.X * 0.9)[..., None]
        self._bed = np.array((3, 34, 42), np.float32) + bed * np.array((6, 34, 30), np.float32)
        self._pad: dict | None = None
        self._next_pad = float(self.rng.uniform(4, 12))

    def update(self, dt: float) -> None:
        self._time += dt
        for fish in self._fish:
            self._swim(fish, dt)
        for ripple in self._ripples:
            ripple[2] += dt
        self._ripples = [r for r in self._ripples if r[2] < 3.6]
        self._drift_pad(dt)

    def _swim(self, fish: Fish, dt: float) -> None:
        # Slow swings of the rudder, plus a pull back toward the pond when near an edge.
        turn = fish.turn_rate * (0.45 + np.sin(self._time * 0.21 + fish.turn_phase)) * 2.2
        middle = np.array([self.width, self.height]) / 2
        offset = (fish.head - middle) / middle
        outside = max(np.abs(offset).max() - 0.72, 0)
        if outside > 0:
            home = np.arctan2(*(middle - fish.head)[::-1])
            error = (home - fish.heading + np.pi) % (2 * np.pi) - np.pi
            turn += np.clip(error, -1.2, 1.2) * min(outside * 4, 1.6)
        fish.heading += turn * dt
        fish.beat += dt * 4.4

        sway = np.sin(fish.beat) * 0.16
        direction = np.array([np.cos(fish.heading + sway), np.sin(fish.heading + sway)])
        fish.head = fish.head + direction * fish.speed * dt

        # Each point is dragged along behind the one before it, which bends the body through turns.
        fish.spine[0] = fish.head
        link = fish.length / (SPINE - 1)
        for i in range(1, SPINE):
            gap = fish.spine[i] - fish.spine[i - 1]
            fish.spine[i] = fish.spine[i - 1] + gap * link / max(np.hypot(*gap), 1e-3)

        fish.rise_timer -= dt
        if fish.rise_timer <= 0:
            fish.rise_timer = float(self.rng.uniform(9, 22))
            self._ripples.append([*fish.head, 0.0, 1.0])

    def _drift_pad(self, dt: float) -> None:
        if self._pad is None:
            self._next_pad -= dt
            if self._next_pad <= 0:
                radius = self.height * float(self.rng.uniform(0.13, 0.19))
                self._pad = {"x": -radius - 1, "y": self.height * float(self.rng.uniform(0.2, 0.8)), "r": radius,
                             "angle": float(self.rng.uniform(0, 6)), "flower": bool(self.rng.random() < 0.6)}
            return
        self._pad["x"] += self.height * 0.075 * dt
        self._pad["angle"] += 0.07 * dt
        if self._pad["x"] > self.width + self._pad["r"] + 2:
            self._pad = None
            self._next_pad = float(self.rng.uniform(12, 30))

    # ---- drawing --------------------------------------------------------

    def render(self, canvas: Canvas) -> None:
        image = self._bed.copy()
        ripple = self._ripple_light()
        curves = [self._weights @ fish.spine for fish in self._fish]
        for fish, curve in zip(self._fish, curves):     # shadows on the pond floor first
            shadow = curve + (self.height * 0.05, self.height * 0.085)
            area = self._around(fish, shadow)
            image[area] *= (1 - 0.5 * self._body(fish, shadow, area)[0])[..., None]
        for fish, curve in zip(self._fish, curves):
            self._draw_fish(image, fish, curve)
        image += (self._caustics() * 58)[..., None] * np.array((0.5, 0.95, 0.85), np.float32)
        image += ripple[..., None] * np.array((75, 115, 115), np.float32)
        if self._pad:
            self._draw_pad(image)
        canvas.put(image)

    def _around(self, fish: Fish, curve: np.ndarray) -> tuple[slice, slice]:
        """The patch of the panel a fish can touch. Working on that alone is several times faster."""
        reach = fish.length * 0.34 + 1
        left, top = np.maximum(curve.min(axis=0) - reach, 0).astype(int)
        right, bottom = np.maximum(curve.max(axis=0) + reach + 1, 0).astype(int)
        return slice(top, max(bottom, top)), slice(left, max(right, left))

    def _body(self, fish: Fish, curve: np.ndarray, area) -> tuple[np.ndarray, np.ndarray]:
        """Coverage of a fish, and which body point is nearest each pixel."""
        dx = self.X[area][None] - curve[:, 0, None, None].astype(np.float32)
        dy = self.Y[area][None] - curve[:, 1, None, None].astype(np.float32)
        inside = (self._profile * fish.length)[:, None, None].astype(np.float32) - np.sqrt(dx * dx + dy * dy)
        nearest = inside.argmax(axis=0)
        return np.clip(inside.max(axis=0) + 0.5, 0, 1), nearest

    def _draw_fish(self, image: np.ndarray, fish: Fish, curve: np.ndarray) -> None:
        area = self._around(fish, curve)
        image, X, Y = image[area], self.X[area], self.Y[area]
        if image.size == 0:
            return
        self._draw_fins(image, X, Y, fish, curve)
        cover, nearest = self._body(fish, curve, area)
        colors = fish.colors[nearest]
        # A lighter ridge down the back gives the body some roundness.
        ridge = np.hypot(X - curve[nearest, 0], Y - curve[nearest, 1])
        width = np.maximum(self._profile[nearest] * fish.length, 0.5)
        colors = colors * (1.08 - 0.42 * np.clip(ridge / width, 0, 1) ** 2)[..., None]
        paint(image, cover, colors)

    def _draw_fins(self, image: np.ndarray, X, Y, fish: Fish, curve: np.ndarray) -> None:
        """Translucent side fins, and a tail that fans out and lags behind the body."""
        tint = fish.colors[BODY // 2] * 0.45 + 90
        cover = np.zeros_like(X)
        chest = curve[4]
        forward = curve[2] - curve[6]
        forward = forward / max(np.hypot(*forward), 1e-3)
        side = np.array([-forward[1], forward[0]])
        flap = 0.10 * np.sin(fish.beat * 0.6)
        for sign in (-1, 1):
            tip = chest + (side * sign * (0.20 + flap * sign) - forward * 0.11) * fish.length
            cover = np.maximum(cover, _taper(X, Y, chest, tip, 0.02 * fish.length, 0.055 * fish.length))
        base, before = curve[-1], curve[-3]
        back = base - before
        angle = np.arctan2(back[1], back[0]) + 0.45 * np.sin(fish.beat - 1.4)
        for spread in (-0.36, 0.36):
            tip = base + np.array([np.cos(angle + spread), np.sin(angle + spread)]) * fish.length * 0.21
            cover = np.maximum(cover, _taper(X, Y, base, tip, 0.03 * fish.length, 0.035 * fish.length))
        paint(image, cover * 0.62, tint)

    def _caustics(self) -> np.ndarray:
        """Two sliding noise layers. Bright threads show where they agree."""
        t = self._time
        scale = 0.95 if self.height < 48 else 0.72
        a = sample(self._noise[0], self.Y * scale + t * 1.1, self.X * scale + t * 1.9)
        b = sample(self._noise[1], self.Y * scale - t * 1.4, self.X * scale - t * 1.2 + 20)
        return np.clip(1 - np.abs(a - b) * 9, 0, 1) ** 2

    def _ripple_light(self) -> np.ndarray:
        """Expanding rings. Each has a bright crest and a dark trough."""
        light = np.zeros_like(self.X)
        for x, y, age, strength in self._ripples:
            distance = np.hypot(self.X - x, self.Y - y)
            for delay, share in ((0.0, 1.0), (0.45, 0.6)):
                if age > delay:
                    radius = (age - delay) * self.height * 0.21
                    fade = strength * share * (1 - smoothstep(0.8, 3.4, age))
                    gap = distance - radius
                    light += fade * (np.exp(-gap ** 2 / 1.1) - 0.45 * np.exp(-(gap + 1.9) ** 2 / 1.6))
        return light

    def _draw_pad(self, image: np.ndarray) -> None:
        pad = self._pad
        dx, dy = self.X - pad["x"], self.Y - pad["y"]
        distance = np.hypot(dx, dy)
        angle = (np.arctan2(dy, dx) - pad["angle"] + np.pi) % (2 * np.pi) - np.pi
        notch = np.clip((np.abs(angle) - 0.26) * distance + 0.5, 0, 1)
        shadow = np.clip(pad["r"] + 0.5 - np.hypot(dx - 1.2, dy - 1.8), 0, 1)
        image *= (1 - 0.45 * shadow)[..., None]
        veins = 0.86 + 0.14 * np.cos(angle * 9)
        colors = np.array((34, 128, 40), np.float32) * (veins * (0.78 + 0.34 * distance / pad["r"]))[..., None]
        paint(image, np.clip(pad["r"] + 0.5 - distance, 0, 1) * notch, colors)
        if pad["flower"]:
            fx, fy = dx + pad["r"] * 0.30, dy + pad["r"] * 0.15
            r = np.hypot(fx, fy)
            petals = pad["r"] * (0.42 + 0.10 * np.cos(np.arctan2(fy, fx) * 6))
            paint(image, np.clip(petals + 0.5 - r, 0, 1), (250, 150, 190))
            paint(image, np.clip(pad["r"] * 0.13 + 0.5 - r, 0, 1), (255, 225, 90))
