import time

import numpy as np

from lyric_matrix.manager import ModeManager
from lyric_matrix.modes.base import Mode, Services


def make(name, priority=0, color=(10, 10, 10), dwell=5.0):
    """A mode for tests. The class has no `name`, which keeps it out of the real registry."""
    class Fake(Mode):
        def __init__(self):
            super().__init__(8, 8, Services(), {}, None, None, dwell)
            self.ready, self.fail_in, self.log = True, "", []

        def can_run(self):
            return self.ready

        def setup(self):
            self.log.append("setup")
            if self.fail_in == "setup":
                raise RuntimeError("setup")

        def update(self, dt):
            if self.fail_in == "update":
                raise RuntimeError("update")

        def render(self, canvas):
            canvas.px[:] = color

        def teardown(self):
            self.log.append("teardown")

    mode = Fake()
    mode.name, mode.priority = name, priority
    return mode


def run(manager, clock, seconds, dt=0.05):
    for _ in range(round(seconds / dt)):
        clock.now += dt
        frame = manager.tick(dt)
        time.sleep(0.0008)     # let the setup threads work
    return frame


def build(config, clock, *modes):
    config.transitions["seconds"] = 0.5
    config.transitions["music_seconds"] = 0.2
    return ModeManager(8, 8, list(modes), config, clock)


def test_rotates_in_order_and_skips_unavailable(config, clock):
    a, b, c = make("a"), make("b"), make("c")
    b.ready = False
    manager = build(config, clock, a, b, c)
    run(manager, clock, 2)
    assert manager.current is a
    run(manager, clock, 5)
    assert manager.current is c
    assert a.log == ["setup", "teardown"] and b.log == []


def test_priority_mode_preempts_and_hands_back(config, clock):
    a, b, song = make("a", dwell=60), make("b", dwell=60), make("song", priority=100)
    song.ready = False
    manager = build(config, clock, a, b, song)
    run(manager, clock, 2)
    song.ready = True
    run(manager, clock, 0.8)
    assert manager.current is song
    run(manager, clock, 30)
    assert manager.current is song          # it has no dwell limit
    song.ready = False
    run(manager, clock, 1.5)
    assert manager.current is b


def test_priority_mode_interrupts_a_transition(config, clock):
    a, b, song = make("a"), make("b"), make("song", priority=100)
    song.ready = False
    manager = build(config, clock, a, b, song)
    config.transitions["seconds"] = 10
    run(manager, clock, 2)
    run(manager, clock, 14)
    manager.skip()
    run(manager, clock, 1)
    assert manager.incoming is not None
    song.ready = True
    run(manager, clock, 1)
    assert manager.current is song


def test_resume_during_the_fade_out(config, clock):
    a, song = make("a", dwell=60), make("song", priority=100)
    manager = build(config, clock, a, song)
    run(manager, clock, 1)
    song.ready = False
    run(manager, clock, 0.2)
    song.ready = True
    run(manager, clock, 2)
    assert manager.current is song


def test_crashes_are_contained(config, clock):
    for where in ("setup", "update"):
        bad, good = make("bad"), make("good", color=(50, 60, 70))
        bad.fail_in = where
        manager = build(config, clock, bad, good)
        frame = run(manager, clock, 3)
        assert manager.current is good
        assert tuple(frame[0, 0]) == (50, 60, 70)


def test_crashed_mode_returns_after_quarantine(config, clock):
    bad, good = make("bad"), make("good")
    bad.fail_in = "update"
    manager = build(config, clock, bad, good)
    run(manager, clock, 3)
    bad.fail_in = ""
    clock.now += 61
    run(manager, clock, 8)
    assert "teardown" in good.log and manager.current is bad


def test_everything_broken_still_draws(config, clock):
    bad = make("bad")
    bad.fail_in = "update"
    frame = run(build(config, clock, bad), clock, 2)
    assert frame.shape == (8, 8, 3) and frame.dtype == np.uint8


def test_single_mode_stays(config, clock):
    only = make("only", dwell=1)
    manager = build(config, clock, only)
    run(manager, clock, 5)
    assert manager.current is only and only.log == ["setup"]


def music(config, clock):
    a, b, song = make("a"), make("b"), make("song", priority=100)
    manager = build(config, clock, a, b, song)
    run(manager, clock, 1)
    assert manager.current is song
    return manager, a, b, song


def test_skip_leaves_the_song_and_auto_brings_it_back(config, clock):
    manager, a, b, song = music(config, clock)
    manager.skip()
    run(manager, clock, 1)
    assert manager.current is a
    manager.skip()
    run(manager, clock, 1)
    assert manager.current is b
    run(manager, clock, 5.5)
    assert manager.current is a       # still rotating, still no song
    manager.auto()
    run(manager, clock, 1)
    assert manager.current is song


def test_a_picked_screen_stays_through_music_and_dwell(config, clock):
    manager, a, b, song = music(config, clock)
    manager.show("b")
    run(manager, clock, 12)
    assert manager.current is b
    b.ready = False                   # it can no longer run, so do not go dark
    run(manager, clock, 1)
    assert manager.current is song
    b.ready = True
    run(manager, clock, 1)
    assert manager.current is b
    manager.skip()                    # next goes to the next screen, not to the song
    run(manager, clock, 1)
    assert manager.current is a
    manager.show("song")
    run(manager, clock, 1)
    assert manager.current is song
    manager.show("no such screen")
    run(manager, clock, 1)
    assert manager.current is song


def test_the_song_returns_by_itself_only_after_a_long_break(config, clock):
    manager, a, b, song = music(config, clock)
    manager.skip()
    run(manager, clock, 1)
    song.ready = False
    run(manager, clock, 60, dt=1)
    song.ready = True
    run(manager, clock, 1)
    assert manager.current is not song      # a short pause does not undo the choice
    song.ready = False
    run(manager, clock, 700, dt=2)
    song.ready = True
    run(manager, clock, 1)
    assert manager.current is song


def test_hidden_modes_leave_the_rotation_but_can_be_picked(config, clock):
    a, b, c = make("a"), make("b"), make("c")
    manager = build(config, clock, a, b, c)
    run(manager, clock, 1)
    manager.hide(["a", "b"])
    run(manager, clock, 1)
    assert manager.current is c       # leaves a hidden screen at once
    run(manager, clock, 12)
    assert manager.current is c
    manager.show("b")
    run(manager, clock, 1)
    assert manager.current is b
    manager.auto()
    manager.hide(["a", "b", "c"])     # hiding everything must not leave a dark board
    run(manager, clock, 1)
    seen = {manager.current.name for _ in range(20) if run(manager, clock, 1) is not None}
    assert seen == {"a", "b", "c"}


def test_next_without_music_does_not_keep_the_next_song_away(config, clock):
    a, b, song = make("a"), make("b"), make("song", priority=100)
    song.ready = False
    manager = build(config, clock, a, b, song)
    run(manager, clock, 1)
    manager.skip()
    run(manager, clock, 1)
    song.ready = True
    run(manager, clock, 1)
    assert manager.current is song
