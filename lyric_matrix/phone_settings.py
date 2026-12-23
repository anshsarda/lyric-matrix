"""The settings the phone page can change, kept in data/phone.json.

They are stored apart from config.yaml, so a tap on a phone can never damage the
file that holds your keys and panel settings.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)


def _whole(low: int, high: int) -> Callable[[Any], bool]:
    return lambda value: type(value) is int and low <= value <= high


def _time(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None


def _names(value: Any) -> bool:
    return isinstance(value, list) and len(value) < 100 and all(isinstance(name, str) for name in value)


# Where each one lives in config.yaml, and what it may be. Nothing else can be changed.
ALLOWED: dict[str, Callable[[Any], bool]] = {
    "display.brightness": _whole(1, 100),
    "display.night.enabled": lambda value: isinstance(value, bool),
    "display.night.start": _time,
    "display.night.end": _time,
    "display.night.brightness": _whole(1, 100),
    "spotify.show": lambda value: value in ("lyrics", "title"),
    "lyrics.offset_ms": _whole(-3000, 3000),
    "rotation.dwell_seconds": _whole(5, 3600),
    "rotation.skip": _names,
}


def valid(name: Any, value: Any) -> bool:
    return isinstance(name, str) and name in ALLOWED and ALLOWED[name](value)


def _read(folder: Path) -> dict[str, Any]:
    try:
        saved = json.loads((folder / "phone.json").read_text())
        return {name: value for name, value in saved.items() if valid(name, value)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as error:
        log.warning("phone_settings_ignored", extra={"reason": str(error)})
        return {}


def load(folder: Path) -> dict:
    """What was saved, shaped like config.yaml."""
    config: dict = {}
    for name, value in _read(folder).items():
        *path, key = name.split(".")
        section = config
        for part in path:
            section = section.setdefault(part, {})
        section[key] = value
    return config


class PhoneSettings:
    """Changes the running config, and remembers what was changed."""

    def __init__(self, config):
        self._config = config
        self._folder: Path = config.paths.data
        self._changed = _read(self._folder)
        self._unsaved = False
        self._lock = threading.Lock()

    def values(self) -> dict[str, Any]:
        return {name: self._section(name)[name.rpartition(".")[2]] for name in ALLOWED}

    def change(self, name: str, value: Any) -> None:
        self._section(name)[name.rpartition(".")[2]] = value
        with self._lock:
            self._changed[name] = value
            self._unsaved = True

    def save(self) -> None:
        """Slow on an SD card, so call it away from the render thread."""
        with self._lock:
            if not self._unsaved:
                return
            try:
                self._folder.mkdir(parents=True, exist_ok=True)
                temporary = self._folder / "phone.json.new"
                with temporary.open("w") as file:
                    json.dump(self._changed, file, indent=2)
                    file.flush()
                    os.fsync(file.fileno())      # survives someone pulling the plug
                temporary.replace(self._folder / "phone.json")
                self._unsaved = False
            except OSError as error:
                log.warning("phone_settings_not_saved", extra={"reason": str(error)})

    def _section(self, name: str) -> dict:
        section = self._config
        for part in name.split(".")[:-1]:
            section = section[part]
        return section
