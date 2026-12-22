"""The real panels, through hzeller's rpi-rgb-led-matrix."""
from __future__ import annotations

import logging
import os
import pwd
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import Section
from . import Display

log = logging.getLogger(__name__)


class HardwareDisplay(Display):
    """Must be created before any threads, because it needs root and then drops it."""

    def __init__(self, config: Section):
        from rgbmatrix import RGBMatrix  # only installed on the Pi

        if os.geteuid() != 0:
            log.warning("not_root_expect_flicker")
        self._matrix = RGBMatrix(options=build_options(config))
        self._back = self._matrix.CreateFrameCanvas()
        self.width, self.height = self._matrix.width, self._matrix.height
        log.info("matrix_ready", extra={"width": self.width, "height": self.height, "uid": os.geteuid()})

    def show(self, frame: np.ndarray) -> None:
        self._back.SetImage(Image.fromarray(frame))
        self._back = self._matrix.SwapOnVSync(self._back)  # waits for the next refresh, so no tearing

    def set_brightness(self, percent: int) -> None:
        # Brightness is applied as pixels are written, so both buffers need it.
        self._matrix.brightness = percent
        self._back.brightness = percent

    def close(self) -> None:
        self._matrix.Clear()


def build_options(config: Section):
    """Translate config.yaml into the library's --led-* options."""
    from rgbmatrix import RGBMatrixOptions

    display, hardware = config.display, config.hardware
    options = RGBMatrixOptions()
    options.rows = display.rows
    options.cols = display.cols
    options.chain_length = display.chain
    options.parallel = display.parallel
    options.brightness = display.brightness
    options.hardware_mapping = hardware.gpio_mapping
    options.gpio_slowdown = hardware.gpio_slowdown
    options.pwm_bits = hardware.pwm_bits
    options.pwm_lsb_nanoseconds = hardware.pwm_lsb_nanoseconds
    options.pwm_dither_bits = hardware.pwm_dither_bits
    options.limit_refresh_rate_hz = hardware.limit_refresh_hz
    options.led_rgb_sequence = hardware.rgb_sequence
    options.panel_type = hardware.panel_type
    options.multiplexing = hardware.multiplexing
    options.row_address_type = hardware.row_address_type
    options.pixel_mapper_config = hardware.pixel_mapper
    if hasattr(options, "rp1_pio"):
        options.rp1_pio = hardware.rp1_pio

    # The library needs root to start, then switches to an ordinary user. By
    # default that is "daemon", which could not write our cache or token file.
    user = _runtime_user(hardware.run_as_user, config.source_path)
    if user:
        options.drop_priv_user = user.pw_name
        options.drop_priv_group = _group_name(user.pw_gid)
    return options


def _runtime_user(setting: str, config_path: Path) -> pwd.struct_passwd | None:
    if setting != "auto":
        return pwd.getpwnam(setting)
    owner = pwd.getpwuid(config_path.stat().st_uid) if config_path.exists() else None
    return owner if owner and owner.pw_uid != 0 else None


def _group_name(gid: int) -> str:
    import grp
    return grp.getgrgid(gid).gr_name
