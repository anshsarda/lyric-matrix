"""Ways to get from one mode to the next.

Each function takes the old frame, the new frame, progress 0..1, and a
per-transition random texture. It returns a uint8 frame.
"""
from __future__ import annotations

import numpy as np

from .draw import smoothstep


def _mix(old: np.ndarray, new: np.ndarray, amount) -> np.ndarray:
    return (old + (new.astype(np.float32) - old) * amount).astype(np.uint8)


def crossfade(old, new, t, noise):
    return _mix(old, new, float(smoothstep(0, 1, t)))


def dissolve(old, new, t, noise):
    """Pixels flip over one at a time, in random order."""
    return _mix(old, new, np.clip((t * 1.15 - noise) / 0.15, 0, 1)[..., None])


def wipe(old, new, t, noise):
    """A soft edge sweeps left to right."""
    width = old.shape[1]
    soft = width * 0.15
    edge = smoothstep(0, 1, t) * (width + soft)
    return _mix(old, new, np.clip((edge - np.arange(width)) / soft, 0, 1)[None, :, None])


def slide(old, new, t, noise):
    """The new mode pushes the old one up and out."""
    height = old.shape[0]
    shift = round(float(smoothstep(0, 1, t)) * height)
    return np.concatenate([old[shift:], new[:shift]])


def cut(old, new, t, noise):
    return new


STYLES = {"crossfade": crossfade, "dissolve": dissolve, "wipe": wipe, "slide": slide, "cut": cut}


def pick(style: str, rng: np.random.Generator):
    if style == "random":
        style = str(rng.choice(["crossfade", "dissolve", "wipe", "slide"]))
    if style not in STYLES:
        raise ValueError(f"unknown transition {style!r}, choose from {', '.join(STYLES)}, random")
    return STYLES[style]
