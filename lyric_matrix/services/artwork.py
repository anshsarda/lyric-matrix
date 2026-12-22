"""Album art: a thumbnail and the colors that tint the display."""
from __future__ import annotations

import io
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import requests
from PIL import Image

from ..color import RGB, dominant_colors
from .playback import Track

log = logging.getLogger(__name__)

DEFAULT_COLORS: tuple[RGB, ...] = ((235, 120, 60), (250, 210, 140), (70, 40, 90))


@dataclass(frozen=True)
class Artwork:
    track_id: str = ""
    title: str = ""
    artist: str = ""
    colors: tuple[RGB, ...] = DEFAULT_COLORS
    thumbnail: np.ndarray | None = field(default=None, compare=False)


class ArtworkService:
    """Remembers the last album on disk, so the vinyl label survives a reboot."""

    def __init__(self, pool: ThreadPoolExecutor, thumbnail_size: int, memory_file: Path):
        self._pool = pool
        self._size = thumbnail_size
        self._file = memory_file
        self._lock = threading.Lock()
        self._wanted = ""
        self._last = self._load()

    def request(self, track: Track, is_prefetch: bool = False) -> None:
        if is_prefetch:
            return
        with self._lock:
            self._wanted = track.id
        self._pool.submit(self._fetch, track)

    def last(self) -> Artwork:
        """The most recent album, whether or not it is still playing."""
        with self._lock:
            return self._last

    def for_track(self, track_id: str) -> Artwork | None:
        art = self.last()
        return art if art.track_id == track_id else None

    def publish(self, art: Artwork) -> None:
        with self._lock:
            if self._wanted and art.track_id != self._wanted:
                return  # the track changed while this was downloading
            self._last = art
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps({"title": art.title, "artist": art.artist, "colors": art.colors}))
        except OSError as error:
            log.warning("artwork_memory_write_failed", extra={"reason": str(error)})

    def _fetch(self, track: Track) -> None:
        colors, thumbnail = DEFAULT_COLORS, None
        try:
            if track.art_url:
                response = requests.get(track.art_url, timeout=(3.05, 8))
                response.raise_for_status()
                image = Image.open(io.BytesIO(response.content)).convert("RGB")
                colors = tuple(dominant_colors(image))
                thumbnail = np.asarray(image.resize((self._size, self._size), Image.Resampling.LANCZOS))
        except (requests.RequestException, OSError) as error:
            log.warning("artwork_fetch_failed", extra={"track": track.name, "reason": str(error)})
        except Exception:
            log.exception("artwork_fetch_crashed", extra={"track": track.name})
        self.publish(Artwork(track.id, track.name, track.artist, colors, thumbnail))

    def _load(self) -> Artwork:
        try:
            saved = json.loads(self._file.read_text())
            colors = tuple(tuple(int(v) for v in c) for c in saved["colors"])
            if len(colors) >= 3 and all(len(c) == 3 for c in colors):
                return Artwork(title=saved["title"], artist=saved["artist"], colors=colors)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return Artwork()
