#!/usr/bin/env python3
"""Render modes to PNG contact sheets, without a window or any hardware.

    python scripts/preview_modes.py --mode koi_pond shark
    python scripts/preview_modes.py --overview docs/preview.png      the picture in the README
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.app import build_modes                              # noqa: E402
from lyric_matrix.canvas import Canvas                                # noqa: E402
from lyric_matrix.config import load_config                           # noqa: E402
from lyric_matrix.display.simulator import render_leds                # noqa: E402
from lyric_matrix.logs import setup_logging                           # noqa: E402
from lyric_matrix.modes import Mode, Services                         # noqa: E402
from lyric_matrix.services.artwork import Artwork                     # noqa: E402
from lyric_matrix.services.demo import SONGS                          # noqa: E402
from lyric_matrix.services.playback import PlaybackState              # noqa: E402


class SampleArt:
    def last(self) -> Artwork:
        return Artwork(colors=((214, 60, 40), (240, 200, 120), (40, 40, 90)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", nargs="*", default=[])
    parser.add_argument("--at", nargs="*", type=float, default=[1, 6, 14, 28, 50, 80], help="seconds to capture")
    parser.add_argument("--condition", default="rain", help="weather to show in weather_clock")
    parser.add_argument("--scale", type=int, default=6)
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("previews"))
    parser.add_argument("--overview", type=Path, help="write one picture with every mode instead")
    args = parser.parse_args()

    setup_logging("WARNING")
    config = load_config(Path("no-such-file.yaml"))
    config.modes["weather_clock"]["force_condition"] = args.condition
    playback = PlaybackState()
    songs = [song for song, _ in SONGS]
    playback.apply_poll(songs[0], 12_000, True)
    modes = build_modes(config, config.display.cols, config.display.rows, Services(playback, SampleArt()))
    if args.overview:
        shots = []
        for song in songs[:2]:
            playback.apply_poll(song, 12_000, True)
            shots += capture(modes[-1], [1], args.scale)[0]
        for mode in modes[:-1]:
            shots += capture(mode, [28 if mode.name == "cassette" else 14], args.scale)[0]
        save_sheet(shots, args.columns, args.overview)
        return

    args.out.mkdir(parents=True, exist_ok=True)
    for mode in modes:
        if args.mode and mode.name not in args.mode:
            continue
        shots, cost = capture(mode, args.at, args.scale)
        save_sheet(shots, args.columns, args.out / f"{mode.name}.png")
        print(f"{mode.name:15} {cost:5.2f} ms per frame")


def capture(mode: Mode, moments: list[float], scale: int) -> tuple[list[np.ndarray], float]:
    """Run a mode and take pictures at these times. Also returns the milliseconds each frame took."""
    mode.setup()
    canvas = Canvas(mode.width, mode.height)
    shots, clock, spent, frames = [], 0.0, 0.0, 0
    for moment in moments:
        while clock < moment:
            started = time.perf_counter()
            canvas.clear()
            mode.update(1 / 30)
            mode.render(canvas)
            spent += time.perf_counter() - started
            frames += 1
            clock += 1 / 30
        shots.append(render_leds(canvas.px, scale))
    mode.teardown()
    return shots, spent / frames * 1000


def save_sheet(shots: list[np.ndarray], columns: int, path: Path) -> None:
    gap = 8
    h, w = shots[0].shape[:2]
    rows = -(-len(shots) // columns)
    sheet = np.full((rows * (h + gap) + gap, columns * (w + gap) + gap, 3), 40, np.uint8)
    for i, shot in enumerate(shots):
        y, x = gap + i // columns * (h + gap), gap + i % columns * (w + gap)
        sheet[y:y + h, x:x + w] = shot
    Image.fromarray(sheet).save(path)


if __name__ == "__main__":
    main()
