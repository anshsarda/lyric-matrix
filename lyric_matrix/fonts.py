"""Bitmap fonts: a small BDF parser, Japanese, Korean and Chinese characters, and a cached text renderer."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Latin, Greek, Cyrillic, punctuation, arrows. The rest these fonts mostly lack. See wide_glyphs() for more.
MAX_CODEPOINT = 0x2700

# Typographic characters that small fonts often lack.
SUBSTITUTES = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00a0": " ", "\u2669": "\u266a", "\u2764": "\u2665",
    "\u00df": "ss", "\u00e6": "ae", "\u00c6": "AE", "\u0153": "oe", "\u0152": "OE", "\u00f8": "o", "\u00d8": "O",
    "\u0142": "l", "\u0141": "L", "\u0111": "d", "\u0110": "D", "\u00f0": "d", "\u00d0": "D",
    "\u00fe": "th", "\u00de": "Th", "\u0131": "i",
}

# Brackets that face the other way in text that runs right to left.
MIRRORED = dict(zip("()[]<>{}", ")(][><}{"))

# The one font that wide characters line up with.
WIDE_COMPANION = "6x10"


@dataclass(frozen=True)
class Glyph:
    bitmap: np.ndarray  # bool, rows x cols
    x_offset: int
    y_offset: int       # distance from baseline to the bitmap's bottom row
    advance: int


class Font:
    def __init__(self, glyphs: dict[int, Glyph], ascent: int, descent: int, wide: bool = False):
        self.glyphs = glyphs
        self.wide = wide    # also draws Japanese, Korean and Chinese
        self.ascent = ascent
        self.descent = descent
        self.height = ascent + descent
        self.render = lru_cache(maxsize=256)(self._render)

    def width(self, text: str) -> int:
        return self.render(text).shape[1]

    def can_show(self, text: str) -> bool:
        """False if some of it would come out as a question mark or be left out."""
        return all(self._lookup(char) for char in text)

    def _lookup(self, char: str) -> list[Glyph]:
        """Glyphs for a character, falling back to a close ASCII equivalent."""
        if ord(char) in self.glyphs:
            return [self.glyphs[ord(char)]]
        fallback = SUBSTITUTES.get(char)
        if fallback is None:
            # Strip accents: e-acute becomes e.
            decomposed = unicodedata.normalize("NFKD", char)
            fallback = "".join(c for c in decomposed if not unicodedata.combining(c))
        found = [self.glyphs[ord(c)] for c in fallback if ord(c) in self.glyphs]
        if not found and self.wide:
            found = [wide_glyphs()[ord(c)] for c in (char, *fallback) if ord(c) in wide_glyphs()][:1]
        return found

    def _render(self, text: str) -> np.ndarray:
        glyphs: list[Glyph] = []
        for char in text:
            glyphs += self._lookup(char) or self._lookup("?")
        width = max(1, sum(g.advance for g in glyphs))
        out = np.zeros((self.height, width), dtype=bool)
        x = 0
        for g in glyphs:
            rows, cols = g.bitmap.shape
            top = self.ascent - g.y_offset - rows
            left = x + g.x_offset
            y0, y1 = max(top, 0), min(top + rows, self.height)
            x0, x1 = max(left, 0), min(left + cols, width)
            if y0 < y1 and x0 < x1:
                out[y0:y1, x0:x1] |= g.bitmap[y0 - top:y1 - top, x0 - left:x1 - left]
            x += g.advance
        out.setflags(write=False)  # cached, so nobody may modify it
        return out


@lru_cache(maxsize=1)
def wide_glyphs() -> dict[int, Glyph]:
    """23,000 characters, 10 pixels tall. Made from a pixel font, see fonts/LICENSES.md."""
    with np.load(FONT_DIR / "wide10.npz") as saved:
        codes, widths, rows = (saved[key] for key in ("codes", "widths", "rows"))
    # Each row of a character is 16 bits, leftmost pixel first.
    bitmaps = np.unpackbits(rows.astype(">u2").view(np.uint8).reshape(len(codes), 10, 2), axis=2).astype(bool)
    bitmaps = bitmaps[:, :, :10]
    return {code: Glyph(bitmap, 0, -2, width)
            for code, width, bitmap in zip(codes.tolist(), widths.tolist(), bitmaps)}


def tidy(text: str) -> str:
    """Join accents to their letters, and drop emoji and other symbols no font here has."""
    fullest = load_font(WIDE_COMPANION)
    text = " ".join(unicodedata.normalize("NFC", text).split())
    kept = "".join(char for char in text if fullest.can_show(char) or unicodedata.category(char)[0] not in "MCS")
    return " ".join(kept.split()) or text


def left_to_right(text: str) -> str:
    """Put Hebrew and Arabic in the order it is drawn in. Words and numbers in between keep theirs."""
    if not any(unicodedata.bidirectional(char) in ("R", "AL") for char in text):
        return text
    runs = re.findall(r"[^\W\u0590-\u08ff\ufb1d-\ufeff]+|.", text[::-1])
    return "".join(run[::-1] if len(run) > 1 else MIRRORED.get(run, run) for run in runs)


@lru_cache(maxsize=None)
def load_font(name: str) -> Font:
    """Load a font by name ("6x10") from fonts/, or by path to any .bdf file."""
    path = Path(name)
    if path.suffix != ".bdf":
        path = FONT_DIR / f"{name}.bdf"
    if not path.exists():
        raise FileNotFoundError(f"font not found: {path}")
    font = parse_bdf(path.read_text(encoding="latin-1"))
    font.wide = name == WIDE_COMPANION
    return font


def parse_bdf(source: str) -> Font:
    glyphs: dict[int, Glyph] = {}
    ascent = descent = 0
    code = advance = 0
    box = (0, 0, 0, 0)
    lines = iter(source.splitlines())
    for line in lines:
        key, _, value = line.partition(" ")
        if key == "FONT_ASCENT":
            ascent = int(value)
        elif key == "FONT_DESCENT":
            descent = int(value)
        elif key == "ENCODING":
            code = int(value.split()[0])
        elif key == "DWIDTH":
            advance = int(value.split()[0])
        elif key == "BBX":
            box = tuple(int(v) for v in value.split())
        elif key == "BITMAP" and 0 <= code < MAX_CODEPOINT:
            w, h, x_offset, y_offset = box
            rows = np.zeros((h, w), dtype=bool)
            for r in range(h):
                hex_row = next(lines).strip()
                bits = bin(int(hex_row, 16))[2:].zfill(len(hex_row) * 4)
                rows[r] = [b == "1" for b in bits[:w]]
            glyphs[code] = Glyph(rows, x_offset, y_offset, advance)
    return Font(glyphs, ascent, descent)
