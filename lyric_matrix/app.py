"""Wires everything together and runs the render loop."""
from __future__ import annotations

import logging
import os
import signal
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np

from .brightness import BrightnessSchedule, PowerLimiter
from .config import Section
from .display import Display
from .fonts import load_font
from .manager import ModeManager
from .modes import Mode, Services, discover
from .services.artwork import ArtworkService
from .services.demo import DemoLyrics, DemoPlayer
from .services.lyrics import PROVIDERS, LyricsCache, LyricsService
from .services.playback import PlaybackState
from .services.spotify import SpotifyClient, SpotifyPoller, TokenStore
from .services.weather import WeatherService

log = logging.getLogger(__name__)

MAX_STEP = 0.1          # after a stall, animations pause rather than leap
STATS_SECONDS = 60


class App:
    def __init__(self, config: Section, display: Display, demo: bool = False, only_mode: str = ""):
        self.config = config
        self.display = display
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="fetch")
        self._workers = []
        self._poller: SpotifyPoller | None = None
        self._demo: DemoPlayer | None = None

        services = self._build_services(demo)
        modes = build_modes(config, display.width, display.height, services, only_mode)
        self.manager = ModeManager(display.width, display.height, modes, config)
        self.manager.locked = only_mode

        self._schedule = BrightnessSchedule(config.display)
        self._limiter = PowerLimiter(config.display.chain * config.display.parallel,
                                     config.display.panel_amps, config.display.max_amps)
        self._brightness = 0
        self._brightness_offset = 0
        self._running = True

    def _build_services(self, demo: bool) -> Services:
        config, data = self.config, self.config.paths.data
        playback = PlaybackState()
        thumbnail = min(self.display.height, self.display.width)
        artwork = ArtworkService(self._pool, thumbnail, data / ("demo_album.json" if demo else "last_album.json"))
        weather = WeatherService(config.weather.latitude, config.weather.longitude, config.weather.units,
                                 config.weather.refresh_minutes)
        self._workers.append(weather)

        if demo:
            self._demo = DemoPlayer(playback, artwork, thumbnail)
            self._workers.append(self._demo)
            return Services(playback, DemoLyrics(), artwork, weather)

        lyrics = LyricsService(PROVIDERS[config.lyrics.provider](), LyricsCache(data / "lyrics"), self._pool)
        if config.spotify.enabled and config.spotify.client_id:
            store = TokenStore(data / "spotify_token.json")
            client = SpotifyClient(config.spotify.client_id, config.spotify.client_secret, store)
            listeners = [artwork.request] if config.spotify.show == "title" else [lyrics.request, artwork.request]
            self._poller = SpotifyPoller(client, playback, config.spotify.poll_seconds, config.lyrics.prefetch_next,
                                         on_track=listeners)
            self._workers.append(self._poller)
        else:
            log.warning("spotify_off", extra={"reason": "no client_id in config.yaml, or spotify.enabled is false"})
        return Services(playback, lyrics, artwork, weather)

    # ---- the loop -------------------------------------------------------

    def run(self, max_seconds: float = 0) -> None:
        signal.signal(signal.SIGTERM, lambda *_: self.stop())
        for worker in self._workers:
            worker.start()
        notify_systemd("READY=1")

        frame_time = 1 / self.config.display.fps
        started = last = time.monotonic()
        deadline = last + frame_time
        stats = FrameStats(last)
        try:
            while self._running:
                now = time.monotonic()
                dt, last = min(now - last, MAX_STEP), now
                self.frame(dt)
                stats.record(now, time.monotonic() - now)
                if max_seconds and now - started >= max_seconds:
                    break

                spare = deadline - time.monotonic()
                if spare > 0:
                    time.sleep(spare)
                    deadline += frame_time
                else:
                    deadline = time.monotonic() + frame_time   # running late, so don't try to catch up
        except KeyboardInterrupt:
            pass
        finally:
            self.close()

    def frame(self, dt: float) -> np.ndarray:
        """Produce and show one frame."""
        self._handle_keys()
        frame = self.manager.tick(dt)
        if self._poller and self._poller.auth_required.is_set():
            frame = self._mark_login_needed(frame)

        level = self._schedule.level_at(datetime.now()) + self._brightness_offset
        level = max(1, min(100, level))
        if level != self._brightness:
            self._brightness = level
            self.display.set_brightness(level)
        frame = self._limiter.apply(frame, level)
        self.display.show(frame)
        return frame

    def stop(self) -> None:
        self._running = False

    def close(self) -> None:
        notify_systemd("STOPPING=1")
        for worker in self._workers:
            worker.stop()
        self.manager.close()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.display.close()
        log.info("stopped")

    def _handle_keys(self) -> None:
        for event in self.display.events():
            if event == "quit":
                self.stop()
            elif event == "next":
                self.manager.skip()
            elif event == "play_pause" and self._demo:
                self._demo.toggle()
            elif event == "brighter":
                self._brightness_offset += 5
            elif event == "dimmer":
                self._brightness_offset -= 5

    @staticmethod
    def _mark_login_needed(frame: np.ndarray) -> np.ndarray:
        """Blink the top-right pixel red when Spotify needs a new login."""
        if time.monotonic() % 2 < 1:
            frame = frame.copy()
            frame[0, -1] = (255, 0, 0)
        return frame


def build_modes(config: Section, width: int, height: int, services: Services, only_mode: str = "") -> list[Mode]:
    """Create every enabled mode, in rotation order."""
    classes = discover()
    order = [name for name in config.rotation.order if name in classes]
    for name in config.rotation.order:
        if name not in classes:
            log.warning("unknown_mode_in_rotation", extra={"mode": name})
    order += sorted(name for name in classes if name not in order)
    if only_mode and only_mode not in classes:
        raise SystemExit(f"No mode called {only_mode!r}. Choose from: {', '.join(sorted(classes))}")

    main_font, small_font = load_font(config.fonts.main), load_font(config.fonts.small)
    modes = []
    for name in order:
        settings = dict(config.modes.get(name) or {})
        if not settings.pop("enabled", True) and name != only_mode:
            continue
        if classes[name].priority > 0:
            settings.setdefault("show", config.spotify.show)
            settings.setdefault("offset_ms", config.lyrics.offset_ms)
            settings.setdefault("pause_grace_seconds", config.spotify.pause_grace_seconds)
            settings.setdefault("stale_seconds", config.spotify.stale_seconds)
        dwell = float(settings.pop("dwell_seconds", config.rotation.dwell_seconds))
        try:
            modes.append(classes[name](width, height, services, settings, main_font, small_font, dwell))
        except Exception:
            log.exception("mode_create_failed", extra={"mode": name})
    log.info("modes_loaded", extra={"modes": ",".join(m.name for m in modes)})
    return modes


class FrameStats:
    """Logs frame timing once a minute, and pets the systemd watchdog."""

    def __init__(self, now: float):
        self._since = now
        self._pet_at = now
        self._work: list[float] = []

    def record(self, now: float, work: float) -> None:
        self._work.append(work)
        if now >= self._pet_at:
            notify_systemd("WATCHDOG=1")
            self._pet_at = now + 5
        if now - self._since >= STATS_SECONDS:
            work_ms = np.array(self._work) * 1000
            log.info("frame_stats", extra={
                "fps": round(len(self._work) / (now - self._since), 1),
                "avg_ms": round(float(work_ms.mean()), 1),
                "p99_ms": round(float(np.percentile(work_ms, 99)), 1),
            })
            self._since, self._work = now, []


def notify_systemd(message: str) -> None:
    """Tell systemd how we are doing. Does nothing when not run by systemd."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(message.encode(), address)
    except OSError as error:
        log.debug("systemd_notify_failed", extra={"reason": str(error)})
