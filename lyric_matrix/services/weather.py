"""Current weather from Open-Meteo. Free, no key."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import requests

from .worker import PeriodicWorker

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
STALE_SECONDS = 2 * 3600


@dataclass(frozen=True)
class Weather:
    temperature: float
    condition: str   # clear, partly, cloudy, fog, rain, snow or thunder
    is_day: bool
    wind_kmh: float


def condition_from_code(code: int) -> str:
    """Collapse the WMO weather codes into the scenes we can draw."""
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code >= 95:
        return "thunder"
    if 51 <= code <= 82:
        return "rain"
    return "cloudy"


class WeatherService(PeriodicWorker):
    name = "weather"

    def __init__(self, latitude: float, longitude: float, units: str, refresh_minutes: float):
        super().__init__()
        self._params = {
            "latitude": latitude, "longitude": longitude, "temperature_unit": units,
            "current": "temperature_2m,weather_code,is_day,wind_speed_10m",
        }
        self._refresh = refresh_minutes * 60
        self._lock = threading.Lock()
        self._weather: Weather | None = None
        self._fetched_at = float("-inf")
        self._failures = 0

    def current(self) -> Weather | None:
        """The latest reading, or None if there is no recent one."""
        with self._lock:
            fresh = time.monotonic() - self._fetched_at < STALE_SECONDS
            return self._weather if fresh else None

    def step(self) -> float:
        try:
            response = requests.get(URL, params=self._params, timeout=(3.05, 10))
            response.raise_for_status()
            now = response.json()["current"]
            weather = Weather(float(now["temperature_2m"]), condition_from_code(int(now["weather_code"])),
                              bool(now["is_day"]), float(now["wind_speed_10m"]))
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            self._failures += 1
            wait = min(30 * 2 ** (self._failures - 1), self._refresh)
            log.warning("weather_fetch_failed", extra={"reason": str(error), "retry_in_s": wait})
            return wait
        self._failures = 0
        with self._lock:
            self._weather, self._fetched_at = weather, time.monotonic()
        log.info("weather_updated", extra={"condition": weather.condition, "temperature": weather.temperature})
        return self._refresh
