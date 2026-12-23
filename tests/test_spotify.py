import json
import stat
import time
from datetime import timedelta

import pytest
import requests

from lyric_matrix.services.playback import PlaybackState
from lyric_matrix.services.spotify import (AuthRequired, RateLimited, SpotifyClient, SpotifyPoller, Token, TokenStore,
                                           parse_track)

ITEM = {"id": "t1", "type": "track", "name": "Song", "duration_ms": 1000, "artists": [{"name": "A"}, {"name": "B"}],
        "album": {"name": "Alb", "images": [{"url": "big", "width": 640}, {"url": "small", "width": 64}]}}


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.content = b"" if body is None else json.dumps(body).encode()
        self.text = self.content.decode()
        self.ok = status < 400
        self.elapsed = timedelta(seconds=0.1)

    def json(self):
        if self._body is None:
            raise ValueError
        return self._body


class Session:
    def __init__(self, gets, posts=()):
        self.gets, self.posts, self.tokens_used, self.refreshes = list(gets), list(posts), [], 0

    def get(self, url, headers=None, timeout=None):
        self.tokens_used.append(headers["Authorization"])
        answer = self.gets.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def post(self, url, data=None, auth=None, timeout=None):
        self.refreshes += 1
        return self.posts.pop(0)


def client(tmp_path, session, expires_in=3600):
    store = TokenStore(tmp_path / "token.json")
    store.save(Token("refresh", "old", time.time() + expires_in, time.time()))
    return SpotifyClient("id", "secret", store, session), store


PLAYING = {"item": ITEM, "progress_ms": 500, "is_playing": True}


def test_401_refreshes_once_and_retries(tmp_path):
    session = Session([Response(401, {}), Response(200, PLAYING)],
                      [Response(200, {"access_token": "new", "expires_in": 3600, "refresh_token": "rotated"})])
    spotify, store = client(tmp_path, session)
    track, progress, playing, _ = spotify.currently_playing()
    assert (track.name, track.artist, track.art_url, progress, playing) == ("Song", "A, B", "small", 500, True)
    assert session.tokens_used == ["Bearer old", "Bearer new"]
    assert store.load().refresh_token == "rotated"
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_429_carries_retry_after(tmp_path):
    spotify, _ = client(tmp_path, Session([Response(429, {"error": {"reason": "QUOTA_EXCEEDED"}}, {"Retry-After": "17"})]))
    with pytest.raises(RateLimited) as caught:
        spotify.currently_playing()
    assert caught.value.retry_after == 17 and caught.value.reason == "QUOTA_EXCEEDED"


def test_expired_refresh_token_needs_a_login(tmp_path):
    spotify, _ = client(tmp_path, Session([], [Response(400, {"error": "invalid_grant"})]), expires_in=-5)
    with pytest.raises(AuthRequired):
        spotify.currently_playing()


def test_nothing_playing_and_podcasts(tmp_path):
    spotify, _ = client(tmp_path, Session([Response(204)]))
    assert spotify.currently_playing()[0] is None
    assert parse_track({"type": "episode", "name": "Podcast"}) is None


def poller(spotify, seen):
    return SpotifyPoller(spotify, PlaybackState(), 1.0, True, [lambda track, prefetch: seen.append((track.id, prefetch))])


def test_poller_waits_out_rate_limits_and_backs_off(tmp_path):
    session = Session([Response(429, None, {"Retry-After": "30"}), requests.ConnectionError(), requests.ConnectionError(),
                       Response(200, {**PLAYING, "progress_ms": 100})])
    seen = []
    worker = poller(client(tmp_path, session)[0], seen)
    assert worker.step() == 30
    assert worker.step() == 2
    assert worker.step() == 4
    assert worker.step() == 1.0
    assert seen == [("t1", False)]


def test_poller_recovers_after_new_login(tmp_path):
    session = Session([Response(200, PLAYING)], [Response(400, {"error": "invalid_grant"})])
    spotify, store = client(tmp_path, session, expires_in=-5)
    worker = poller(spotify, [])
    assert worker.step() == 30 and worker.auth_required.is_set()
    assert worker.step() == 30 and session.refreshes == 1      # does not hammer the token endpoint
    store.save(Token("fresh", "good", time.time() + 3600, time.time()))
    worker.step()
    assert not worker.auth_required.is_set()


@pytest.mark.parametrize("answer", [Response(200, None), Response(200, ["not", "an object"])], ids=["login page", "wrong shape"])
def test_a_wifi_login_page_is_retried_soon(tmp_path, answer):
    answer.content = b"<html>Welcome to the hotel Wi-Fi"
    spotify, _ = client(tmp_path, Session([answer, Response(200, PLAYING)]))
    state = PlaybackState()
    poller = SpotifyPoller(spotify, state, 1.0, False, [])
    assert poller.step() == 2.0
    poller.step()
    assert state.snapshot().is_playing
