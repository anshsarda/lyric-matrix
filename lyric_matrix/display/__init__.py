"""Displays: the real panels, a pygame simulator, and an in-memory one for tests."""
from __future__ import annotations

import numpy as np


class Display:
    """What the app needs from any output."""

    width: int
    height: int
    solid = False     # True while a code to scan is up. The simulator then leaves out the gaps between LEDs

    def show(self, frame: np.ndarray) -> None:
        """Put a height x width x 3 uint8 frame on screen."""
        raise NotImplementedError

    def set_brightness(self, percent: int) -> None:
        raise NotImplementedError

    def events(self) -> list[str]:
        """Key presses, for displays that have a keyboard."""
        return []

    def close(self) -> None:
        pass


class MemoryDisplay(Display):
    """Keeps the last frame. Used by tests and --headless."""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.frame = np.zeros((height, width, 3), np.uint8)
        self.brightness = 100

    def show(self, frame: np.ndarray) -> None:
        self.frame = frame.copy()

    def set_brightness(self, percent: int) -> None:
        self.brightness = percent
