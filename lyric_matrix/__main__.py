"""Command line entry point: python -m lyric_matrix --sim"""
from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

from .app import App
from .config import ConfigError, load_config
from .display import Display, MemoryDisplay
from .logs import setup_logging
from .remote import ShortName, listen, local_address, system_power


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
    parser.add_argument("--mode", default="", help="stay on this mode until you pick another")
    parser.add_argument("--size", type=parse_size, help="simulator size, like 64x64")
    parser.add_argument("--scale", type=int, default=0, help="simulator pixels per LED")
    parser.add_argument("--headless", action="store_true", help="run with no output, for testing")
    parser.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                        help="override one setting for this run, like spotify.show=title")
    parser.add_argument("--phone", action="store_true",
                        help="let phones on your Wi-Fi open the control page while using --sim")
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
    # On a computer, only that computer can open the control page unless you say --phone.
    on_board = not (args.sim or args.headless)
    host = "0.0.0.0" if on_board or args.phone else "127.0.0.1"
    listener = listen(host, config.remote.port) if config.remote.enabled else None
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

    if on_board:
        name = f"{socket.gethostname()}.local"
        App(config, display, args.demo, args.mode, listener, name, system_power).run(args.seconds)
    elif args.phone and listener:
        port = listener.getsockname()[1]
        short = ShortName(port)
        end = "" if port == 80 else f":{port}"
        print("\nOn your phone, on the same Wi-Fi, scan the code in the window or open  "
              + "  or  ".join(f"http://{address}{end}" for address in (short.name, local_address()) if address) + "\n")
        try:
            App(config, display, args.demo, args.mode, listener, short.name).run(args.seconds)
        finally:
            short.close()
    else:
        App(config, display, args.demo, args.mode, listener).run(args.seconds)


if __name__ == "__main__":
    main()
