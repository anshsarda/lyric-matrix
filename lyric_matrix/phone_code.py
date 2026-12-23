"""The screen that shows a code to scan, so nobody has to type the phone page's address."""
from __future__ import annotations

import time
from typing import Callable

import numpy as np

from . import qr
from .canvas import Canvas
from .fonts import Font

SECONDS = 30.0            # how long it stays if nobody scans it
WAIT_FOR_WIFI = 180.0     # after a power cut the Wi-Fi may come back later than the board
LIGHT = 200


class PhoneCode:
    """Shows itself at startup, and again after show(). Goes away once a phone opens the page."""

    def __init__(self, width: int, height: int, font: Font, port: int, name: str,
                 find_address: Callable[[], str], clock=time.monotonic):
        self.width, self.height = width, height
        self._font, self._port, self._name = font, port, name
        self._find_address, self._clock = find_address, clock
        self._picture: np.ndarray | None = None
        self.show()

    def show(self) -> None:
        self._picture = None
        self._look_again_at = self._clock()
        self._until = self._clock() + WAIT_FOR_WIFI

    def hide(self) -> None:
        self._until = float("-inf")

    def frame(self) -> np.ndarray | None:
        """What to put on screen, or None when there is nothing to show."""
        now = self._clock()
        if now >= self._until:
            return None
        if self._picture is None and now >= self._look_again_at:
            self._look_again_at = now + 1
            address = self._find_address()
            if not address.startswith("127."):
                self._picture = self._draw(address)
                self._until = now + SECONDS
        return self._picture

    def _draw(self, address: str) -> np.ndarray:
        canvas = Canvas(self.width, self.height)
        port = "" if self._port == 80 else f":{self._port}"
        # Numbers in the code, because some Android phones can't look up .local names.
        code = qr.make(f"HTTP://{address}{port}")
        left = 0
        if code is not None:
            border = min(4, (min(self.width, self.height) - len(code)) // 2)
            if border >= 2:       # phones need some light around the code
                block = np.pad(np.where(code, 0, LIGHT), border, constant_values=LIGHT).astype(np.uint8)
                canvas.paste(np.repeat(block[..., None], 3, axis=2), 0, (self.height - len(block)) // 2)
                left = len(block) + 2

        first, dot, rest = (self._name or address).partition(".")
        lines = ["Scan, or" if left else "Open", *self._rows(first, left), *self._rows(dot + rest + port, left)]
        pitch = self._font.height + 1
        top = max(0, (self.height - len(lines) * pitch) // 2)
        for i, line in enumerate(lines):
            canvas.text(self._font, line, left, top + i * pitch, (160, 160, 160) if i == 0 else (190, 160, 255))
        return canvas.px

    def _rows(self, text: str, left: int) -> list[str]:
        """Break text wherever it runs out of room."""
        rows = [""]
        for character in text:
            if self._font.width(rows[-1] + character) > self.width - left and rows[-1]:
                rows.append("")
            rows[-1] += character
        return rows
