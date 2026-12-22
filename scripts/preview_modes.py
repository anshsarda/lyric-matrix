#!/usr/bin/env python3
"""Render modes to PNG contact sheets, without a window or any hardware.

    python scripts/preview_modes.py --size 128x32 --mode koi_pond shark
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
from lyric_matrix.modes import Services                               # noqa: E402
from lyric_matrix.services.artwork import Artwork                     # noqa: E402


class SampleArt:
    def last(self) -> Artwork:
        return Artwork("x", "Paper Satellites", "The Placeholders", ((214, 60, 40), (240, 200, 120), (40, 40, 90)))

    def for_track(self, track_id: str) -> Artwork:
        return self.last()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--size", default="128x32")
    parser.add_argument("--mode", nargs="*", default=[])
    parser.add_argument("--at", nargs="*", type=float, default=[1, 6, 14, 28, 50, 80], help="seconds to capture")
    parser.add_argument("--condition", default="rain", help="weather to show in weather_clock")
    parser.add_argument("--scale", type=int, default=6)
    parser.add_argument("--columns", type=int, default=2)
    parser.add_argument("--out", type=Path, default=Path("previews"))
    args = parser.parse_args()

    setup_logging("WARNING")
    width, height = (int(v) for v in args.size.split("x"))
    config = load_config(Path("no-such-file.yaml"))
    config.modes["weather_clock"]["force_condition"] = args.condition
    args.out.mkdir(parents=True, exist_ok=True)

    for mode in build_modes(config, width, height, Services(artwork=SampleArt())):
        if mode.priority > 0 or (args.mode and mode.name not in args.mode):
            continue
        mode.setup()
        canvas = Canvas(width, height)
        shots, clock, spent, frames = [], 0.0, 0.0, 0
        for moment in args.at:
            while clock < moment:
                started = time.perf_counter()
                canvas.clear()
                mode.update(1 / 30)
                mode.render(canvas)
                spent += time.perf_counter() - started
                frames += 1
                clock += 1 / 30
            shots.append(render_leds(canvas.px, args.scale))
        mode.teardown()
        save_sheet(shots, args.columns, args.out / f"{mode.name}_{args.size}.png")
        print(f"{mode.name:15} {spent / frames * 1000:5.2f} ms per frame")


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
