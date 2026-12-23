"""Decides which mode is on screen, and survives modes that crash."""
from __future__ import annotations

import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np

from . import transitions
from .canvas import Canvas
from .config import Section
from .modes.base import Mode

log = logging.getLogger(__name__)

FIRST_QUARANTINE = 60.0
LONGEST_QUARANTINE = 3600.0
START_OVER = 12 * 3600.0     # a mode left on for days loses precision in its clock, and would start to stutter
MUSIC_GAP = 600.0     # after this long with no music, the next song may take over again


class ModeManager:
    """Call tick(dt) once per frame. It returns the finished frame.

    There are up to three modes in play: `current` is on screen, `preparing`
    is running setup() on a background thread, and `incoming` is being faded in.
    """

    def __init__(self, width: int, height: int, modes: list[Mode], config: Section, clock=time.monotonic):
        self._modes = {mode.name: mode for mode in modes}
        self._rotation = [mode.name for mode in modes if mode.priority == 0]
        self._transition_config = config.transitions
        self._clock = clock
        self._rng = np.random.default_rng()
        if config.rotation.shuffle:
            self._rng.shuffle(self._rotation)

        self._front, self._back = Canvas(width, height), Canvas(width, height)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="setup")

        self.current: Mode | None = None
        self.incoming: Mode | None = None
        self._preparing: tuple[Mode, Future] | None = None
        self._abandoned: list[tuple[Mode, Future]] = []

        self._elapsed = 0.0       # how long the current mode has been up
        self._since_setup = 0.0   # the same, but staying on for another turn does not reset it
        self._blend = 0.0         # progress of the running transition
        self._blend_seconds = 1.0
        self._blend_style = transitions.crossfade
        self._noise = np.zeros((height, width), np.float32)

        self._last_ambient = self._rotation[-1] if self._rotation else ""
        self._quarantine: dict[str, tuple[int, float]] = {}   # name -> (crashes, until)
        self._skip_requested = False
        self._hidden: set[str] = set(config.rotation.skip)
        self.pinned = ""          # a screen someone picked. It stays until auto()
        self.browsing = False     # someone moved off the song, so keep it away
        self._music_at = float("-inf")
        self.locked = ""          # like pinned, but from the command line, and it never falls back to another

    # ---- public ---------------------------------------------------------

    def tick(self, dt: float) -> np.ndarray:
        self._finish_preparing()
        self._choose()
        return self._draw(dt)

    def skip(self) -> None:
        """Move to the next ambient mode now, even from a song."""
        self.pinned = self.locked = ""
        self.browsing = any(m.priority > 0 and self._usable(m) for m in self._modes.values())
        self._skip_requested = True

    def show(self, name: str) -> None:
        """Stay on one screen until skip() or auto(). Picking the song is the same as auto()."""
        if name in self._rotation:
            self.pinned, self.locked = name, ""
            self._skip_requested = False
        elif name in self._modes:
            self.auto()

    def auto(self) -> None:
        """Back to normal: the song while music plays, otherwise the rotation."""
        self.pinned, self.locked, self.browsing = "", "", False

    def hide(self, names: list[str]) -> None:
        """Leave these out of the rotation. They can still be picked with show()."""
        self._hidden = set(names)
        target = self._target()
        if target is not None and target.name in self._hidden and not self.pinned:
            self._skip_requested = True

    @property
    def modes(self) -> list[Mode]:
        return list(self._modes.values())

    @property
    def screens(self) -> list[str]:
        """Every screen someone can pick, the song first."""
        return [m.name for m in self._modes.values() if m.priority > 0] + list(self._rotation)

    @property
    def showing(self) -> str:
        """The screen we are on, or heading for."""
        target = self._target()
        return target.name if target else ""

    def close(self) -> None:
        for mode in (self.current, self.incoming):
            if mode:
                self._teardown(mode)
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ---- deciding what should be on screen ------------------------------

    def _choose(self) -> None:
        wanted = self._wanted()
        if wanted is None:
            return
        target = self._target()
        if target is not None and target.name == wanted.name:
            return
        urgent = wanted.priority > 0 or self.current is None
        if self.incoming and not urgent:
            return    # let the running transition finish first
        if self._preparing:
            if not urgent:
                return
            self._abandoned.append(self._preparing)
            self._preparing = None
        if any(mode is wanted for mode, _ in self._abandoned) or wanted is self.current:
            return    # its last setup() or its last appearance is not finished yet
        if wanted.priority == 0:
            self._last_ambient = wanted.name
            self._skip_requested = False
        self._preparing = (wanted, self._pool.submit(wanted.setup))

    def _target(self) -> Mode | None:
        """The mode we are already heading for."""
        preparing = self._preparing      # the phone page asks from another thread, so look only once
        if preparing:
            return preparing[0]
        return self.incoming or self.current

    def _wanted(self) -> Mode | None:
        if self.locked:
            mode = self._modes[self.locked]
            return mode if self._usable(mode) else None

        priority = [m for m in self._modes.values() if m.priority > 0 and self._usable(m)]
        if priority:
            self._music_at = self._clock()
        elif self._clock() - self._music_at > MUSIC_GAP:
            self.browsing = False

        if self.pinned and self._usable(self._modes[self.pinned]):
            return self._modes[self.pinned]
        if priority and not self.browsing:
            return max(priority, key=lambda m: m.priority)

        target = self._target()
        if target is None or target.priority > 0:
            return self._next_ambient()
        expired = target is self.current and self._elapsed >= target.dwell
        if self._skip_requested or expired or not self._usable(target):
            return self._next_ambient()
        return target

    def _next_ambient(self) -> Mode | None:
        """The next usable mode after the last ambient one, wrapping around."""
        if not self._rotation:
            return None
        start = self._rotation.index(self._last_ambient) + 1
        order = self._rotation[start:] + self._rotation[:start]
        # Hidden modes go last, so they only run when nothing else can.
        for name in sorted(order, key=lambda name: name in self._hidden):
            mode = self._modes[name]
            if self._usable(mode):
                if mode is self.current:
                    self._elapsed = 0.0    # nothing else can run, so stay
                    self._skip_requested = False
                return mode
        return None

    def _usable(self, mode: Mode) -> bool:
        _, until = self._quarantine.get(mode.name, (0, 0.0))
        if self._clock() < until:
            return False
        try:
            return bool(mode.can_run())
        except Exception:
            self._crashed(mode, "can_run")
            return False

    # ---- starting and finishing modes -----------------------------------

    def _finish_preparing(self) -> None:
        still_running = []
        for mode, future in self._abandoned:
            if future.done():
                self._teardown(mode)
            else:
                still_running.append((mode, future))
        self._abandoned = still_running

        if not self._preparing or not self._preparing[1].done():
            return
        mode, future = self._preparing
        self._preparing = None
        if future.exception():
            self._crashed(mode, "setup", future.exception())
            return
        if self.incoming:
            self._promote()    # an urgent mode cuts a running transition short
        self.incoming = mode
        self._blend = 0.0
        style = self._transition_config.style
        seconds = self._transition_config.seconds
        if mode.priority > 0:
            seconds = self._transition_config.music_seconds
            style = "crossfade" if style != "cut" else style
        self._blend_seconds = max(seconds, 0.001)
        self._blend_style = transitions.pick(style, self._rng)
        self._noise = self._rng.random(self._noise.shape, dtype=np.float32)
        log.info("mode_started", extra={"mode": mode.name})

    def _promote(self) -> None:
        """The incoming mode takes over the screen."""
        if self.current:
            self._teardown(self.current)
        self.current, self.incoming = self.incoming, None
        self._elapsed = self._since_setup = 0.0

    def _teardown(self, mode: Mode) -> None:
        try:
            mode.teardown()
        except Exception:
            log.exception("mode_teardown_failed", extra={"mode": mode.name})

    def _crashed(self, mode: Mode, where: str, error: BaseException | None = None) -> None:
        crashes = self._quarantine.get(mode.name, (0, 0.0))[0] + 1
        pause = min(FIRST_QUARANTINE * 2 ** (crashes - 1), LONGEST_QUARANTINE)
        self._quarantine[mode.name] = (crashes, self._clock() + pause)
        log.error("mode_crashed", exc_info=error or True,
                  extra={"mode": mode.name, "where": where, "crashes": crashes, "skipped_for_s": pause})

    # ---- drawing --------------------------------------------------------

    def _draw(self, dt: float) -> np.ndarray:
        self._elapsed += dt
        self._since_setup += dt
        if self.current and self.current.priority == 0 and self._since_setup > START_OVER:
            self._start_over(self.current)
        if self.current and not self._run(self.current, self._front, dt):
            self.current = None
            self._front.clear()
        if self.incoming and not self._run(self.incoming, self._back, dt):
            self.incoming = None
        if not self.incoming:
            return self._front.px if self.current else self._idle_frame()

        self._blend += dt / self._blend_seconds
        if self._blend >= 1.0:
            self._promote()
            self._front, self._back = self._back, self._front
            return self._front.px
        old = self._front.px if self.current else np.zeros_like(self._front.px)
        return self._blend_style(old, self._back.px, self._blend, self._noise)

    def _start_over(self, mode: Mode) -> None:
        self._since_setup = 0.0
        self._teardown(mode)
        try:
            mode.setup()
        except Exception:
            self._crashed(mode, "setup")
            self.current = None

    def _run(self, mode: Mode, canvas: Canvas, dt: float) -> bool:
        """Run one frame. On a crash, clean up and return False."""
        try:
            canvas.clear()
            mode.update(dt)
            mode.render(canvas)
            return True
        except Exception:
            self._crashed(mode, "frame")
            self._teardown(mode)
            return False

    def _idle_frame(self) -> np.ndarray:
        """Shown only when no mode can run: one dim pulsing dot, proof of life."""
        self._front.clear()
        pulse = 40 + 30 * np.sin(self._clock() * 2)
        self._front.px[-1, -1] = int(pulse)
        return self._front.px
