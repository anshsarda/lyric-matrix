"""A pretend Spotify, so the display can be tried with no account.

Plays made-up songs with a pause between them. The simulator's P key
toggles play and pause.
"""
from __future__ import annotations

import colorsys
import time

import numpy as np
from PIL import Image

from ..color import dominant_colors
from .artwork import Artwork, ArtworkService
from .playback import PlaybackState, Track
from .worker import PeriodicWorker

SONGS = [      # each fits the panel in a different way. The number is the cover's color
    (Track("demo1", "Paper Satellites", "The Placeholders", "Test Pattern", 30_000), 0.58),
    (Track("demo2", "Solder", "Ghost Rows", "Input Side", 25_000), 0.04),
    (Track("demo3", "Sixty Frames a Second Is a Story Never Told", "Ribbon Cable, The Long Way Home", "Red Stripe Up", 35_000), 0.33),
]
COVER_SIZE = 32


def _fake_cover(hue: float) -> np.ndarray:
    y, x = np.mgrid[0:COVER_SIZE, 0:COVER_SIZE] / COVER_SIZE
    circle = np.hypot(x - 0.5, y - 0.55) < 0.28
    sky = np.array(colorsys.hsv_to_rgb(hue, 0.8, 0.75)) * 255
    sun = np.array(colorsys.hsv_to_rgb((hue + 0.45) % 1, 0.65, 1.0)) * 255
    image = sky * (1 - 0.75 * y[..., None])
    image[circle] = sun
    return image.astype(np.uint8)


class DemoPlayer(PeriodicWorker):
    """Stands in for SpotifyPoller."""

    name = "demo"

    def __init__(self, state: PlaybackState, artwork: ArtworkService, gap_seconds: float = 25.0):
        super().__init__()
        self._state = state
        self._artwork = artwork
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
        track, hue = SONGS[self._song]
        cover = _fake_cover(hue)
        self._artwork.publish(Artwork(track.id, track.name, track.artist,
                                      tuple(dominant_colors(Image.fromarray(cover)))))
