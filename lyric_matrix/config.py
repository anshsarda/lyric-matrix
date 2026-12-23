"""Load config.yaml on top of config.example.yaml, which holds every default."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import phone_settings
from .transitions import STYLES

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULTS_PATH = PROJECT_DIR / "config.example.yaml"


class ConfigError(Exception):
    """The config file has a mistake the user needs to fix."""


class Section(dict):
    """A dict that also allows config.display.brightness."""

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError:
            raise AttributeError(f"no config key {key!r}") from None


def _to_section(value: Any) -> Any:
    if isinstance(value, dict):
        return Section({k: _to_section(v) for k, v in value.items()})
    return value


def _merge(base: dict, override: dict, path: str = "") -> dict:
    merged = dict(base)
    for key, value in override.items():
        where = f"{path}{key}"
        # New keys are fine under modes. Anywhere else they are likely typos.
        if key not in base and not where.startswith("modes."):
            log.warning("unknown_config_key", extra={"key": where})
        if isinstance(base.get(key), dict):
            if value is None:
                continue  # "vinyl:" with nothing under it
            if not isinstance(value, dict):
                raise ConfigError(f"{where} should contain settings, got {value!r}")
            merged[key] = _merge(base[key], value, f"{where}.")
        else:
            merged[key] = value
    return merged


def _bring_up_to_date(user: dict) -> None:
    """Forget what a config.yaml from before December 23, 2026 says about lyrics and a second panel.

    Those files are full copies of the old defaults, so they would bring both back.
    """
    if "lyrics" not in user:
        return
    del user["lyrics"]
    for section, retired in (("spotify", "show"), ("transitions", "lyrics_seconds"), ("modes", "spotify_lyrics")):
        (user.get(section) or {}).pop(retired, None)
    display = user.get("display") or {}
    for key, old_default in (("chain", 2), ("max_amps", 5.0)):
        if display.get(key) == old_default:
            del display[key]


def parse_override(text: str) -> dict:
    """Turn "hardware.gpio_slowdown=3" into {"hardware": {"gpio_slowdown": 3}}."""
    where, separator, value = text.partition("=")
    if not separator or "." not in where:
        raise ConfigError(f"--set needs section.key=value, got {text!r}")
    nested: Any = yaml.safe_load(value) if value else ""
    for key in reversed(where.split(".")):
        nested = {key: nested}
    return nested


def load_config(path: Path | None = None, overrides: Iterable[str] = ()) -> Section:
    defaults = yaml.safe_load(DEFAULTS_PATH.read_text())
    path = path or PROJECT_DIR / "config.yaml"
    user: dict = {}
    if path.exists():
        try:
            user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, UnicodeDecodeError) as error:
            raise ConfigError(f"{path} is not valid YAML: {error}") from error
        if not isinstance(user, dict):
            raise ConfigError(f"{path} should be a list of sections like `display:`")
        _bring_up_to_date(user)
    else:
        log.warning("config_missing_using_defaults", extra={"path": str(path)})

    merged = _merge(defaults, user)
    data = PROJECT_DIR / merged["paths"]["data"]      # an absolute path stays as it is
    merged = _merge(merged, phone_settings.load(data))
    for text in overrides:
        merged = _merge(merged, parse_override(text))
    config = _to_section(merged)
    config.spotify["client_id"] = os.environ.get("SPOTIFY_CLIENT_ID") or config.spotify.client_id
    config.spotify["client_secret"] = os.environ.get("SPOTIFY_CLIENT_SECRET") or config.spotify.client_secret

    config.paths["data"] = PROJECT_DIR / config.paths.data
    config["source_path"] = path
    try:
        _validate(config)
    except (TypeError, AttributeError) as error:
        raise ConfigError(f"a setting has the wrong kind of value: {error}") from error
    return config


def set_value(text: str, section: str, key: str, value: str | int) -> str:
    """Change one value in YAML text and keep every comment."""
    # Quoted, because YAML would read a key like 12e4 as a number.
    shown = json.dumps(value) if isinstance(value, str) else str(value)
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


def _validate(config: Section) -> None:
    def require(ok: bool, message: str) -> None:
        if not ok:
            raise ConfigError(message)

    display = config.display
    for key in ("rows", "cols", "chain", "parallel", "fps"):
        require(isinstance(display[key], int) and display[key] > 0, f"display.{key} must be a positive whole number")
    require(1 <= display.brightness <= 100, "display.brightness must be 1 to 100")
    require(1 <= display.night.brightness <= 100, "display.night.brightness must be 1 to 100")
    for key in ("start", "end"):
        try:
            datetime.strptime(str(display.night[key]), "%H:%M")
        except ValueError:
            raise ConfigError(f'display.night.{key} must look like "22:30", with quotes') from None
    require(config.rotation.dwell_seconds > 0, "rotation.dwell_seconds must be above 0")
    for key in ("order", "skip"):
        names = config.rotation[key]
        require(isinstance(names, list) and all(isinstance(name, str) for name in names),
                f"rotation.{key} must be a list, like [fire, shark]")
    for key in ("latitude", "longitude", "refresh_minutes"):
        require(isinstance(config.weather[key], (int, float)), f"weather.{key} must be a number")
    require(config.weather.refresh_minutes >= 1, "weather.refresh_minutes must be at least 1")
    require(config.weather.units in ("fahrenheit", "celsius"), "weather.units must be fahrenheit or celsius")
    require(config.spotify.poll_seconds >= 0.5, "spotify.poll_seconds must be at least 0.5")
    port = config.remote.port
    require(isinstance(port, int) and 0 < port <= 65535, "remote.port must be 1 to 65535")
    styles = [*STYLES, "random"]
    require(config.transitions.style in styles, f"transitions.style must be one of {', '.join(styles)}")
