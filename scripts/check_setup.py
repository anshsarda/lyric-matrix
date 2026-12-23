#!/usr/bin/env python3
"""Check that this machine is ready, and say how to fix anything that is not.

    .venv/bin/python scripts/check_setup.py

Works on the Pi and on your computer. Does not touch the panels, so run it any time.
"""
from __future__ import annotations

import importlib.util
import logging
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.config import PROJECT_DIR, ConfigError, load_config                         # noqa: E402
from lyric_matrix.remote import local_address                                              # noqa: E402
from lyric_matrix.services.lyrics import PROVIDERS                                         # noqa: E402
from lyric_matrix.services.playback import Track                                          # noqa: E402
from lyric_matrix.services.spotify import AuthRequired, SpotifyClient, SpotifyError, TokenStore  # noqa: E402

SITES = {"Spotify": "https://api.spotify.com", "Weather (Open-Meteo)": "https://api.open-meteo.com"}
TEST_SONG = Track("", "Never Gonna Give You Up", "Rick Astley", "Whenever You Need Somebody", 213_000)


class Report:
    def __init__(self) -> None:
        self.problems = 0

    def check(self, ok: bool, name: str, detail: str = "", fix: str = "") -> bool:
        print(f"  {'ok ' if ok else 'FIX'}  {name}{f': {detail}' if detail else ''}")
        if not ok:
            self.problems += 1
            print(f"       -> {fix}")
        return ok

    def note(self, name: str, detail: str) -> None:
        print(f"  --   {name}: {detail}")


def output_of(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def throttle_problem(text: str) -> str:
    """Explain `vcgencmd get_throttled`, which prints something like throttled=0x50005."""
    try:
        bits = int(text.partition("=")[2], 16)
    except ValueError:
        return ""
    if bits & 0x1:
        return "the Pi's power supply is too weak right now"
    if bits & 0x10000:
        return "the Pi's power dipped too low since it started"
    if bits & 0x4 or bits & 0x40000:
        return "the Pi got too hot and slowed down"
    return ""


def check_pi(report: Report, model: str, port: int) -> None:
    print("\nRaspberry Pi")
    report.check("Pi 4" in model, "Model", model, "These settings are for a Pi 4. See the Pi 5 and Zero notes in docs/HARDWARE.md.")
    report.check(importlib.util.find_spec("rgbmatrix") is not None, "Panel library", "",
                 "Run ./scripts/install_pi.sh and look for the first error.")
    modules = Path("/proc/modules").read_text()
    report.check("snd_bcm2835" not in modules, "Onboard sound is off", "", "Run ./scripts/install_pi.sh, then sudo reboot.")
    report.check(output_of("systemctl", "get-default") != "graphical.target", "No desktop running", "",
                 "Use Raspberry Pi OS Lite. A desktop makes the panels flicker.")
    trouble = throttle_problem(output_of("vcgencmd", "get_throttled"))
    report.check(not trouble, "Power and temperature", trouble, "Use the official 5.1V 3A USB-C supply, and give the Pi some air.")
    report.note("Time zone", f"{time.strftime('%Z, %H:%M')}. If that is wrong: sudo raspi-config, Localisation")
    state = output_of("systemctl", "is-enabled", "lyric-matrix") or "not installed"
    report.note("Starts at boot", f"{state}, {output_of('systemctl', 'is-active', 'lyric-matrix') or 'unknown'} now")

    if report.check(output_of("sudo", "-nl", "/usr/bin/systemctl", "poweroff") != "", "Phone page can shut down the Pi", "",
                    "Run ./scripts/install_pi.sh again."):
        end = "" if port == 80 else f":{port}"
        report.note("On your phone", f"http://{socket.gethostname()}.local{end} or http://{local_address()}{end}")


def check_network(report: Report, config) -> None:
    print("\nInternet")
    for name, url in SITES.items():
        try:
            requests.head(url, timeout=6)      # any answer at all means it is reachable
            report.check(True, name)
        except requests.RequestException as error:
            report.check(False, name, type(error).__name__, "Check Wi-Fi. The ambient modes still work without it.")
    if config.spotify.show != "lyrics":
        return
    try:
        lyrics = PROVIDERS[config.lyrics.provider]().fetch(TEST_SONG)
        lines = len(lyrics.synced) if lyrics else 0
        report.check(lines > 0, "Lyrics", f"{lines} timed lines for a test song",
                     "The lyrics site answered but had nothing. Try again later.")
    except requests.RequestException as error:
        report.check(False, "Lyrics", type(error).__name__, "The lyrics site may be down. Try again later.")


def check_spotify(report: Report, config) -> None:
    print("\nSpotify")
    spotify = config.spotify
    if not spotify.enabled:
        report.note("Spotify", "turned off in config.yaml")
        return
    if not report.check(bool(spotify.client_id and spotify.client_secret), "App keys", "",
                        "Run scripts/spotify_auth.py on your computer. See 'Set up Spotify' in the README."):
        return
    store = TokenStore(config.paths.data / "spotify_token.json")
    if not report.check(store.load() is not None, "Saved login", "",
                        "Run scripts/spotify_auth.py on your computer, then send it over with "
                        "./scripts/send_to_pi.sh YOU@ledboard.local --push-login"):
        return
    try:
        track, _, playing, _ = SpotifyClient(spotify.client_id, spotify.client_secret, store).currently_playing()
    except AuthRequired as error:
        report.check(False, "Login works", str(error), "Run scripts/spotify_auth.py on your computer again, then send_to_pi.sh with --push-login.")
    except SpotifyError as error:
        report.check(False, "Login works", str(error), "Usually temporary. Try again in a minute.")
    else:
        now = f"{track.name} by {track.artist}{'' if playing else ' (paused)'}" if track else "nothing playing"
        report.check(True, "Login works", now)


def main() -> None:
    logging.basicConfig(level=logging.ERROR)
    report = Report()
    print("Config")
    try:
        config = load_config()
    except ConfigError as error:
        report.check(False, "config.yaml", str(error), "Fix that line and run this again.")
        sys.exit(1)
    report.check((PROJECT_DIR / "config.yaml").exists(), "config.yaml", "", "cp config.example.yaml config.yaml")
    panel = config.display
    report.note("Panels", f"{panel.cols * panel.chain}x{panel.rows * panel.parallel}, "
                          f"{config.hardware.gpio_mapping}, capped at {panel.max_amps} A")
    report.note("While music plays", f"shows {config.spotify.show}")

    model_file = Path("/proc/device-tree/model")
    model = model_file.read_text().strip("\0\n") if model_file.exists() else ""
    if "Raspberry Pi" in model:
        check_pi(report, model, config.remote.port)
    check_network(report, config)
    check_spotify(report, config)

    print(f"\n{report.problems} thing(s) to fix." if report.problems else "\nAll good.")
    sys.exit(1 if report.problems else 0)


if __name__ == "__main__":
    main()
