#!/usr/bin/env python3
"""Guided panel setup. Shows patterns, asks what you see, and saves the settings that work.

    sudo .venv/bin/python scripts/setup_panels.py

Takes about two minutes. It only changes the hardware section of config.yaml.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.config import PROJECT_DIR, load_config     # noqa: E402

MAX_SLOWDOWN = 6
COLORS = {"r": "red", "g": "green", "b": "blue"}

WIRING_HELP = """Nothing lit up. Unplug both supplies, then check, in this order:
  1. The green LED on the HAT is on when the 5V brick is plugged in.
  2. The first ribbon is in panel 1's INPUT socket. If unsure, try the other socket.
  3. The power plug is pushed fully into each panel, red on VCC.
  4. The HAT sits on all 40 pins.
Then run this again."""


class Stop(Exception):
    """Setup cannot go on until something physical is fixed."""


class PanelSetup:
    """Asks the questions. `show` starts a pattern and returns a function that stops it."""

    def __init__(self, hardware: dict, show: Callable[[str, dict], Callable[[], None]],
                 ask: Callable[[str], str] = input):
        self.settings = {key: hardware[key] for key in ("panel_type", "rgb_sequence", "gpio_slowdown", "pixel_mapper")}
        self._show = show
        self._ask = ask

    def run(self) -> dict:
        self._find_a_picture()
        self._fix_colors()
        self._fix_noise()
        self._fix_layout()
        self._check_rows()
        return self.settings

    def _look(self, pattern: str, question: str, choices: str, **trial) -> str:
        stop = self._show(pattern, {**self.settings, **trial})
        try:
            while True:
                answer = self._ask(f"\n{question} ").strip().lower()[:1]
                if answer and answer in choices:
                    return answer
                print(f"  Please type one of: {', '.join(choices)}")
        finally:
            stop()

    def _find_a_picture(self) -> None:
        tried = [self.settings["panel_type"]]
        tried += [kind for kind in ("", "FM6126A", "FM6127") if kind not in tried]
        for kind in tried:
            if self._look("PANELS", "Is anything lit on the panels? [y/n]", "yn", panel_type=kind) == "y":
                self.settings["panel_type"] = kind
                return
        raise Stop(WIRING_HELP)

    def _fix_colors(self) -> None:
        """With the sequence at RGB, the colors seen for red, green and blue ARE the right sequence."""
        while True:
            red = self._look("RED", "What color is it? [r]ed, [g]reen, [b]lue", "rgb", rgb_sequence="RGB")
            green = self._look("GREEN", "And now? [r]ed, [g]reen, [b]lue", "rgb", rgb_sequence="RGB")
            if red != green:
                break
            print("  Those should be two different colors. Let's look again.")
        blue = next(c for c in "rgb" if c not in (red, green))
        self.settings["rgb_sequence"] = (red + green + blue).upper()

    def _fix_noise(self) -> None:
        for slowdown in range(self.settings["gpio_slowdown"], MAX_SLOWDOWN + 1):
            question = "Are the four fades clean? n means sparkles, stray dots or shifting pixels. [y/n]"
            if self._look("RAMPS", question, "yn", gpio_slowdown=slowdown) == "y":
                self.settings["gpio_slowdown"] = slowdown
                return
        raise Stop("Still noisy at the slowest setting, so this is probably a cable. Unplug both supplies,\n"
                   "reseat both ribbons (or swap them), keep them away from the power wires, and run this again.")

    def _fix_layout(self) -> None:
        for _ in range(2):
            answer = self._look("PANELS", "Which fits?\n"
                                "  a  1 is on the left, 2 on the right, arrows point up\n"
                                "  b  everything is upside down\n"
                                "  c  arrows point up, but 2 is on the left\n"
                                "  d  only one panel is lit\n"
                                "[a/b/c/d]", "abcd")
            if answer == "a":
                return
            if answer == "b":
                self.settings["pixel_mapper"] = "" if self.settings["pixel_mapper"] else "Rotate:180"
            elif answer == "c":
                raise Stop("Unplug both supplies and swap the two panels around, then run this again.")
            else:
                raise Stop("Unplug both supplies. The second ribbon goes from panel 1's OUT to panel 2's IN,\n"
                           "and panel 2 needs its own power plug. Then run this again.")
        raise Stop("One panel may be mounted upside down compared with the other. Turn both so their\n"
                   "arrows on the back point the same way, then run this again.")

    def _check_rows(self) -> None:
        if self._look("ROWS", "Is it one line, moving smoothly down both panels? [y/n]", "yn") == "n":
            raise Stop("See 'When something is wrong' in docs/HARDWARE.md, starting with the ribbon.")


def set_value(text: str, section: str, key: str, value) -> str:
    """Change one value in YAML text and keep every comment."""
    shown = str(value) if isinstance(value, int) or str(value).isalnum() else f'"{value}"'
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if re.match(rf"{section}:\s*(#.*)?$", line))
    except StopIteration:
        return "\n".join([*lines, "", f"{section}:", f"  {key}: {shown}", ""])
    for i in range(start + 1, len(lines)):
        if re.match(r"\S", lines[i]) and not lines[i].startswith("#"):
            break       # the next section
        match = re.match(rf"(\s+{key}:)\s*(\"[^\"]*\"|'[^']*'|[^#\s]*)(\s*)(#.*)?$", lines[i])
        if match:
            comment = f"   {match[4]}" if match[4] else ""
            lines[i] = f"{match[1]} {shown}{comment}"
            return "\n".join(lines) + "\n"
    lines.insert(start + 1, f"  {key}: {shown}")
    return "\n".join(lines) + "\n"


def show_on_panels(pattern: str, hardware: dict) -> Callable[[], None]:
    """Each try needs a fresh process, because the library reads its settings once at the start."""
    command = [sys.executable, str(PROJECT_DIR / "scripts" / "panel_test.py"), "--only", pattern]
    for key, value in hardware.items():
        command += ["--set", f"hardware.{key}={value}"]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL)
    try:
        process.wait(timeout=2)
        raise Stop("The panel test stopped by itself. The message above says why.")
    except subprocess.TimeoutExpired:
        pass        # still running, which is what we want

    def stop() -> None:
        process.terminate()
        process.wait(timeout=10)
    return stop


def main() -> None:
    if os.geteuid() != 0:
        sys.exit("Run this with sudo: sudo .venv/bin/python scripts/setup_panels.py")
    path = PROJECT_DIR / "config.yaml"
    if not path.exists():
        sys.exit("No config.yaml yet. Run scripts/install_pi.sh first.")
    # Two programs driving the same pins would look like a hardware fault.
    subprocess.run(["systemctl", "stop", "lyric-matrix"], stderr=subprocess.DEVNULL)

    before = load_config(path).hardware
    try:
        after = PanelSetup(before, show_on_panels).run()
    except Stop as reason:
        sys.exit(f"\n{reason}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Nothing was saved.")

    text = path.read_text()
    changed = {key: value for key, value in after.items() if value != before[key]}
    for key, value in changed.items():
        text = set_value(text, "hardware", key, value)
    path.write_text(text)       # written in place, so the file keeps its owner
    print("\nPanels are good.", f"Saved {changed} to config.yaml." if changed else "No settings needed changing.")
    print("Start the display:  sudo systemctl enable --now lyric-matrix")


if __name__ == "__main__":
    main()
