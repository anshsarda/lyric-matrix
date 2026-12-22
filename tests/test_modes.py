"""Every mode, at every supported panel shape, draws something and keeps moving."""
import time

import numpy as np
import pytest

from lyric_matrix.app import App, build_modes
from lyric_matrix.canvas import Canvas
from lyric_matrix.display import MemoryDisplay
from lyric_matrix.fonts import load_font
from lyric_matrix.modes import Services, discover
from lyric_matrix.services.demo import DemoLyrics
from lyric_matrix.services.lyrics import Lyrics
from lyric_matrix.services.playback import PlaybackState, Track

SIZES = [(64, 32), (64, 64), (128, 32), (128, 64)]
AMBIENT = ["vinyl", "shark", "jupiter", "cassette", "lava_lamp", "koi_pond", "fire", "starfield", "aurora", "weather_clock"]


def test_all_modes_are_found():
    assert set(AMBIENT) | {"spotify_lyrics"} <= set(discover())


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("name", AMBIENT)
def test_ambient_mode(config, name, size):
    config.modes["weather_clock"]["force_condition"] = "thunder"
    mode = next(m for m in build_modes(config, *size, Services()) if m.name == name)
    for _ in range(2):              # a mode gets reused, so go around twice
        mode.setup()
        canvas, frames = Canvas(*size), []
        for i in range(240):
            canvas.clear()
            mode.update(1 / 20)
            mode.render(canvas)
            if i % 60 == 59:
                frames.append(canvas.px.copy())
        mode.teardown()
        assert all(f.any() for f in frames)
        assert any(not np.array_equal(frames[0], f) for f in frames[1:])


class OneSong:
    def __init__(self, lyrics):
        self.lyrics = lyrics

    def get(self, track_id):
        return self.lyrics

    def request(self, track, is_prefetch=False):
        pass


def lyrics_mode(config, size, lyrics, clock, position=0, name="A Very Long Song Title Indeed"):
    playback = PlaybackState(clock)
    playback.apply_poll(Track("x", name, "Artist", "Album", 60_000), position, True)
    services = Services(playback, OneSong(lyrics))
    mode = next(m for m in build_modes(config, *size, services) if m.priority > 0)
    mode.setup()
    return mode, playback


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("lyrics", [
    None, Lyrics(), Lyrics(instrumental=True), Lyrics(plain=("one line", "another much longer line of words here")),
    DemoLyrics().get("demo1"), Lyrics(((0, "\u3053\u3093\u306b\u3061\u306f"),)),
], ids=["loading", "none", "instrumental", "plain", "synced", "japanese"])
def test_lyrics_mode_every_fallback(config, clock, size, lyrics):
    mode, _ = lyrics_mode(config, size, lyrics, clock)
    canvas = Canvas(*size)
    assert mode.can_run()
    for _ in range(280):
        clock.now += 0.2
        canvas.clear()
        mode.update(0.2)
        mode.render(canvas)
        assert canvas.px.any()


def test_long_lines_finish_before_the_next_one(config, clock):
    text = "these are far too many words to fit on the panel at once"
    mode, _ = lyrics_mode(config, (64, 32), Lyrics(((0, text), (3000, "next"))), clock)
    width = load_font("6x10").width(text)
    assert mode._scroll_x(width, 0, 3000) == 1
    assert mode._scroll_x(width, 2700, 3000) + width <= 64


def test_lyrics_mode_ends_after_the_grace_period_or_when_stale(config, clock):
    mode, playback = lyrics_mode(config, (64, 32), Lyrics(), clock)
    playback.apply_poll(playback.snapshot().track, 100, False)
    clock.now += 2
    assert mode.can_run()
    clock.now += 2
    assert not mode.can_run()
    playback.apply_poll(playback.snapshot().track, 100, True)
    assert mode.can_run()
    clock.now += 13
    assert not mode.can_run()


def test_app_runs_end_to_end(config):
    display = MemoryDisplay(128, 32)
    app = App(config, display, demo=True)
    app._workers = [app._demo]
    app._demo._resume_at = time.monotonic() + 1
    app.run(max_seconds=4)
    assert app.manager.current.name == "spotify_lyrics"
    assert display.frame.any() and display.brightness == 60
