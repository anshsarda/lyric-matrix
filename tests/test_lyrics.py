import time
from concurrent.futures import ThreadPoolExecutor

import requests

from lyric_matrix.services.lyrics import (LrclibProvider, Lyrics, LyricsCache, LyricsService, _TITLE_NOISE, parse_lrc)
from lyric_matrix.services.playback import Track

SONG = Track("abc123", "Song - Remastered 2011", "Artist, Guest", "Album", 180_000)


def test_parse_formats():
    assert parse_lrc("[00:01.50]a\n[00:02.5]b\n[01:03]c\n[00:04.123]d") == (
        (1500, "a"), (2500, "b"), (4123, "d"), (63000, "c"))


def test_parse_repeats_metadata_blanks_and_offset():
    text = "[ar:Someone]\n[offset:+500]\n[00:10.00][00:20.00]again\n[00:15.00]\nno stamp"
    assert parse_lrc(text) == ((9500, "again"), (14500, ""), (19500, "again"))


def test_index_at():
    lyrics = Lyrics(((1000, "a"), (2000, "b")))
    assert [lyrics.index_at(t) for t in (0, 1000, 1999, 2000, 99999)] == [-1, 0, 0, 1, 1]


def test_title_cleanup():
    cases = {"Song - Remastered 2011": "Song", "Song (feat. X)": "Song", "Song - Live at Y": "Song",
             "Song (Deluxe Edition)": "Song", "Live Forever": "Live Forever", "Alive - Part 2": "Alive - Part 2",
             "(I Can't Get No) Satisfaction": "(I Can't Get No) Satisfaction"}
    for title, expected in cases.items():
        assert _TITLE_NOISE.sub("", title).strip() == expected


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class FakeSession:
    def __init__(self, answers):
        self.headers, self.answers, self.calls = {}, answers, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.answers[url.rsplit("/", 1)[1]]


def test_search_fallback_picks_the_right_recording():
    results = [
        {"duration": 250, "syncedLyrics": "[00:01.00]wrong length"},
        {"duration": 181, "syncedLyrics": "[00:01.00]right"},
        {"duration": 180, "plainLyrics": "plain only"},
    ]
    session = FakeSession({"get": FakeResponse(404), "search": FakeResponse(200, results)})
    lyrics = LrclibProvider(session).fetch(SONG)
    assert lyrics.synced == ((1000, "right"),)
    assert session.calls[1][1] == {"track_name": "Song", "artist_name": "Artist"}


def test_wrong_length_sync_is_never_used():
    results = [{"duration": 186, "syncedLyrics": "[00:01.00]x", "plainLyrics": "x"}]
    session = FakeSession({"get": FakeResponse(404), "search": FakeResponse(200, results)})
    lyrics = LrclibProvider(session).fetch(SONG)
    assert not lyrics.synced and lyrics.plain == ("x",)


def test_cache_round_trip_and_odd_ids(tmp_path):
    cache = LyricsCache(tmp_path)
    lyrics = Lyrics(((1, "caf\u00e9"),), ("caf\u00e9",))
    cache.save(SONG, lyrics)
    assert cache.load(SONG.id) == lyrics
    local = Track("spotify:local:../../etc:x", "L", "", "", 1)
    cache.save(local, lyrics)
    assert cache.load(local.id) == lyrics
    assert all(p.parent == tmp_path for p in tmp_path.rglob("*"))


class CountingProvider:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def fetch(self, track):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def wait_until(check):
    end = time.time() + 3
    while not check() and time.time() < end:
        time.sleep(0.01)
    assert check()


def test_misses_are_cached_but_network_errors_are_not(tmp_path):
    with ThreadPoolExecutor(2) as pool:
        cache = LyricsCache(tmp_path)
        nothing = CountingProvider(None)
        service = LyricsService(nothing, cache, pool)
        service.request(SONG)
        wait_until(lambda: service.get(SONG.id) is not None)
        assert not service.get(SONG.id)
        assert cache.load(SONG.id) is not None

        other = Track("zzz", "x", "y", "z", 1)
        broken = CountingProvider(requests.ConnectionError("down"))
        service = LyricsService(broken, cache, pool)
        service.request(other)
        wait_until(lambda: other.id in service._retry_at)
        assert service.get(other.id) is None and cache.load(other.id) is None
        service.request(other)            # still inside the retry wait
        assert broken.calls == 1
