from datetime import datetime

import numpy as np
import pytest

from lyric_matrix.brightness import BrightnessSchedule, PowerLimiter
from lyric_matrix.color import dominant_colors
from lyric_matrix.config import ConfigError, load_config
from lyric_matrix.fonts import load_font
from lyric_matrix.services.weather import condition_from_code
from lyric_matrix.transitions import STYLES


def at(text):
    return datetime.strptime(f"2026-01-05 {text}", "%Y-%m-%d %H:%M")


def test_night_dimming_crosses_midnight(config):
    config.display.night.update(enabled=True, start="22:30", end="07:00", brightness=10, fade_minutes=10)
    schedule = BrightnessSchedule(config.display)
    levels = {t: schedule.level_at(at(t)) for t in ("12:00", "22:29", "22:35", "23:30", "03:00", "06:59", "07:05", "07:11")}
    assert levels == {"12:00": 60, "22:29": 60, "22:35": 35, "23:30": 10, "03:00": 10, "06:59": 10, "07:05": 35, "07:11": 60}


def test_power_limiter_caps_a_white_screen():
    limiter = PowerLimiter(panels=1, panel_amps=7.7, max_amps=4)
    white = np.full((32, 64, 3), 255, np.uint8)
    limited = limiter.apply(white, 100)
    assert limiter.estimate(limited, 100) <= 4
    dim = np.full((32, 64, 3), 20, np.uint8)
    assert limiter.apply(dim, 100) is dim


@pytest.mark.parametrize("name", STYLES)
def test_transitions_start_old_and_end_new(name):
    rng = np.random.default_rng(0)
    old, new = (rng.integers(0, 255, (32, 64, 3), dtype=np.uint8) for _ in range(2))
    noise = rng.random((32, 64), dtype=np.float32)
    if name != "cut":
        assert np.abs(STYLES[name](old, new, 0.0, noise).astype(int) - old).max() <= 1
    assert np.abs(STYLES[name](old, new, 1.0, noise).astype(int) - new).max() <= 1


def test_fonts():
    font = load_font("6x10")
    assert font.height == 10 and font.width("abc") == 18
    assert font.render("\u3053").any()       # a question mark, for scripts it lacks
    tiny = load_font("tom-thumb")
    assert tiny.render("\u2019\u2026").any()


def test_dominant_colors_prefers_the_accent():
    from PIL import Image
    cover = Image.new("RGB", (100, 100), (8, 8, 8))
    cover.paste((220, 30, 40), (30, 30, 70, 70))
    r, g, b = dominant_colors(cover)[0]
    assert r > 150 and g < 90


def test_config_errors_are_readable(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("display:\n  brightness: 500\n")
    with pytest.raises(ConfigError, match="brightness"):
        load_config(path)
    path.write_text("display:\n  night: {start: 22:30}\n")     # YAML reads this as the number 1350
    with pytest.raises(ConfigError, match="quotes"):
        load_config(path)


def test_partial_config_keeps_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("display:\n  chain: 3\nmodes:\n  vinyl:\n  my_mode: {speed: 2}\n")
    config = load_config(path)
    assert (config.display.chain, config.display.rows, config.modes.vinyl.rpm) == (3, 32, 33.333)
    assert config.modes.my_mode.speed == 2


def test_weather_codes():
    assert [condition_from_code(c) for c in (0, 2, 3, 45, 61, 81, 73, 86, 95)] == [
        "clear", "partly", "cloudy", "fog", "rain", "rain", "snow", "snow", "thunder"]


def test_an_old_full_copy_of_the_defaults_does_not_bring_back_lyrics_or_a_second_panel(tmp_path, caplog):
    path = tmp_path / "config.yaml"
    path.write_text("""
spotify: {client_id: abc, show: lyrics}
lyrics: {provider: lrclib, offset_ms: 0}
display: {rows: 32, cols: 64, chain: 2, max_amps: 5.0, brightness: 45}
transitions: {style: wipe, lyrics_seconds: 0.4}
modes: {spotify_lyrics: {title_card_seconds: 4}, vinyl: {rpm: 45}}
""")
    config = load_config(path)
    assert (config.display.chain, config.display.max_amps, config.display.brightness) == (1, 4.0, 45)
    assert (config.spotify.client_id, config.transitions.style, config.modes.vinyl.rpm) == ("abc", "wipe", 45)
    assert "lyrics" not in config and "show" not in config.spotify and not caplog.records
