"""Global brightness, night dimming, and the power limit."""
from __future__ import annotations

from datetime import datetime

import numpy as np

from .config import Section

DAY = 24 * 60


def _minutes(text: str) -> int:
    hours, minutes = str(text).split(":")
    return int(hours) * 60 + int(minutes)


class BrightnessSchedule:
    def __init__(self, display: Section):
        self._display = display      # read every time, because the phone page can change it
        self._night = display.night

    def level_at(self, now: datetime) -> int:
        """Brightness percent, fading over `fade_minutes` at each boundary."""
        day = self._display.brightness
        if not self._night.enabled:
            return day
        minute = now.hour * 60 + now.minute + now.second / 60
        start, end = _minutes(self._night.start), _minutes(self._night.end)
        length = (end - start) % DAY
        into_night = (minute - start) % DAY    # handles windows that cross midnight
        fade = max(self._night.fade_minutes, 0.01)

        if into_night < length:
            darkness = min(into_night / fade, 1.0)
        else:
            darkness = max(1.0 - (into_night - length) / fade, 0.0)
        return round(day + (self._night.brightness - day) * darkness)


class PowerLimiter:
    """Scales down frames that would pull more current than the supply should give.

    Current is roughly proportional to total light. The estimate ignores the
    library's gamma correction, which only lowers the real draw, so it errs high.
    """

    def __init__(self, panels: int, panel_amps: float, max_amps: float):
        self._full_white_amps = panels * panel_amps
        self._max_amps = max_amps

    def estimate(self, frame: np.ndarray, brightness: int) -> float:
        return self._full_white_amps * float(frame.mean()) / 255 * brightness / 100

    def apply(self, frame: np.ndarray, brightness: int) -> np.ndarray:
        if self._max_amps <= 0:
            return frame
        amps = self.estimate(frame, brightness)
        if amps <= self._max_amps:
            return frame
        return (frame * (self._max_amps / amps)).astype(np.uint8)
