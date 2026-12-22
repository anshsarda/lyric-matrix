"""A record spinning at 33 1/3 rpm, with a label in the last album's colors."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import vivid
from ..draw import box, disc, line, paint
from ..noise import fbm_texture
from .base import Mode


class Vinyl(Mode):
    name = "vinyl"
    defaults = {"rpm": 33.333}

    def setup(self) -> None:
        self._time = 0.0
        self._angle = 0.0
        art = self.services.artwork.last() if self.services.artwork else None
        self._title = art.title if art else ""
        self._artist = art.artist if art else ""
        colors = art.colors if art else ((235, 120, 60), (250, 210, 140), (70, 40, 90))
        self._label = np.array(vivid(colors[0], 0.75, 0.9), np.float32)
        self._accent = np.array(vivid(colors[1], 0.95, 0.5), np.float32)
        if np.abs(self._label - self._accent).sum() < 150:
            self._accent = np.array((250, 240, 215), np.float32)

        # The record fills the height. On a wide panel it sits left, leaving room for text.
        self._radius = self.height / 2 - 1.5
        self._cx = self._radius + 3 if self.wide else self.width / 2 - self.width * 0.06
        self._cy = self.height / 2
        if not self.wide:
            self._radius *= 0.92
            self._cy += self.height * 0.03
        dx, dy = self.X - self._cx, self.Y - self._cy
        self._r = np.hypot(dx, dy)
        self._theta = np.arctan2(dy, dx)
        self._build_static_layers()
        self._place_tonearm()

    def _build_static_layers(self) -> None:
        """Everything that does not move: the plinth, and the grooves (which look the same at any angle)."""
        grain = fbm_texture(self.height, self.width, 8, 2, self.rng)[..., None]
        self._plinth = np.array((30, 15, 8), np.float32) * (0.45 + 0.75 * grain)
        paint(self._plinth, disc(self.X, self.Y, self._cx, self._cy, self._radius + 1.2), (14, 14, 17))

        fraction = self._r / self._radius
        grooves = 0.5 + 0.5 * np.cos(self._r * 2 * np.pi / 2.5)
        shade = 21 + 15 * grooves
        for gap in (0.62, 0.8):     # the smoother bands between songs
            shade += 20 * np.exp(-((fraction - gap) * self._radius / 0.55) ** 2)
        self._grooves = shade.astype(np.float32)
        self._groove_shine = (0.35 + 0.65 * grooves).astype(np.float32)
        self._record_cover = disc(self.X, self.Y, self._cx, self._cy, self._radius)
        self._label_radius = self._radius * 0.38
        self._label_cover = disc(self.X, self.Y, self._cx, self._cy, self._label_radius)

    def _place_tonearm(self) -> None:
        self._pivot = np.array([self._cx + self._radius * 1.32, self._cy - self._radius * 0.72])
        self._arm_length = self._radius * 1.42

    def update(self, dt: float) -> None:
        self._time += dt
        self._angle += dt * self.settings["rpm"] / 60 * 2 * np.pi

    def render(self, canvas: Canvas) -> None:
        image = self._plinth.copy()
        self._draw_strobe_dots(image)
        paint(image, self._record_cover, self._record_colors())
        paint(image, self._label_cover, self._label_colors())
        paint(image, disc(self.X, self.Y, self._cx, self._cy, 0.6), (8, 8, 8))
        self._draw_tonearm(image)
        canvas.put(image)
        if self.wide:
            self._draw_text(canvas)

    def _record_colors(self) -> np.ndarray:
        """Dark grooves lit by a two-sided sheen that sweeps slowly around."""
        sweep = self._time * 0.45
        main = np.abs(np.cos(self._theta - sweep)) ** 22
        second = np.abs(np.cos(self._theta - sweep - 1.15)) ** 60
        # Real pressings are never quite flat, so the sheen breathes once per turn.
        warp = 1 + 0.25 * np.cos(self._theta - self._angle)
        shine = (main + 0.45 * second) * self._groove_shine * warp

        # A few faint scuffs turn with the record, which makes its speed readable.
        turned = self._theta - self._angle
        scuffs = np.zeros_like(shine)
        for angle, at, strength in ((0.4, 0.55, 26), (2.3, 0.72, 34), (4.4, 0.9, 30), (5.3, 0.5, 20)):
            around = np.maximum(np.cos(turned - angle), 0) ** 40
            scuffs += strength * around * np.exp(-((self._r / self._radius - at) * 9) ** 2)

        # Grooves split light very slightly, so tint the sheen by radius.
        hue = self._r * 0.55 + sweep
        tint = np.stack([165 + 45 * np.cos(hue), 165 + 30 * np.cos(hue + 2.1), 185 + 45 * np.cos(hue + 4.2)], axis=2)
        return (self._grooves + scuffs)[..., None] + shine[..., None] * tint

    def _label_colors(self) -> np.ndarray:
        """Two-tone label with printed lines, so its rotation is obvious."""
        cos, sin = np.cos(self._angle), np.sin(self._angle)
        dx, dy = self.X - self._cx, self.Y - self._cy
        u = (dx * cos + dy * sin) / self._label_radius
        v = (-dx * sin + dy * cos) / self._label_radius
        colors = np.broadcast_to(self._label, (*u.shape, 3)).copy()
        paint(colors, np.clip((v - 0.22) * self._label_radius + 0.5, 0, 1), self._accent)
        printed = box(u * 6, v * 6, -3.2, -3.0, 3.2, -1.9) * 0.7
        paint(colors, printed, self._label * 0.25)
        edge = np.clip(self._r - self._label_radius + 1.2, 0, 1) * 0.45
        paint(colors, edge, (10, 10, 10))
        return colors

    def _draw_strobe_dots(self, image: np.ndarray) -> None:
        """The dots around a platter's edge."""
        rim = np.clip(1 - np.abs(self._r - self._radius - 0.9), 0, 1)
        dots = 0.5 + 0.5 * np.cos((self._theta - self._angle) * 24)
        paint(image, rim * dots * 0.55, (120, 105, 85))

    def _draw_tonearm(self, image: np.ndarray) -> None:
        """The needle creeps from the outer groove toward the label over the dwell."""
        progress = min(self._time / max(self.dwell, 1), 1.0)
        needle_radius = self._radius * (0.93 - 0.45 * progress)
        center = np.array([self._cx, self._cy])
        to_center = center - self._pivot
        distance = np.hypot(*to_center)
        # Triangle with known sides: pivot to center, arm length, needle radius.
        cos_angle = (self._arm_length ** 2 + distance ** 2 - needle_radius ** 2) / (2 * self._arm_length * distance)
        angle = np.arctan2(to_center[1], to_center[0]) - np.arccos(np.clip(cos_angle, -1, 1))
        direction = np.array([np.cos(angle), np.sin(angle)])
        needle = self._pivot + direction * self._arm_length
        neck = self._pivot + direction * (self._arm_length - self._radius * 0.2)
        tail = self._pivot - direction * self._radius * 0.2

        shadow = line(self.X, self.Y, *(self._pivot + 1), *(needle + 1), 1.2) * 0.55
        paint(image, shadow, (0, 0, 0))
        paint(image, disc(self.X, self.Y, *self._pivot, self._radius * 0.19), (52, 52, 60))
        paint(image, line(self.X, self.Y, *tail, *needle, 0.9), (205, 208, 218))
        paint(image, line(self.X, self.Y, *neck, *needle, self._radius * 0.13), (150, 152, 165))
        paint(image, disc(self.X, self.Y, *tail, self._radius * 0.1), (120, 122, 135))
        paint(image, disc(self.X, self.Y, *self._pivot, self._radius * 0.07), (225, 228, 238))

    def _draw_text(self, canvas: Canvas) -> None:
        """What last played, to the right of the turntable."""
        left = int(self._pivot[0] + self._radius * 0.35) + 2
        space = self.width - left - 1
        if space < 40 or not self._title:
            return
        main, small = self.main_font, self.small_font
        top = (self.height - main.height - small.height - 2) // 2
        strip = Canvas(space, main.height)
        width = main.width(self._title)
        if width <= space:
            offset = 0
        else:
            offset = int(max(0.0, self._time - 3) * 14) % (width + 24)
            strip.text(main, self._title, width + 24 - offset, 0, self._accent)
        strip.text(main, self._title, -offset, 0, self._accent)
        lit = strip.px.any(axis=2)
        region = canvas.px[top:top + main.height, left:left + space]
        region[lit] = strip.px[lit]
        artist = self._artist
        while small.width(artist) > space and len(artist) > 1:
            artist = artist[:-1]
        canvas.text(small, artist, left, top + main.height + 2, self._label * 0.75)
