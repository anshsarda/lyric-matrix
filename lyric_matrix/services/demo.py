"""A pretend Spotify, so lyrics mode can be built and tuned with no account.

Plays two made-up songs with a pause between them. The simulator's P key
toggles play and pause.
"""
from __future__ import annotations

import colorsys
import time

import numpy as np
from PIL import Image

from ..color import dominant_colors
from .artwork import Artwork, ArtworkService
from .lyrics import Lyrics, parse_lrc
from .playback import PlaybackState, Track
from .worker import PeriodicWorker

SONGS = [
    (Track("demo1", "Paper Satellites", "The Placeholders", "Test Pattern", 52_000), 0.58, """
[00:05.00]Solder on the table
[00:08.20]Coffee going cold
[00:11.00]Sixty frames a second is a story never told
[00:16.00]Hold the wire steady
[00:18.50]Wait for it to glow
[00:21.00]Every little pixel has a place it wants to go
[00:26.00]
[00:30.00]Paper satellites
[00:32.50]Turning in the light
[00:35.00]Send a little signal through the middle of the night and wait for morning
[00:42.00]Red then green then blue
[00:45.00]All of it for you
"""),
    (Track("demo2", "Ribbon Cable", "Ghost Rows", "Input Side", 40_000), 0.04, """
[00:04.00]Check the arrow
[00:06.00]Check it twice
[00:08.00]Red stripe up and ground is tight
[00:12.00]Flip the switch and hope that nothing smells like burning tonight
[00:18.00]Oh
[00:19.00]Oh
[00:20.00]It was the output side the whole time
[00:25.00]Turn it around
[00:28.00]Watch it come alive
"""),
]


def _fake_cover(hue: float, size: int) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size] / size
    circle = np.hypot(x - 0.5, y - 0.55) < 0.28
    sky = np.array(colorsys.hsv_to_rgb(hue, 0.8, 0.75)) * 255
    sun = np.array(colorsys.hsv_to_rgb((hue + 0.45) % 1, 0.65, 1.0)) * 255
    image = sky * (1 - 0.75 * y[..., None])
    image[circle] = sun
    return image.astype(np.uint8)


class DemoLyrics:
    """Stands in for LyricsService."""

    def __init__(self) -> None:
        self._songs = {track.id: Lyrics(synced=parse_lrc(lrc)) for track, _, lrc in SONGS}

    def get(self, track_id: str) -> Lyrics | None:
        return self._songs.get(track_id)

    def request(self, track: Track, is_prefetch: bool = False) -> None:
        pass


class DemoPlayer(PeriodicWorker):
    """Stands in for SpotifyPoller."""

    name = "demo"

    def __init__(self, state: PlaybackState, artwork: ArtworkService, thumbnail_size: int, gap_seconds: float = 25.0):
        super().__init__()
        self._state = state
        self._artwork = artwork
        self._size = thumbnail_size
        self._gap = gap_seconds
        self._song = -1
        self._position = 0.0
        self._playing = False
        self._resume_at = time.monotonic() + 8
        self._last = time.monotonic()

    def toggle(self) -> None:
        if self._playing:
            self._playing, self._resume_at = False, float("inf")
        else:
            self._resume_at = 0.0

    def step(self) -> float:
        now = time.monotonic()
        elapsed, self._last = now - self._last, now
        if self._playing:
            self._position += elapsed * 1000
            if self._position >= SONGS[self._song][0].duration_ms:
                self._playing, self._resume_at, self._position = False, now + self._gap, 0.0
        elif now >= self._resume_at:
            self._playing = True
            if self._position == 0.0:
                self._song = (self._song + 1) % len(SONGS)
                self._publish_art()
        if self._song >= 0:
            self._state.apply_poll(SONGS[self._song][0], self._position, self._playing)
        else:
            self._state.apply_poll(None, 0, False)
        return 0.25

    def _publish_art(self) -> None:
        track, hue, _ = SONGS[self._song]
        cover = _fake_cover(hue, self._size)
        self._artwork.publish(Artwork(track.id, track.name, track.artist,
                                      tuple(dominant_colors(Image.fromarray(cover))), cover))
