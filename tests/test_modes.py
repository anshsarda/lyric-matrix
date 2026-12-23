"""Every mode draws something and keeps moving."""
import time

import numpy as np
import pytest

from lyric_matrix.app import App, build_modes
from lyric_matrix.canvas import Canvas
from lyric_matrix.display import MemoryDisplay
from lyric_matrix.modes import Services, discover
from lyric_matrix.services.playback import PlaybackState, Track

SIZE = (64, 32)
AMBIENT = ["vinyl", "shark", "jupiter", "cassette", "lava_lamp", "koi_pond", "fire", "starfield", "aurora", "weather_clock"]


def test_all_modes_are_found():
    assert set(AMBIENT) | {"now_playing"} <= set(discover())


@pytest.mark.parametrize("name", AMBIENT)
def test_ambient_mode(config, name):
    config.modes["weather_clock"]["force_condition"] = "thunder"
    mode = next(m for m in build_modes(config, *SIZE, Services()) if m.name == name)
    for _ in range(2):              # a mode gets reused, so go around twice
        mode.setup()
        canvas, frames = Canvas(*SIZE), []
        for i in range(240):
            canvas.clear()
            mode.update(1 / 20)
            mode.render(canvas)
            if i % 60 == 59:
                frames.append(canvas.px.copy())
        mode.teardown()
        assert all(f.any() for f in frames)
        assert any(not np.array_equal(frames[0], f) for f in frames[1:])


def now_playing(config, clock, name="Song", artist="Someone"):
    playback = PlaybackState(clock)
    playback.apply_poll(Track("x", name, artist, "Album", 60_000), 30_000, True)
    mode = next(m for m in build_modes(config, *SIZE, Services(playback)) if m.priority > 0)
    mode.setup()
    mode.update(0.01)
    return mode, playback


def draw(mode):
    canvas = Canvas(*SIZE)
    mode.render(canvas)
    return canvas.px


@pytest.mark.parametrize("title, height, rows", [
    ("Hello", 18, ["Hello"]), ("Yesterday", 10, ["Yesterday"]), ("Paper Satellites", 10, ["Paper", "Satellites"]),
    ("Bohemian Rhapsody", 10, ["Bohemian", "Rhapsody"]), ("Supercalifragilistic", 10, ["Supercalifragilistic"]),
    ("Sixty Frames a Second", 10, ["Sixty Frames a Second"]), ("", 18, [""])])
def test_titles_are_as_large_as_they_fit(config, clock, title, height, rows):
    font, shown = now_playing(config, clock, title)[0]._title
    assert (font.height, shown) == (height, rows)


@pytest.mark.parametrize("title", ["Hello", "Yesterday", "Paper Satellites", "Sixty Frames a Second Is a Story"])
@pytest.mark.parametrize("artist", ["Adele", "The Placeholders", "A Long List, Of Several, Different Artists"])
def test_title_and_artist_never_touch_or_get_cut(config, clock, title, artist):
    px = draw(now_playing(config, clock, title, artist)[0])
    lavender = np.flatnonzero((px == (190, 160, 255)).all(axis=2).any(axis=1))
    blue = np.flatnonzero((px[:-1] == (30, 60, 220)).all(axis=2).any(axis=1))
    assert 0 <= lavender[0] and lavender[-1] < blue[0] and blue[-1] < 30
    assert px[-1, :32].any(axis=1).all() and not px[-1, 32:].any()       # half way through the song


def test_long_titles_scroll_all_the_way_through(config, clock):
    mode, _ = now_playing(config, clock, "Sixty Frames a Second Is a Story")
    first = draw(mode)
    mode.update(1.4)
    assert (draw(mode) == first).all()        # holds still long enough to start reading
    seen = set()
    for _ in range(400):
        mode.update(0.05)
        seen.add(draw(mode).tobytes())
    assert first.tobytes() in seen and len(seen) > 100


def test_a_new_song_replaces_the_old_one(config, clock):
    mode, playback = now_playing(config, clock, "Hello")
    playback.apply_poll(Track("y", "Goodbye", "Someone", "Album", 60_000), 0, True)
    mode.update(0.01)
    assert mode._title[1] == ["Goodbye"]


def test_song_ends_after_the_grace_period_or_when_stale(config, clock):
    mode, playback = now_playing(config, clock)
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
    display = MemoryDisplay(*SIZE)
    app = App(config, display, demo=True)
    app._workers = [app._demo]
    app._demo._resume_at = time.monotonic() + 1
    app.run(max_seconds=4)
    assert app.manager.current.name == "now_playing"
    assert display.frame.any() and display.brightness == 60
