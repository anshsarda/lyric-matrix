"""The arrival-day tools, and our settings against the real panel library when it is installed."""
import sys
from pathlib import Path

import pytest
import yaml

from lyric_matrix.app import build_modes
from lyric_matrix.canvas import Canvas
from lyric_matrix.config import DEFAULTS_PATH, ConfigError, load_config, set_value
from lyric_matrix.modes import Services
from lyric_matrix.services.playback import PlaybackState, Track

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from check_setup import throttle_problem       # noqa: E402
from setup_panels import PanelSetup, Stop  # noqa: E402

HARDWARE = {"panel_type": "", "rgb_sequence": "RGB", "gpio_slowdown": 4, "pixel_mapper": ""}


class FakePanels:
    """Answers the way a person would, looking at a panel with these quirks."""

    def __init__(self, panel_type="", wired="RGB", needs_slowdown=1, upside_down=False, swapped=False):
        self.panel_type, self.wired, self.needs_slowdown = panel_type, wired, needs_slowdown
        self.upside_down, self.swapped = upside_down, swapped
        self.showing = None

    def show(self, pattern, settings):
        assert self.showing is None, "two patterns at once"
        self.showing = (pattern, settings)

        def stop():
            self.showing = None
        return stop

    def answer(self, question):
        pattern, settings = self.showing
        if "anything lit" in question:
            return "y" if settings["panel_type"] == self.panel_type else "n"
        if pattern in ("RED", "GREEN"):
            pin = settings["rgb_sequence"].index(pattern[0])   # the library sends red out on this pin
            return self.wired[pin].lower()
        if pattern == "RAMPS":
            return "y" if settings["gpio_slowdown"] >= self.needs_slowdown else "n"
        if pattern == "PANELS":
            if self.swapped:
                return "c"
            return "b" if self.upside_down != bool(settings["pixel_mapper"]) else "a"
        return "y"

    def setup(self):
        return PanelSetup(HARDWARE, self.show, self.answer).run()


def test_good_panels_change_nothing():
    assert FakePanels().setup() == HARDWARE


@pytest.mark.parametrize("wired", ["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"])
def test_color_order_is_worked_out(wired):
    assert FakePanels(wired=wired).setup()["rgb_sequence"] == wired


def test_other_quirks_are_fixed():
    found = FakePanels(panel_type="FM6126A", needs_slowdown=5, upside_down=True).setup()
    assert (found["panel_type"], found["gpio_slowdown"], found["pixel_mapper"]) == ("FM6126A", 5, "Rotate:180")


@pytest.mark.parametrize("quirk, advice", [
    ({"panel_type": "unknown"}, "INPUT"), ({"needs_slowdown": 99}, "ribbons"), ({"swapped": True}, "swap the two panels")])
def test_wiring_problems_stop_with_advice(quirk, advice):
    panels = FakePanels(**quirk)
    with pytest.raises(Stop, match=advice):
        panels.setup()
    assert panels.showing is None


def test_saving_keeps_comments_and_other_settings():
    before = DEFAULTS_PATH.read_text()
    after = before
    for key, value in {"gpio_slowdown": 5, "pixel_mapper": "Rotate:180", "panel_type": "FM6126A"}.items():
        after = set_value(after, "hardware", key, value)
    assert before.count("#") == after.count("#")
    expected = yaml.safe_load(before)
    expected["hardware"].update(gpio_slowdown=5, pixel_mapper="Rotate:180", panel_type="FM6126A")
    assert yaml.safe_load(after) == expected


def test_saving_into_a_short_config():
    text = set_value("display:\n  chain: 1\n", "hardware", "gpio_slowdown", 5)
    text = set_value(text, "hardware", "pixel_mapper", "")
    assert yaml.safe_load(text) == {"display": {"chain": 1}, "hardware": {"gpio_slowdown": 5, "pixel_mapper": ""}}


def test_saving_a_key_that_looks_like_a_number():
    text = set_value(DEFAULTS_PATH.read_text(), "spotify", "client_secret", "12345678e10")
    assert yaml.safe_load(text)["spotify"]["client_secret"] == "12345678e10"


def test_overrides(tmp_path):
    config = load_config(tmp_path / "none.yaml", ["hardware.pixel_mapper=Rotate:180", "hardware.panel_type=", "display.chain=1"])
    assert (config.hardware.pixel_mapper, config.hardware.panel_type, config.display.chain) == ("Rotate:180", "", 1)
    with pytest.raises(ConfigError):
        load_config(tmp_path / "none.yaml", ["nonsense"])


def test_throttle_messages():
    assert throttle_problem("throttled=0x0") == "" == throttle_problem("")
    assert "supply" in throttle_problem("throttled=0x50005")


@pytest.mark.parametrize("size", [(64, 32), (64, 64), (128, 32)])
def test_title_only_never_asks_for_lyrics(tmp_path, size):
    class NoLyrics:
        def __getattr__(self, name):
            raise AssertionError("title mode touched the lyrics service")

    config = load_config(tmp_path / "none.yaml", ["spotify.show=title"])
    playback = PlaybackState()
    playback.apply_poll(Track("1", "Song", "Someone", "Album", 200_000), 100_000, True)
    mode = next(m for m in build_modes(config, *size, Services(playback, NoLyrics())) if m.name == "spotify_lyrics")
    mode.setup()
    mode.update(0.1)
    canvas = Canvas(*size)
    mode.render(canvas)
    colors = {tuple(c) for c in canvas.px[:-1].reshape(-1, 3).tolist()}
    assert {(190, 160, 255), (30, 60, 220)} <= colors


def test_settings_reach_the_real_library(config):
    pytest.importorskip("rgbmatrix", reason="the panel library is only on the Pi and in CI")
    from lyric_matrix.display.hardware import build_options
    options = build_options(config)
    assert (options.rows, options.cols, options.chain_length, options.parallel) == (32, 64, 2, 1)
    # The library hands text back as bytes.
    assert (options.hardware_mapping, options.gpio_slowdown, options.pwm_bits) == (b"adafruit-hat", 4, 11)
    assert (options.pwm_lsb_nanoseconds, options.led_rgb_sequence, options.brightness) == (130, b"RGB", 60)
