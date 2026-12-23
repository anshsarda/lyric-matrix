"""A desktop window that draws each pixel as a round LED."""
from __future__ import annotations

import os

import numpy as np

from . import Display

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

KEYS_HELP = ("right: next screen | m: back to the music | c: phone code | p: play/pause demo | d: diffuser | "
             "+/-: brightness | s: screenshot | q: quit")


class SimulatorDisplay(Display):
    def __init__(self, width: int, height: int, scale: int = 0):
        import pygame

        self._pygame = pygame
        self.width, self.height = width, height
        self._scale = scale or max(4, min(16, 1280 // width))
        pygame.display.init()
        self._window = pygame.display.set_mode((width * self._scale, height * self._scale))
        pygame.display.set_caption(f"lyric-matrix {width}x{height}   ({KEYS_HELP})")
        self._brightness = 100
        self._diffuse = False
        self._screenshots = 0

    def show(self, frame: np.ndarray) -> None:
        # Real panels look far brighter than a number like 60% suggests, so
        # only the bottom half of the range is made visibly dimmer here.
        level = min(1.0, 0.25 + 0.75 * self._brightness / 50)
        image = render_leds(frame * level, self._scale, self._diffuse, self.solid)
        self._pygame.surfarray.blit_array(self._window, image.swapaxes(0, 1))
        self._pygame.display.flip()

    def set_brightness(self, percent: int) -> None:
        self._brightness = percent

    def events(self) -> list[str]:
        pg = self._pygame
        names = {pg.K_RIGHT: "next", pg.K_SPACE: "next", pg.K_m: "auto", pg.K_c: "code", pg.K_p: "play_pause",
                 pg.K_q: "quit", pg.K_ESCAPE: "quit", pg.K_EQUALS: "brighter", pg.K_PLUS: "brighter", pg.K_MINUS: "dimmer"}
        found = []
        for event in pg.event.get():
            if event.type == pg.QUIT:
                found.append("quit")
            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_d:
                    self._diffuse = not self._diffuse
                elif event.key == pg.K_s:
                    self._screenshots += 1
                    pg.image.save(self._window, f"screenshot-{self._screenshots}.png")
                elif event.key in names:
                    found.append(names[event.key])
        return found

    def close(self) -> None:
        self._pygame.quit()


_dot_cache: dict[tuple[int, bool], np.ndarray] = {}


def _dot(scale: int, diffuse: bool) -> np.ndarray:
    """Brightness across one LED: a tight round dot, or a wide soft one."""
    key = (scale, diffuse)
    if key not in _dot_cache:
        axis = (np.arange(scale) + 0.5) / scale - 0.5
        distance = np.hypot(axis[:, None], axis[None, :])
        if diffuse:
            dot = 0.72 + 0.28 * np.cos(np.clip(distance / 0.71, 0, 1) * np.pi)
        else:
            dot = np.clip((0.44 - distance) * scale + 0.5, 0, 1)
        _dot_cache[key] = dot.astype(np.float32)
    return _dot_cache[key]


def render_leds(frame: np.ndarray, scale: int, diffuse: bool = False, solid: bool = False) -> np.ndarray:
    """Enlarge a frame so that each pixel becomes a scale x scale LED."""
    big = np.repeat(np.repeat(frame.astype(np.float32), scale, axis=0), scale, axis=1)
    if solid:
        return np.clip(big, 0, 255).astype(np.uint8)
    dots = np.tile(_dot(scale, diffuse), frame.shape[:2])[..., None]
    return np.clip(big * dots + (0 if diffuse else 9 * dots), 0, 255).astype(np.uint8)
