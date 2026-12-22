"""Time-synced lyrics, or just title and artist, for whatever Spotify is playing."""
from __future__ import annotations

import numpy as np

from ..canvas import Canvas
from ..color import vivid
from ..draw import smoothstep
from ..fonts import Font
from ..services.lyrics import Lyrics
from ..services.playback import Playback
from .base import Mode

GAP = 24    # blank pixels between repeats of a looping line


class SpotifyLyrics(Mode):
    name = "spotify_lyrics"
    priority = 100
    defaults = {
        "show": "lyrics",                    # or "title". Set by spotify.show
        "title_color": (190, 160, 255),
        "artist_color": (30, 60, 220),
        "title_card_seconds": 4,
        "crossfade_ms": 250,
        "show_progress": True,
        "offset_ms": 0,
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
        self._time = 0.0
        self._track_id = ""
        self._track_shown = 0.0
        self._main_color = (255.0, 255.0, 255.0)
        self._dim_color = (110.0, 110.0, 110.0)

    def update(self, dt: float) -> None:
        self._time += dt
        self._track_shown += dt
        now = self.services.playback.snapshot()
        if now.track and now.track.id != self._track_id:
            self._track_id = now.track.id
            self._track_shown = 0.0
        if self.settings["show"] == "title":
            self._main_color = tuple(self.settings["title_color"])
            self._dim_color = tuple(self.settings["artist_color"])
        else:
            self._ease_colors(dt)

    def _ease_colors(self, dt: float) -> None:
        """Drift toward the album's colors, so a new cover does not pop."""
        art = self.services.artwork.for_track(self._track_id) if self.services.artwork else None
        if art is None:
            return
        main = np.array(vivid(art.colors[0], min_value=1.0, max_saturation=0.6), np.float32)
        second = np.array(vivid(art.colors[1], min_value=0.8, max_saturation=0.75), np.float32)
        step = min(dt * 3, 1.0)
        self._main_color = tuple(np.array(self._main_color) + (main - self._main_color) * step)
        self._dim_color = tuple(np.array(self._dim_color) + (second * 0.5 - self._dim_color) * step)

    # ---- choosing a layout ----------------------------------------------

    def render(self, canvas: Canvas) -> None:
        now = self.services.playback.snapshot()
        if now.track is None:
            return
        if self.settings["show"] == "title":
            self._render_title_card(canvas, now)
        else:
            self._render_lyrics(canvas, now)

        if self.settings["show_progress"] and now.track.duration_ms:
            done = int(self.width * now.position_ms / now.track.duration_ms)
            canvas.px[-1, :done] = np.array(self._dim_color) * 0.7

    def _render_lyrics(self, canvas: Canvas, now: Playback) -> None:
        position = now.position_ms + self.settings["offset_ms"]
        lyrics = self.services.lyrics.get(now.track.id) if self.services.lyrics else None
        if lyrics is None and self.services.lyrics:
            self.services.lyrics.request(now.track)    # retries if an earlier fetch failed

        if lyrics and lyrics.synced and self._readable(line for _, line in lyrics.synced):
            self._render_synced(canvas, now, lyrics, position)
        elif lyrics and lyrics.plain and self._readable(lyrics.plain) and self._title_done():
            self._render_plain(canvas, now, lyrics, position)
        else:
            self._render_title_card(canvas, now)

    def _readable(self, lines) -> bool:
        """False for scripts the bitmap font lacks, like Japanese or Korean."""
        return self.main_font.can_show(" ".join(lines))

    def _title_done(self) -> bool:
        return self._track_shown > self.settings["title_card_seconds"]

    # ---- synced lyrics --------------------------------------------------

    def _render_synced(self, canvas: Canvas, now: Playback, lyrics: Lyrics, position: float) -> None:
        index = lyrics.index_at(position)
        first_line = lyrics.synced[0][0]
        if index < 0 and first_line - position > 1500:
            self._render_title_card(canvas, now)
            return

        # Everything below depends only on `position`, so seeking just works.
        start = lyrics.synced[index][0] if index >= 0 else position
        fade = self.settings["crossfade_ms"]
        t = float(smoothstep(0, max(fade, 1), position - start)) if index >= 0 else 1.0
        rise = round((1 - t) * 3)

        if index > 0 and t < 1:
            self._draw_line(canvas, now, lyrics, index - 1, lyrics.synced[index][0], alpha=1 - t, shift=rise - 3)
        if index >= 0:
            self._draw_line(canvas, now, lyrics, index, position, alpha=t, shift=rise)
        self._draw_neighbors(canvas, lyrics, index, t)

    def _line_end(self, now: Playback, lyrics: Lyrics, index: int) -> float:
        if index + 1 < len(lyrics.synced):
            return lyrics.synced[index + 1][0]
        return min(lyrics.synced[index][0] + 8000, now.track.duration_ms)

    def _draw_line(self, canvas: Canvas, now: Playback, lyrics: Lyrics, index: int, position: float,
                   alpha: float, shift: int) -> None:
        start, text = lyrics.synced[index]
        end = self._line_end(now, lyrics, index)
        if not text:
            self._draw_break(canvas, position - start, end - start, alpha)
            return
        font = self.main_font
        rows = self._wrap(font, text, max_rows=max(1, (self.height - 2 * self._neighbor_space()) // font.height))
        top = (self.height - len(rows) * font.height) // 2 + shift
        for i, row in enumerate(rows):
            x = self._scroll_x(font.width(row), position - start, end - start)
            canvas.text(font, row, x, top + i * font.height, self._main_color, alpha)

    def _wrap(self, font: Font, text: str, max_rows: int) -> list[str]:
        """Break a line across rows on tall panels. If it can't fit, one row scrolls."""
        if max_rows < 2 or font.width(text) <= self.width:
            return [text]
        rows = [""]
        for word in text.split():
            candidate = f"{rows[-1]} {word}".strip()
            if font.width(candidate) <= self.width or not rows[-1]:
                rows[-1] = candidate
            else:
                rows.append(word)
        fits = len(rows) <= max_rows and all(font.width(r) <= self.width for r in rows)
        return rows if fits else [text]

    def _scroll_x(self, text_width: int, elapsed_ms: float, duration_ms: float) -> int:
        """Center short text. Scroll long text so it finishes before the next line.

        The start is held still for a beat, and the last word gets time to be read.
        """
        overflow = text_width - (self.width - 2)
        if overflow <= 0:
            return (self.width - text_width) // 2
        hold = min(0.15 * duration_ms, 700)
        travel = 0.72 * duration_ms
        travel = min(travel, overflow / 0.018)    # no slower than 18 pixels a second
        progress = np.clip((elapsed_ms - hold) / max(travel, 1), 0, 1)
        return 1 - round(float(progress) * overflow)

    def _neighbor_space(self) -> int:
        """Rows set aside above and below for the previous and next lines."""
        spare = (self.height - self.main_font.height) // 2
        needed = self.small_font.height + 1
        return needed if spare >= needed else 0

    def _draw_neighbors(self, canvas: Canvas, lyrics: Lyrics, index: int, t: float) -> None:
        if not self._neighbor_space():
            return
        font = self.small_font
        bottom = self.height - font.height - 2
        for neighbor, y in ((index - 1, 0), (index + 1, bottom)):
            if 0 <= neighbor < len(lyrics.synced):
                text = lyrics.synced[neighbor][1]
                width = font.width(text) if text else 0
                x = max(1, (self.width - width) // 2)
                strength = 0.55 if neighbor < index else 1.0
                canvas.text(font, text, x, y, self._dim_color, strength * t)

    def _draw_break(self, canvas: Canvas, elapsed: float, duration: float, alpha: float) -> None:
        """Instrumental gap: three dots that fill in as the next line approaches."""
        progress = np.clip(elapsed / max(duration, 1), 0, 1) * 3
        y, middle = self.height // 2 - 1, self.width // 2
        for i in range(3):
            level = 0.2 + 0.8 * float(np.clip(progress - i, 0, 1))
            x = middle - 1 + (i - 1) * 6
            canvas.mask(np.ones((2, 2), bool), x, y, self._main_color, alpha * level)

    # ---- fallbacks ------------------------------------------------------

    def _render_plain(self, canvas: Canvas, now: Playback, lyrics: Lyrics, position: float) -> None:
        """Lyrics without timing: roll them past at the pace of the song."""
        font = self.small_font if self.height < 48 else self.main_font
        rows = []
        for line in lyrics.plain:
            rows += self._wrap(font, line, max_rows=8)
        pitch = font.height + 1
        # Vocals rarely start at zero or run to the very end.
        progress = np.clip((position / max(now.track.duration_ms, 1) - 0.04) / 0.9, 0, 1)
        middle = float(progress) * (len(rows) - 1) * pitch
        for i, row in enumerate(rows):
            y = round(self.height / 2 - pitch / 2 + i * pitch - middle)
            if -pitch < y < self.height:
                distance = abs(y + pitch / 2 - self.height / 2) / (self.height / 2)
                x = (self.width - font.width(row)) // 2 if font.width(row) <= self.width else 1
                canvas.text(font, row, x, y, self._main_color, max(0.12, 1 - distance))

    def _render_title_card(self, canvas: Canvas, now: Playback) -> None:
        left = 0
        art = self.services.artwork.for_track(now.track.id) if self.services.artwork else None
        if self.wide and art is not None and art.thumbnail is not None and self.width >= 96:
            fade = float(smoothstep(0, 0.6, self._track_shown))
            canvas.paste(art.thumbnail, 0, 0, fade)
            left = art.thumbnail.shape[1] + 4

        main, small = self.main_font, self.small_font
        block = main.height + small.height + 3
        top = (self.height - block) // 2
        self._marquee(canvas, main, now.track.name, left, top, self._main_color)
        self._marquee(canvas, small, now.track.artist, left, top + main.height + 3, self._dim_color)

    def _marquee(self, canvas: Canvas, font: Font, text: str, left: int, y: int, color) -> None:
        """Center text in the space right of `left`, or loop it if too long."""
        space = self.width - left
        width = font.width(text)
        strip = Canvas(space, font.height)
        if width <= space:
            strip.text(font, text, 0 if left else (space - width) // 2, 0, color)
        else:
            travelled = int(max(0.0, self._track_shown - 1.5) * 24) % (width + GAP)
            strip.text(font, text, -travelled, 0, color)
            strip.text(font, text, width + GAP - travelled, 0, color)
        canvas.paste(strip.px, left, y)
