"""The contract every mode follows."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

import numpy as np

from ..canvas import Canvas
from ..draw import pixel_grid
from ..fonts import Font


@dataclass
class Services:
    """Live data a mode may read. Every call returns at once. Any may be None."""
    playback: Any = None   # PlaybackState
    lyrics: Any = None     # LyricsService
    artwork: Any = None    # ArtworkService
    weather: Any = None    # WeatherService


class Mode:
    """Subclass this, set `name`, and implement update() and render().

    Life of a mode, over and over:
        can_run() -> setup() -> [update(dt), render(canvas)] every frame -> teardown()

    setup() runs on a background thread while the previous mode is still on
    screen, so it may be slow. update() and render() run on the render thread
    and must never wait on the network or the disk.
    """

    registry: ClassVar[dict[str, type["Mode"]]] = {}

    name: ClassVar[str] = ""
    # 0 joins the ambient rotation. Above 0 preempts it whenever can_run() is True.
    priority: ClassVar[int] = 0
    # Tunables with their defaults. Override them in config.yaml under modes.<name>.
    defaults: ClassVar[dict[str, Any]] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if cls.name:
            Mode.registry[cls.name] = cls

    def __init__(self, width: int, height: int, services: Services, settings: dict[str, Any],
                 main_font: Font, small_font: Font, dwell: float):
        self.width = width
        self.height = height
        self.services = services
        self.settings = {**self.defaults, **settings}
        self.main_font = main_font
        self.small_font = small_font
        self.dwell = dwell                       # seconds this mode stays on screen
        self.wide = width >= 1.8 * height        # room for something beside a round subject
        self.X, self.Y = pixel_grid(width, height)
        self.rng = np.random.default_rng()

    def setup(self) -> None:
        """Get ready to appear. Reset any state left from last time."""

    def update(self, dt: float) -> None:
        """Advance the animation by dt seconds."""

    def render(self, canvas: Canvas) -> None:
        """Draw the current state. The canvas arrives cleared to black."""
        raise NotImplementedError

    def teardown(self) -> None:
        """Release anything setup() made."""

    def can_run(self) -> bool:
        """Whether this mode has what it needs right now. Called often, so keep it quick."""
        return True
