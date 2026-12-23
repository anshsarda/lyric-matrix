"""Spotify Web API: tokens, requests, and the polling thread."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from .playback import PlaybackState, Track
from .worker import PeriodicWorker

log = logging.getLogger(__name__)

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SCOPES = "user-read-currently-playing user-read-playback-state"
TIMEOUT = (3.05, 6)

# Refresh tokens are reported to expire about six months after you authorize,
# and refreshing does not extend that. Warn a couple of weeks early.
REAUTH_WARNING_SECONDS = 165 * 24 * 3600


class SpotifyError(Exception):
    """A request failed in a way worth retrying later."""


class AuthRequired(SpotifyError):
    """The refresh token is missing, expired or revoked. A person has to log in."""


class RateLimited(SpotifyError):
    def __init__(self, retry_after: float, reason: str = ""):
        super().__init__(f"rate limited for {retry_after:.0f}s {reason}".strip())
        self.retry_after = retry_after
        self.reason = reason


@dataclass
class Token:
    refresh_token: str
    access_token: str = ""
    expires_at: float = 0.0
    authorized_at: float = 0.0


class TokenStore:
    """Keeps the token in a JSON file only its owner can read."""

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> Token | None:
        try:
            return Token(**json.loads(self.path.read_text()))
        except FileNotFoundError:
            return None
        except (ValueError, TypeError) as error:
            log.error("token_file_unreadable", extra={"path": str(self.path), "reason": str(error)})
            return None

    def save(self, token: Token) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump(vars(token), file)
        temporary.replace(self.path)  # atomic, so a power cut can't leave half a file


def request_token(client_id: str, client_secret: str, form: dict, session=requests) -> dict:
    """Call the token endpoint. Used for the first login and for every refresh."""
    try:
        response = session.post(TOKEN_URL, data=form, auth=(client_id, client_secret), timeout=TIMEOUT)
    except requests.RequestException as error:
        raise SpotifyError(f"token request failed: {error}") from error
    if response.status_code in (400, 401):
        raise AuthRequired(f"Spotify refused the login: {response.text[:200]}")
    if response.status_code == 429:
        raise _rate_limit_from(response)
    if not response.ok:
        raise SpotifyError(f"token endpoint returned {response.status_code}")
    return _json(response)


def _json(response: requests.Response) -> dict:
    """Hotel and cafe Wi-Fi login pages answer 200 with HTML, so treat that as a network problem."""
    try:
        body = response.json()
    except ValueError as error:
        raise SpotifyError("got a web page instead of data. Does this Wi-Fi need a login?") from error
    if not isinstance(body, dict):
        raise SpotifyError("got an unexpected answer")
    return body


def _rate_limit_from(response: requests.Response) -> RateLimited:
    try:
        retry_after = float(response.headers.get("Retry-After", 5))
    except ValueError:
        retry_after = 5.0
    try:
        reason = response.json()["error"].get("reason", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        reason = ""
    return RateLimited(max(retry_after, 1.0), reason)


class SpotifyClient:
    def __init__(self, client_id: str, client_secret: str, store: TokenStore,
                 session: requests.Session | None = None):
        self._id = client_id
        self._secret = client_secret
        self._store = store
        self._session = session or requests.Session()
        self._token = store.load()

    def reload_token(self) -> bool:
        """Pick up a token file written by a new login. True if it changed."""
        fresh = self._store.load()
        changed = fresh is not None and (
            self._token is None or fresh.refresh_token != self._token.refresh_token)
        if changed:
            self._token = fresh
        return changed

    @property
    def login_age(self) -> float:
        if not self._token or not self._token.authorized_at:
            return 0.0
        return time.time() - self._token.authorized_at

    def currently_playing(self) -> tuple[Track | None, float, bool, float]:
        """Returns (track, progress_ms, is_playing, round_trip_seconds)."""
        response = self._get("/me/player/currently-playing")
        round_trip = response.elapsed.total_seconds()
        if response.status_code == 204 or not response.content:
            return None, 0.0, False, round_trip
        body = _json(response)
        track = parse_track(body.get("item"))
        return track, float(body.get("progress_ms") or 0), bool(body.get("is_playing")), round_trip

    def next_in_queue(self) -> Track | None:
        response = self._get("/me/player/queue")
        if not response.content:
            return None
        queue = _json(response).get("queue") or []
        return parse_track(queue[0]) if queue else None

    def _get(self, path: str) -> requests.Response:
        for attempt in (1, 2):
            token = self._valid_token(force_refresh=attempt == 2)
            try:
                response = self._session.get(API + path, timeout=TIMEOUT,
                                             headers={"Authorization": f"Bearer {token}"})
            except requests.RequestException as error:
                raise SpotifyError(f"request failed: {error}") from error
            if response.status_code == 401 and attempt == 1:
                log.info("access_token_rejected_refreshing")
                continue
            if response.status_code == 429:
                raise _rate_limit_from(response)
            if response.status_code == 401:
                raise AuthRequired("Spotify rejected a freshly issued token")
            if not response.ok:
                raise SpotifyError(f"{path} returned {response.status_code}: {response.text[:200]}")
            return response
        raise AssertionError("unreachable")

    def _valid_token(self, force_refresh: bool) -> str:
        token = self._token
        if token is None:
            raise AuthRequired("no saved login. Run scripts/spotify_auth.py")
        if force_refresh or time.time() > token.expires_at - 60:
            body = request_token(self._id, self._secret,
                                 {"grant_type": "refresh_token", "refresh_token": token.refresh_token},
                                 self._session)
            token.access_token = body["access_token"]
            token.expires_at = time.time() + body.get("expires_in", 3600)
            token.refresh_token = body.get("refresh_token") or token.refresh_token
            try:
                self._store.save(token)
            except OSError as error:
                log.warning("token_save_failed", extra={"reason": str(error)})
            log.info("access_token_refreshed")
        return token.access_token


def parse_track(item: dict | None) -> Track | None:
    """Turn Spotify's track JSON into a Track. Podcasts return None."""
    if not item or item.get("type", "track") != "track":
        return None
    album = item.get("album") or {}
    images = sorted(album.get("images") or [], key=lambda i: i.get("width") or 0)
    # The smallest image still has more pixels than the panel does.
    art = next((i["url"] for i in images if (i.get("width") or 0) >= 64), images[0]["url"] if images else "")
    return Track(
        id=item.get("id") or item.get("uri") or item.get("name", ""),  # local files have no id
        name=item.get("name") or "",
        artist=", ".join(a["name"] for a in item.get("artists") or [] if a.get("name")),
        album=album.get("name") or "",
        duration_ms=int(item.get("duration_ms") or 0),
        art_url=art,
    )


class SpotifyPoller(PeriodicWorker):
    """Polls about once a second and announces new tracks to listeners."""

    name = "spotify"

    def __init__(self, client: SpotifyClient, state: PlaybackState, poll_seconds: float,
                 prefetch_next: bool, on_track: list[Callable[[Track, bool], None]]):
        super().__init__()
        self._client = client
        self._state = state
        self._poll_seconds = poll_seconds
        self._prefetch_next = prefetch_next
        self._on_track = on_track          # called with (track, is_prefetch)
        self._current_id: str | None = None
        self._peek_at = float("inf")
        self._failures = 0
        self.auth_required = threading.Event()

    def step(self) -> float:
        try:
            if self.auth_required.is_set() and not self._client.reload_token():
                return 30.0
            track, progress, playing, round_trip = self._client.currently_playing()
        except AuthRequired as error:
            if not self.auth_required.is_set():
                log.critical("spotify_login_needed", extra={"reason": str(error)})
            self.auth_required.set()
            return 30.0
        except RateLimited as error:
            log.warning("spotify_rate_limited", extra={"wait_s": error.retry_after, "reason": error.reason})
            return error.retry_after
        except SpotifyError as error:
            self._failures += 1
            wait = min(2.0 ** self._failures, 30.0)
            log.warning("spotify_poll_failed", extra={"reason": str(error), "retry_in_s": wait})
            return wait

        if self._failures or self.auth_required.is_set():
            log.info("spotify_connected")
        self._failures = 0
        self.auth_required.clear()
        self._state.apply_poll(track, progress, playing, round_trip)

        if track and track.id != self._current_id:
            self._start_track(track)
        if playing and time.monotonic() > self._peek_at:
            self._peek_at = float("inf")
            self._prefetch()
        return self._next_wait(track, progress, playing)

    def _start_track(self, track: Track) -> None:
        self._current_id = track.id
        self._peek_at = time.monotonic() + 5 if self._prefetch_next else float("inf")
        log.info("track_changed", extra={"track": track.name, "artist": track.artist})
        if self._client.login_age > REAUTH_WARNING_SECONDS:
            log.warning("spotify_login_expires_soon", extra={"days_old": round(self._client.login_age / 86400)})
        for listener in self._on_track:
            listener(track, False)

    def _prefetch(self) -> None:
        try:
            upcoming = self._client.next_in_queue()
        except SpotifyError as error:
            # Only a nicety. If this was a rate limit, the next poll will hit it and wait.
            log.info("queue_peek_failed", extra={"reason": str(error)})
            return
        if upcoming:
            for listener in self._on_track:
                listener(upcoming, True)

    def _next_wait(self, track: Track | None, progress: float, playing: bool) -> float:
        if track and playing:
            # Catch the track change right as it happens instead of up to a second late.
            remaining = (track.duration_ms - progress) / 1000 + 0.15
            return min(self._poll_seconds, max(remaining, 0.25))
        return self._poll_seconds
