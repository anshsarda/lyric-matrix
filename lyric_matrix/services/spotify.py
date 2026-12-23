"""Spotify Web API: tokens, requests, and the polling thread."""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from ..files import save_text
from .playback import PlaybackState, Track
from .worker import PeriodicWorker

log = logging.getLogger(__name__)

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SCOPES = "user-read-currently-playing"
TIMEOUT = (3.05, 6)

# Refresh tokens expire six months after you authorize,
# and refreshing does not extend that. Warn a couple of weeks early.
REAUTH_WARNING_SECONDS = 165 * 24 * 3600

LOGIN_RETRY_SECONDS = 600     # a refused login is nearly always final, but Spotify has bad days too
LONGEST_WAIT = 24 * 3600
QUIET_AFTER = 300             # with no music for this long, ask less often
QUIET_POLL_SECONDS = 3.0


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
        except (OSError, ValueError, TypeError) as error:
            log.error("token_file_unreadable", extra={"path": str(self.path), "reason": str(error)})
            return None

    def save(self, token: Token) -> None:
        save_text(self.path, json.dumps(vars(token)), private=True)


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
    if not math.isfinite(retry_after):
        retry_after = 5.0
    try:
        reason = response.json()["error"].get("reason", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        reason = ""
    return RateLimited(min(max(retry_after, 1.0), LONGEST_WAIT), reason)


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
            newer = self._store.load()
            if newer and newer.authorized_at > token.authorized_at:
                token = self._token = newer      # send_to_pi.sh just brought a new login, so don't save over it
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
    art = next((i for i in images if (i.get("width") or 0) >= 64), images[0] if images else {}).get("url") or ""
    return Track(
        id=item.get("id") or item.get("uri") or item.get("name", ""),  # local files have no id
        name=item.get("name") or "Unknown song",
        artist=", ".join(a["name"] for a in item.get("artists") or [] if a and a.get("name")),
        album=album.get("name") or "",
        duration_ms=int(item.get("duration_ms") or 0),
        art_url=art,
    )


class SpotifyPoller(PeriodicWorker):
    """Polls about once a second and announces new tracks."""

    name = "spotify"

    def __init__(self, client: SpotifyClient, state: PlaybackState, poll_seconds: float,
                 on_track: Callable[[Track], None]):
        super().__init__()
        self._client = client
        self._state = state
        self._poll_seconds = poll_seconds
        self._on_track = on_track
        self._current_id: str | None = None
        self._failures = 0
        self._login_retry_at = 0.0
        self._quiet_since: float | None = None
        self.auth_required = threading.Event()
        self.problem = ""          # for the phone page

    def step(self) -> float:
        try:
            waiting = self.auth_required.is_set() and time.monotonic() < self._login_retry_at
            if waiting and not self._client.reload_token():
                return 30.0
            track, progress, playing, round_trip = self._client.currently_playing()
        except AuthRequired as error:
            if not self.auth_required.is_set():
                log.critical("spotify_login_needed", extra={"reason": str(error)})
            self.auth_required.set()
            self._login_retry_at = time.monotonic() + LOGIN_RETRY_SECONDS
            return 30.0
        except RateLimited as error:
            log.warning("spotify_rate_limited", extra={"wait_s": error.retry_after, "reason": error.reason})
            if error.retry_after > 60:
                self.problem = f"Spotify asked the board to wait {_in_words(error.retry_after)}. It will carry on by itself."
            return error.retry_after
        except SpotifyError as error:
            self._failures += 1
            wait = min(2.0 ** self._failures, 30.0)
            log.warning("spotify_poll_failed", extra={"reason": str(error), "retry_in_s": wait})
            if self._failures >= 4:
                self.problem = "The board can't reach Spotify right now. It keeps trying."
                if "returned 403" in str(error):
                    self.problem = "Spotify is refusing the board. Check that your Premium plan is still active."
            return wait

        if self._failures or self.auth_required.is_set():
            log.info("spotify_connected")
        self._failures = 0
        self.problem = ""
        self.auth_required.clear()
        self._state.apply_poll(track, progress, playing, round_trip)

        if track and track.id != self._current_id:
            self._start_track(track)
        return self._next_wait(track, progress, playing)

    def _start_track(self, track: Track) -> None:
        self._current_id = track.id
        log.info("track_changed", extra={"track": track.name, "artist": track.artist})
        if self._client.login_age > REAUTH_WARNING_SECONDS:
            log.warning("spotify_login_expires_soon", extra={"days_old": round(self._client.login_age / 86400)})
        self._on_track(track)

    def _next_wait(self, track: Track | None, progress: float, playing: bool) -> float:
        if track and playing:
            # Catch the track change right as it happens instead of up to a second late.
            remaining = (track.duration_ms - progress) / 1000 + 0.15
            self._quiet_since = None
            return min(self._poll_seconds, max(remaining, 0.25))
        now = time.monotonic()
        if self._quiet_since is None:
            self._quiet_since = now
        # Spotify limits how much an app may ask, and most of a day is silence.
        return self._poll_seconds if now - self._quiet_since < QUIET_AFTER else max(self._poll_seconds, QUIET_POLL_SECONDS)


def _in_words(seconds: float) -> str:
    return f"{math.ceil(seconds / 60)} minutes" if seconds < 5400 else f"about {round(seconds / 3600)} hours"
