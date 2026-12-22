"""BDF bitmap fonts: a small parser and a cached text renderer."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Latin, Greek, Cyrillic, punctuation, arrows. Enough for lyrics these fonts can show.
MAX_CODEPOINT = 0x2700

# Typographic characters that small fonts often lack.
SUBSTITUTES = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00a0": " ", "\u2669": "\u266a",
}


@dataclass(frozen=True)
class Glyph:
    bitmap: np.ndarray  # bool, rows x cols
    x_offset: int
    y_offset: int       # distance from baseline to the bitmap's bottom row
    advance: int


class Font:
    def __init__(self, glyphs: dict[int, Glyph], ascent: int, descent: int):
        self.glyphs = glyphs
        self.ascent = ascent
        self.descent = descent
        self.height = ascent + descent
        self.render = lru_cache(maxsize=256)(self._render)

    def width(self, text: str) -> int:
        return self.render(text).shape[1]

    def can_show(self, text: str) -> bool:
        """False when most of the text is in a script this font does not have."""
        letters = [c for c in text if not c.isspace()]
        missing = sum(1 for c in letters if not self._lookup(c))
        return not letters or missing / len(letters) < 0.3

    def _lookup(self, char: str) -> list[Glyph]:
        """Glyphs for a character, falling back to a close ASCII equivalent."""
        if ord(char) in self.glyphs:
            return [self.glyphs[ord(char)]]
        fallback = SUBSTITUTES.get(char)
        if fallback is None:
            # Strip accents: e-acute becomes e.
            decomposed = unicodedata.normalize("NFKD", char)
            fallback = "".join(c for c in decomposed if not unicodedata.combining(c))
        return [self.glyphs[ord(c)] for c in fallback if ord(c) in self.glyphs]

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


@lru_cache(maxsize=None)
def load_font(name: str) -> Font:
    """Load a font by name ("6x10") from fonts/, or by path to any .bdf file."""
    path = Path(name)
    if path.suffix != ".bdf":
        path = FONT_DIR / f"{name}.bdf"
    if not path.exists():
        raise FileNotFoundError(f"font not found: {path}")
    return parse_bdf(path.read_text(encoding="latin-1"))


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
