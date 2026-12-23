"""The title and artist of whatever Spotify is playing, as large as they fit."""
from __future__ import annotations

import re

import numpy as np

from ..canvas import Canvas
from ..fonts import Font, left_to_right, load_font, tidy, wide_glyphs
from .base import Mode

GAP = 24            # blank pixels between repeats of a scrolling line
HOLD = 1.5          # seconds a scrolling line stands still first
SPEED = 24          # pixels a second

# Japanese and Chinese have no spaces, so a row may break after any character. Korean only does when it must.
NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff][\u3001\u3002\u300d\u300f\uff01\uff09\uff1f\u30fc]*|"
                       r"[^\s\u3040-\u30ff\u3400-\u9fff]+|\s+")


class NowPlaying(Mode):
    name = "now_playing"
    priority = 100
    defaults = {
        "title_color": (190, 160, 255),      # lavender
        "artist_color": (30, 60, 220),       # deep blue
        "show_progress": True,
        "pause_grace_seconds": 3.0,
        "stale_seconds": 12.0,
    }

    def can_run(self) -> bool:
        if self.services.playback is None:
            return False
        now = self.services.playback.snapshot()
        connected = now.poll_age < self.settings["stale_seconds"]
        active = now.is_playing or now.stopped_for < self.settings["pause_grace_seconds"]
        return now.track is not None and connected and active

    def setup(self) -> None:
        wide_glyphs()             # slow the first time, so not while drawing
        self._track_id = ""
        self._shown = 0.0         # seconds this song has been up
        self._title: tuple[Font, list[str]] = (self.main_font, [""])
        self._artist: tuple[Font, list[str]] = (self.small_font, [""])

    def update(self, dt: float) -> None:
        self._shown += dt
        track = self.services.playback.snapshot().track
        if track and track.id != self._track_id:
            self._track_id, self._shown = track.id, 0.0
            big, medium = load_font("9x18B"), load_font("6x10")
            self._title = self._fit(track.name, [(big, 1), (medium, 2)], otherwise=medium)
            readable, tiny = load_font("5x7"), load_font("tom-thumb")
            self._artist = self._fit(track.artist, [(readable, 1), (tiny, 1), (medium, 1)], otherwise=readable)

    def _fit(self, text: str, choices: list[tuple[Font, int]], otherwise: Font) -> tuple[Font, list[str]]:
        """The first font and number of rows that hold the whole text. If none does, one row that will scroll."""
        text = tidy(text)
        for font, most_rows in choices:
            if not font.can_show(text):
                continue        # only 6x10 has Japanese, Korean and Chinese
            rows = self._wrap(font, text)
            if len(rows) <= most_rows and all(font.width(row) <= self.width for row in rows):
                return font, [left_to_right(row) for row in rows]
        if not otherwise.can_show(text):
            otherwise = load_font("6x10")
        return otherwise, [left_to_right(text)]

    def _wrap(self, font: Font, text: str) -> list[str]:
        """Break text between words, wherever a row is full."""
        rows = [""]
        for piece in NO_SPACES.findall(text):
            if rows[-1] and font.width((rows[-1] + piece).rstrip()) > self.width:
                rows[-1] = rows[-1].rstrip()
                rows.append("")
            rows[-1] = (rows[-1] + piece).lstrip()
        return [row.rstrip() for row in rows]

    def render(self, canvas: Canvas) -> None:
        now = self.services.playback.snapshot()
        if now.track is None:
            return
        (title_font, title), (artist_font, artist) = self._title, self._artist
        gap = 1 if len(title) > 1 else 3
        block = title_font.height * len(title) + gap + artist_font.height
        y = max(0, (self.height - 1 - block) // 2)       # the bottom row is for progress
        for row in title:
            self._draw_row(canvas, title_font, row, y, self.settings["title_color"])
            y += title_font.height
        for row in artist:
            self._draw_row(canvas, artist_font, row, y + gap, self.settings["artist_color"])

        if self.settings["show_progress"] and now.track.duration_ms:
            done = int(self.width * now.position_ms / now.track.duration_ms)
            canvas.px[-1, :done] = np.array(self.settings["artist_color"]) * 0.7

    def _draw_row(self, canvas: Canvas, font: Font, text: str, y: int, color) -> None:
        """Center a row that fits, and loop one that doesn't."""
        width = font.width(text)
        if width <= self.width:
            # Every character ends in a blank column, which would push the text left of center.
            canvas.text(font, text, (self.width - width + 1) // 2, y, color)
            return
        travelled = int(max(0.0, self._shown - HOLD) * SPEED) % (width + GAP)
        canvas.text(font, text, -travelled, y, color)
        canvas.text(font, text, width + GAP - travelled, y, color)
