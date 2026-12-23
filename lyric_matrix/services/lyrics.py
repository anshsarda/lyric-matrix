"""Time-synced lyrics: LRC parsing, providers, and a disk-cached fetcher."""
from __future__ import annotations

import bisect
import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import requests

from .playback import Track

log = logging.getLogger(__name__)

NOT_FOUND_TTL = 7 * 24 * 3600  # ask again after a week, since people keep adding lyrics
RETRY_SECONDS = 20
USER_AGENT = "lyric-matrix/1.0 (personal LED display)"

_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
# "Song - Remastered 2011", "Song (feat. X)", "Song - Live at Y"
_TITLE_NOISE = re.compile(
    r"\s*(?:[(\[][^)\]]*\b(?:feat|ft|with|remaster(?:ed)?|deluxe|bonus|version|edit|mix)\b[^)\]]*[)\]]"
    r"|-\s+.*\b(?:remaster(?:ed)?|version|edit|mix|live|mono|stereo)\b.*$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Lyrics:
    synced: tuple[tuple[int, str], ...] = ()  # (timestamp_ms, line), sorted
    plain: tuple[str, ...] = ()
    instrumental: bool = False
    _times: tuple[int, ...] = field(init=False, repr=False, compare=False, default=())

    def __post_init__(self) -> None:
        object.__setattr__(self, "_times", tuple(ms for ms, _ in self.synced))

    def __bool__(self) -> bool:
        return bool(self.synced or self.plain)

    def index_at(self, position_ms: float) -> int:
        """Index of the line being sung, or -1 before the first one."""
        return bisect.bisect_right(self._times, position_ms) - 1


def parse_lrc(text: str) -> tuple[tuple[int, str], ...]:
    """Parse LRC text into sorted (timestamp_ms, line) pairs.

    Handles repeated timestamps on one line, and the [offset:] tag, where a
    positive value means the lyrics should appear earlier.
    """
    offset_match = _OFFSET.search(text)
    offset = int(offset_match.group(1)) if offset_match else 0
    lines = []
    for raw in text.splitlines():
        stamps = list(_TIMESTAMP.finditer(raw))
        if not stamps:
            continue
        words = raw[stamps[-1].end():].strip()
        for minutes, seconds, fraction in (s.groups() for s in stamps):
            ms = int((fraction or "0").ljust(3, "0"))  # .5 is 500, .05 is 50
            lines.append((max(0, (int(minutes) * 60 + int(seconds)) * 1000 + ms - offset), words))
    return tuple(sorted(lines, key=lambda pair: pair[0]))


class LyricsProvider(Protocol):
    """To use another source, implement this and add it to PROVIDERS."""

    def fetch(self, track: Track) -> Lyrics | None:
        """Return lyrics, or None if the source has none.

        Raise requests.RequestException for network trouble, so a failed
        request is retried instead of being remembered as "no lyrics".
        """


class LrclibProvider:
    """https://lrclib.net. Free, no key."""

    BASE = "https://lrclib.net/api"

    def __init__(self, session: requests.Session | None = None):
        self._session = session or requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT

    def fetch(self, track: Track) -> Lyrics | None:
        artist = track.artist.split(",")[0].strip()
        exact = self._get("/get", {
            "track_name": track.name, "artist_name": artist,
            "album_name": track.album, "duration": round(track.duration_ms / 1000),
        })
        if exact and (exact.get("syncedLyrics") or exact.get("instrumental")):
            return self._to_lyrics(exact)

        # Album names and remaster suffixes often differ, so search more loosely.
        title = _TITLE_NOISE.sub("", track.name).strip() or track.name
        results = self._get("/search", {"track_name": title, "artist_name": artist}) or []
        best = self._closest(results, track.duration_ms / 1000)
        if best and (best.get("syncedLyrics") or not exact):
            return self._to_lyrics(best)
        return self._to_lyrics(exact) if exact else None

    def _get(self, path: str, params: dict):
        response = self._session.get(self.BASE + path, params=params, timeout=(3.05, 12))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _closest(results: list[dict], seconds: float) -> dict | None:
        """A synced match within 3 seconds, else any within 10.

        A different length means a different recording, and its timing is wrong.
        """
        def gap(r: dict) -> float:
            return abs((r.get("duration") or 0) - seconds)

        synced = [r for r in results if r.get("syncedLyrics") and gap(r) <= 3]
        plain = [r for r in results if r.get("plainLyrics") and gap(r) <= 10]
        if synced:
            return min(synced, key=gap)
        if plain:
            return {**min(plain, key=gap), "syncedLyrics": None}
        return None

    @staticmethod
    def _to_lyrics(record: dict) -> Lyrics:
        plain = tuple(line.strip() for line in (record.get("plainLyrics") or "").splitlines() if line.strip())
        return Lyrics(synced=parse_lrc(record.get("syncedLyrics") or ""), plain=plain,
                      instrumental=bool(record.get("instrumental")))


PROVIDERS = {"lrclib": LrclibProvider}


class LyricsCache:
    """One small JSON file per track. Also remembers which tracks had nothing."""

    def __init__(self, folder: Path):
        self._folder = folder

    def _path(self, track_id: str) -> Path:
        safe = track_id if re.fullmatch(r"[A-Za-z0-9]{1,64}", track_id) else hashlib.sha1(track_id.encode()).hexdigest()
        return self._folder / f"{safe}.json"

    def load(self, track_id: str) -> Lyrics | None:
        """Cached lyrics, an empty Lyrics for a known miss, or None to go fetch."""
        try:
            entry = json.loads(self._path(track_id).read_text(encoding="utf-8"))
            lyrics = Lyrics(tuple((int(ms), line) for ms, line in entry["synced"]),
                            tuple(entry["plain"]), entry["instrumental"])
            expired = not lyrics and not lyrics.instrumental and time.time() - entry["saved_at"] > NOT_FOUND_TTL
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return None if expired else lyrics

    def save(self, track: Track, lyrics: Lyrics) -> None:
        entry = {"title": track.name, "artist": track.artist, "saved_at": time.time(),
                 "synced": lyrics.synced, "plain": lyrics.plain, "instrumental": lyrics.instrumental}
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = self._path(track.id).with_suffix(".tmp")
            temporary.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self._path(track.id))
        except OSError as error:
            log.warning("lyrics_cache_write_failed", extra={"reason": str(error)})


class LyricsService:
    """request() returns at once. get() is a dictionary lookup for the render thread."""

    def __init__(self, provider: LyricsProvider, cache: LyricsCache, pool: ThreadPoolExecutor):
        self._provider = provider
        self._cache = cache
        self._pool = pool
        self._lock = threading.Lock()
        self._ready: dict[str, Lyrics] = {}
        self._pending: set[str] = set()
        self._retry_at: dict[str, float] = {}

    def request(self, track: Track, is_prefetch: bool = False) -> None:
        with self._lock:
            waiting = time.monotonic() < self._retry_at.get(track.id, 0)
            if track.id in self._ready or track.id in self._pending or waiting:
                return
            self._pending.add(track.id)
        self._pool.submit(self._fetch, track, is_prefetch)

    def get(self, track_id: str) -> Lyrics | None:
        """None means still looking. An empty Lyrics means there are none."""
        with self._lock:
            return self._ready.get(track_id)

    def _fetch(self, track: Track, is_prefetch: bool) -> None:
        lyrics = None
        source = "cache"
        try:
            lyrics = self._cache.load(track.id)
            if lyrics is None:
                source = "network"
                lyrics = self._provider.fetch(track) or Lyrics()
                self._cache.save(track, lyrics)
            log.info("lyrics_ready", extra={"track": track.name, "source": source, "prefetch": is_prefetch,
                                            "synced": len(lyrics.synced), "plain": len(lyrics.plain)})
        except requests.RequestException as error:
            log.warning("lyrics_fetch_failed", extra={"track": track.name, "reason": str(error)})
        except Exception:
            log.exception("lyrics_fetch_crashed", extra={"track": track.name})
        with self._lock:
            self._pending.discard(track.id)
            if lyrics is None:
                self._retry_at[track.id] = time.monotonic() + RETRY_SECONDS
            else:
                self._ready[track.id] = lyrics
                while len(self._ready) > 50:
                    self._ready.pop(next(iter(self._ready)))
