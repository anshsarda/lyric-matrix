"""Command line entry point: python -m lyric_matrix --sim"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .app import App
from .config import ConfigError, load_config
from .display import Display, MemoryDisplay
from .logs import setup_logging


def parse_size(text: str) -> tuple[int, int]:
    try:
        width, height = (int(v) for v in text.lower().split("x"))
        if not (16 <= width <= 512 and 16 <= height <= 256):
            raise ValueError
        return width, height
    except ValueError:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, like 128x32") from None


def main() -> None:
    parser = argparse.ArgumentParser(prog="lyric_matrix", description="LED matrix lyrics and ambient display")
    parser.add_argument("--config", type=Path, help="path to config.yaml")
    parser.add_argument("--sim", action="store_true", help="draw in a window instead of on panels")
    parser.add_argument("--demo", action="store_true", help="pretend Spotify is playing. No account needed")
    parser.add_argument("--mode", default="", help="show only this mode")
    parser.add_argument("--size", type=parse_size, help="simulator size, like 64x64")
    parser.add_argument("--scale", type=int, default=0, help="simulator pixels per LED")
    parser.add_argument("--headless", action="store_true", help="run with no output, for testing")
    parser.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                        help="override one setting for this run, like spotify.show=title")
    parser.add_argument("--seconds", type=float, default=0, help="stop after this long")
    args = parser.parse_args()

    setup_logging()
    try:
        config = load_config(args.config, args.set)
    except ConfigError as error:
        sys.exit(f"Config problem: {error}")
    setup_logging(config.logging.level, config.logging.format)

    panel = config.display
    width, height = args.size or (panel.cols * panel.chain, panel.rows * panel.parallel)
    display: Display
    if args.headless:
        display = MemoryDisplay(width, height)
    elif args.sim:
        from .display.simulator import KEYS_HELP, SimulatorDisplay
        display = SimulatorDisplay(width, height, args.scale)
        print(KEYS_HELP)
    else:
        try:
            from .display.hardware import HardwareDisplay
            display = HardwareDisplay(config)
        except ImportError:
            sys.exit("The rgbmatrix library is not installed. On the Pi, run scripts/install_pi.sh.\n"
                     "On a computer, add --sim to use the simulator.")
    App(config, display, demo=args.demo, only_mode=args.mode).run(args.seconds)


if __name__ == "__main__":
    main()
