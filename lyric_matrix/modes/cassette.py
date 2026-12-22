"""A cassette playing: tape leaves the left reel and winds onto the right one."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..draw import box, disc, line, paint
from ..fonts import load_font
from .base import Mode

TEETH = 6


class Cassette(Mode):
    name = "cassette"
    defaults = {"tape_speed": 1.0}

    def setup(self) -> None:
        self._time = 0.0
        self._angles = [0.0, 0.5]
        self._vu = np.zeros(2)
        self._vu_target = np.zeros(2)
        self._vu_timer = 0.0

        # The shell keeps a cassette's shape. The deck's counter and meters go in
        # whatever space is left: beside it on a wide panel, below it on a tall one.
        self._shell_w = min(self.width, self.height * 1.85)
        beside = self.width - self._shell_w >= 28
        scale = min(self.height / 32, self._shell_w / 59)
        self._scale = scale
        self._shell_h = min(self.height, 32 * scale)
        below = not beside and self.height - self._shell_h >= 24
        self._left = 0.0 if beside else (self.width - self._shell_w) / 2
        self._top = 1.0 if below else (self.height - self._shell_h) / 2
        if beside:
            self._deck = (int(self._shell_w) + 6, int(self.height * 0.10))    # left, top
        elif below:
            self._deck = (3, int(self._shell_h) + 3)
        else:
            self._deck = None

        self._hub = 4.9 * scale
        self._empty = 5.7 * scale        # radius of a bare reel
        self._full = 12.3 * scale
        self._reel_y = self._top + 13.4 * scale
        self._reel_x = [self._left + self._shell_w * 0.27, self._left + self._shell_w * 0.73]
        self._background = self._paint_shell()

    def _paint_shell(self) -> np.ndarray:
        """Everything that never moves."""
        s, left, top = self._scale, self._left, self._top
        right, bottom = left + self._shell_w, top + self._shell_h
        image = np.zeros((self.height, self.width, 3), np.float32)
        image += np.array((7, 7, 10), np.float32)
        paint(image, box(self.X, self.Y, left, top, right, bottom, 2 * s), (78, 74, 88))
        paint(image, box(self.X, self.Y, left + 1, top + 1, right - 1, bottom - 1, 1.5 * s), (30, 27, 38))
        window = box(self.X, self.Y, left + 2 * s, top + 1.2 * s, right - 2 * s, top + 25.8 * s, 3 * s)
        paint(image, window * 0.93, (13, 12, 18))
        # Screws.
        for x, y in ((left + 2.5, bottom - 2.5), (right - 2.5, bottom - 2.5)):
            paint(image, disc(self.X, self.Y, x, y, 0.6 * s), (110, 108, 120))
        return image

    def update(self, dt: float) -> None:
        self._time += dt
        for i, radius in enumerate(self._pack_radii()):
            # Tape moves at one speed, so the smaller pack must spin faster.
            self._angles[i] += dt * 17 * self._scale * self.settings["tape_speed"] / radius

        self._vu_timer -= dt
        if self._vu_timer <= 0:
            self._vu_timer = float(self.rng.uniform(0.07, 0.2))
            beat = 0.5 + 0.4 * abs(np.sin(self._time * 3.6))
            self._vu_target = np.clip(beat + self.rng.normal(0, 0.16, 2), 0.05, 1)
        rate = np.where(self._vu_target > self._vu, 18, 5) * dt     # quick up, slow down
        self._vu += (self._vu_target - self._vu) * np.minimum(rate, 1)

    def _pack_radii(self) -> tuple[float, float]:
        """Pack sizes now. The area of tape is conserved, not the radius."""
        played = np.clip(self._time / max(self.dwell, 1), 0, 1) * 0.96 + 0.02
        bare, whole = self._empty ** 2, self._full ** 2
        return (float(np.sqrt(bare + (1 - played) * (whole - bare))), float(np.sqrt(bare + played * (whole - bare))))

    def render(self, canvas: Canvas) -> None:
        image = self._background.copy()
        radii = self._pack_radii()
        self._draw_tape_path(image, radii)
        for x, radius, angle in zip(self._reel_x, radii, self._angles):
            self._draw_reel(image, x, radius, angle)
        if self._deck:
            self._draw_meters(image)
        canvas.put(image)
        if self._deck:
            self._draw_counter(canvas)

    def _draw_reel(self, image: np.ndarray, x: float, radius: float, angle: float) -> None:
        dx, dy = self.X - x, self.Y - self._reel_y
        distance = np.hypot(dx, dy)
        theta = np.arctan2(dy, dx)

        # Tape pack: brown, with faint winding rings and a fixed streak of reflected light.
        pack = np.clip(radius + 0.5 - distance, 0, 1)
        rings = 0.86 + 0.14 * np.cos(distance * 2.4)
        sheen = np.abs(np.cos(theta + 0.8)) ** 14
        paint(image, pack, np.array((72, 38, 22), np.float32) * (rings + 1.1 * sheen)[..., None])

        # Hub: a pale ring with teeth pointing inward, and one marked tooth so the turn is easy to follow.
        hub = self._hub
        paint(image, np.clip(hub + 0.5 - distance, 0, 1), (226, 222, 210))
        paint(image, np.clip(hub * 0.72 + 0.5 - distance, 0, 1), (16, 14, 20))
        turned = theta - angle
        tooth = np.clip((np.cos(turned * TEETH) - 0.25) * 2.4, 0, 1)
        between = np.clip(hub * 0.8 + 0.5 - distance, 0, 1) * np.clip(distance - hub * 0.30 + 0.5, 0, 1)
        marked = np.cos(turned) > np.cos(np.pi / TEETH)
        colors = np.where(marked[..., None], np.array((255, 96, 44), np.float32), np.array((226, 222, 210), np.float32))
        paint(image, tooth * between, colors)

    def _draw_tape_path(self, image: np.ndarray, radii: tuple[float, float]) -> None:
        """Tape runs off the left pack, around two rollers, past the head, and up to the right pack."""
        s = self._scale
        y = self._top + 28.6 * s
        rollers = [self._left + 5.5 * s, self._left + self._shell_w - 5.5 * s]
        tape = (142, 84, 52)
        paint(image, line(self.X, self.Y, self._reel_x[0] - radii[0] + 0.6, self._reel_y, rollers[0] - 1.6 * s, y - 1, 0.8), tape)
        paint(image, line(self.X, self.Y, self._reel_x[1] + radii[1] - 0.6, self._reel_y, rollers[1] + 1.6 * s, y - 1, 0.8), tape)
        paint(image, line(self.X, self.Y, rollers[0], y + 1.5 * s, rollers[1], y + 1.5 * s, 0.9), tape)
        # A glint slides along the tape so its motion shows between the reels.
        run = rollers[1] - rollers[0]
        glint = rollers[0] + (self._time * 17 * s) % run
        near = np.clip(1.5 - np.abs(self.X - glint), 0, 1) * (np.abs(self.Y - y - 1.5 * s) < 0.8)
        paint(image, near * 0.6, (235, 190, 150))
        for x in rollers:
            paint(image, disc(self.X, self.Y, x, y, 1.6 * s), (196, 194, 200))
            paint(image, disc(self.X, self.Y, x, y, 0.5 * s), (40, 38, 46))
        middle = self._left + self._shell_w / 2
        paint(image, box(self.X, self.Y, middle - 4 * s, y - 1.4 * s, middle + 4 * s, y + 0.9 * s, 0.6), (150, 152, 165))
        paint(image, box(self.X, self.Y, middle - 0.5, y - 1.0 * s, middle + 0.5, y + 0.9 * s), (32, 32, 40))

    # ---- the deck -------------------------------------------------------

    def _draw_meters(self, image: np.ndarray) -> None:
        """Two stereo level meters: green, amber, red."""
        left, top = self._deck
        right = self.width - 3
        segments = np.arange(left, right, 3)
        for channel, level in enumerate(self._vu):
            y = top + 16 + channel * 5
            for i, x in enumerate(segments):
                place = i / max(len(segments) - 1, 1)
                color = (30, 215, 70) if place < 0.62 else (250, 175, 20) if place < 0.85 else (255, 40, 24)
                lit = 1.0 if place <= level else 0.09
                image[y:y + 3, x:x + 2] = np.array(color, np.float32) * lit

    def _draw_counter(self, canvas: Canvas) -> None:
        """Tape counter and a play light."""
        left, y = self._deck
        font = load_font("6x13B")
        count = f"{int(self._time * 2.5) % 1000:03d}"
        canvas.text(font, count, left, y, (255, 150, 40))
        play = np.array([[1, 0, 0, 0], [1, 1, 0, 0], [1, 1, 1, 0], [1, 1, 1, 1], [1, 1, 1, 0], [1, 1, 0, 0], [1, 0, 0, 0]], bool)
        canvas.mask(play, left + 26, y + 4, (40, 225, 90))
        if self.width - left > 50:
            canvas.text(self.small_font, "PLAY", left + 34, y + 5, (70, 95, 80))
