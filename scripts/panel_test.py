#!/usr/bin/env python3
"""First-light test. Shows one simple pattern at a time and says what to look for.

On the Pi:        sudo .venv/bin/python scripts/panel_test.py
On a computer:    python scripts/panel_test.py --sim

scripts/setup_panels.py runs these patterns for you and fixes settings as it goes.
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.canvas import Canvas          # noqa: E402
from lyric_matrix.config import load_config     # noqa: E402
from lyric_matrix.fonts import load_font        # noqa: E402

LEVEL = 90    # deliberately dim, so a first power-on draws little current


def solid(color):
    def draw(canvas: Canvas, t: float, cols: int) -> None:
        canvas.px[:] = color
    return draw


def panel_numbers(canvas: Canvas, t: float, cols: int) -> None:
    """A frame and number on each panel, with an arrow that should point up."""
    font = load_font("10x20")
    arrow = np.array([[0, 0, 1, 0, 0], [0, 1, 1, 1, 0], [1, 0, 1, 0, 1], [0, 0, 1, 0, 0], [0, 0, 1, 0, 0]], bool)
    for index, left in enumerate(range(0, canvas.width, cols)):
        color = [(0, 90, 0), (0, 40, 110), (100, 60, 0), (80, 0, 80)][index % 4]
        canvas.px[0, left:left + cols] = canvas.px[-1, left:left + cols] = color
        canvas.px[:, left] = canvas.px[:, left + cols - 1] = color
        canvas.text(font, str(index + 1), left + cols // 2 - 12, canvas.height // 2 - 10, (LEVEL, LEVEL, LEVEL))
        canvas.mask(arrow, left + cols // 2 + 4, canvas.height // 2 - 3, (LEVEL, 0, 0))


def row_sweep(canvas: Canvas, t: float, cols: int) -> None:
    canvas.px[int(t * 8) % canvas.height] = LEVEL


def column_sweep(canvas: Canvas, t: float, cols: int) -> None:
    canvas.px[:, int(t * 24) % canvas.width] = LEVEL


def ramps(canvas: Canvas, t: float, cols: int) -> None:
    ramp = np.linspace(0, 160, canvas.width)
    for i in range(4):
        band = slice(i * canvas.height // 4, (i + 1) * canvas.height // 4)
        channels = [i] if i < 3 else [0, 1, 2]
        for c in channels:
            canvas.px[band, :, c] = ramp


STEPS = [
    ("RED", 4, solid((LEVEL, 0, 0)), "Every pixel red. Green or blue here means hardware.rgb_sequence is wrong."),
    ("GREEN", 4, solid((0, LEVEL, 0)), "Every pixel green."),
    ("BLUE", 4, solid((0, 0, LEVEL)), "Every pixel blue."),
    ("PANELS", 10, panel_numbers, "1 is on the left, 2 on the right, arrows point up, and frames touch all four edges."),
    ("ROWS", 5, row_sweep, "One line moves down smoothly. Two lines, or jumps, mean a wrong rows or address setting."),
    ("COLUMNS", 6, column_sweep, "One line moves right, crossing between panels with no jump."),
    ("RAMPS", 8, ramps, "Smooth fades with no flicker. Speckles mean gpio_slowdown should go up."),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sim", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--only", choices=[step[0] for step in STEPS], help="show one pattern until stopped")
    parser.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                        help="try a setting without saving it, like hardware.gpio_slowdown=3")
    args = parser.parse_args()
    # Stop cleanly on SIGTERM too, so the panels are never left with rows lit.
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    config = load_config(args.config, args.set)
    config.display["brightness"] = min(config.display.brightness, 40)
    panel = config.display
    if args.sim:
        from lyric_matrix.display.simulator import SimulatorDisplay
        display = SimulatorDisplay(panel.cols * panel.chain, panel.rows * panel.parallel)
    else:
        from lyric_matrix.display.hardware import HardwareDisplay
        display = HardwareDisplay(config)

    steps = [(n, float("inf"), d, e) for n, _, d, e in STEPS if n == args.only] or STEPS
    canvas = Canvas(display.width, display.height)
    try:
        for name, seconds, draw, expect in steps:
            print(f"{name:8} {expect}")
            started = time.monotonic()
            while (t := time.monotonic() - started) < seconds:
                canvas.clear()
                draw(canvas, t, panel.cols)
                display.show(canvas.px)
                if "quit" in display.events():
                    return
                time.sleep(1 / 60)
        print("Done. If all of that matched, the hardware is good.")
    except KeyboardInterrupt:
        pass
    finally:
        display.close()


if __name__ == "__main__":
    main()
