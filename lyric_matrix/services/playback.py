"""What is playing right now, and exactly where in the song we are."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

RESYNC_MS = 250   # beyond this, jump to Spotify's position
SLEW = 0.15       # below it, ease toward Spotify's position a little each poll


@dataclass(frozen=True)
class Track:
    id: str
    name: str
    artist: str
    album: str
    duration_ms: int
    art_url: str = ""


@dataclass(frozen=True)
class Playback:
    """An immutable snapshot, safe to hand to the render thread."""
    track: Track | None
    is_playing: bool
    position_ms: float
    stopped_for: float   # seconds since playback stopped, 0 while playing
    poll_age: float      # seconds since the last successful poll


class PlaybackState:
    """Written by the Spotify thread, read by the render thread.

    Spotify reports a position about once a second. We pin that position to the
    local monotonic clock and count forward from it, so progress moves smoothly
    between polls.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._track: Track | None = None
        self._playing = False
        self._anchor_ms = 0.0
        self._anchor_time = 0.0
        self._stopped_at = float("-inf")
        self._last_poll = float("-inf")
        self.resyncs = 0

    def apply_poll(self, track: Track | None, progress_ms: float, is_playing: bool,
                   round_trip: float = 0.0) -> bool:
        """Record one poll result. Returns True if the position had to jump.

        Spotify measured progress_ms about half a round trip before we received
        it, so the anchor time is the arrival time minus that half.
        """
        now = self._clock()
        measured_at = now - round_trip / 2
        with self._lock:
            self._last_poll = now
            is_playing = is_playing and track is not None
            if self._playing and not is_playing:
                self._stopped_at = now

            same_track = (track and track.id) == (self._track and self._track.id)
            drift = progress_ms - self._position(measured_at)
            must_jump = not same_track or is_playing != self._playing or abs(drift) > RESYNC_MS

            if track is not None:
                self._track = track
            if track is None:
                self._anchor_ms = self._position(now)
            elif must_jump:
                self._anchor_ms = float(progress_ms)
            else:
                self._anchor_ms = self._position(measured_at) + drift * SLEW
            self._anchor_time = measured_at if track is not None else now
            self._playing = is_playing
            self.resyncs += must_jump
            return must_jump

    def snapshot(self) -> Playback:
        now = self._clock()
        with self._lock:
            return Playback(
                track=self._track,
                is_playing=self._playing,
                position_ms=self._position(now),
                stopped_for=0.0 if self._playing else now - self._stopped_at,
                poll_age=now - self._last_poll,
            )

    def _position(self, at: float) -> float:
        elapsed = (at - self._anchor_time) * 1000 if self._playing else 0.0
        position = max(self._anchor_ms + elapsed, 0.0)
        return min(position, self._track.duration_ms) if self._track else 0.0
