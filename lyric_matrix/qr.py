"""Makes the small QR codes that fit on a 32 pixel tall panel.

Only what a web address needs: capital letters, digits and a few symbols, in the
two smallest sizes (21 or 25 modules), with the lowest error correction.
"""
from __future__ import annotations

import numpy as np

CHARACTERS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
SIZES = {21: (19, 7), 25: (34, 10)}      # modules: (data bytes, error correction bytes)


def make(text: str) -> np.ndarray | None:
    """A square array where True is a dark module, or None if the text is too long or has other characters."""
    if any(character not in CHARACTERS for character in text):
        return None
    for size, (data_bytes, check_bytes) in SIZES.items():
        data = _data(text, data_bytes)
        if data:
            return _place(size, data + _check(data, check_bytes))
    return None


def _data(text: str, capacity: int) -> list[int]:
    """The text as bytes, filled up to `capacity`. Empty if it does not fit."""
    bits = f"0010{len(text):09b}"
    for i in range(0, len(text), 2):
        pair = [CHARACTERS.index(character) for character in text[i:i + 2]]
        bits += f"{pair[0] * 45 + pair[1]:011b}" if len(pair) == 2 else f"{pair[0]:06b}"
    if len(bits) > capacity * 8:
        return []
    bits += "0" * min(4, capacity * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    return data + [0xEC, 0x11] * ((capacity - len(data)) // 2) + [0xEC] * ((capacity - len(data)) % 2)


def _multiply(a: int, b: int) -> int:
    """In the number system QR codes use for error correction."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return result


def _check(data: list[int], count: int) -> list[int]:
    """Reed-Solomon error correction bytes."""
    generator, root = [1], 1
    for _ in range(count):
        shifted = [_multiply(value, root) for value in generator]
        generator = [a ^ b for a, b in zip([*generator, 0], [0, *shifted])]
        root = _multiply(root, 2)
    rest = data + [0] * count
    for i in range(len(data)):
        factor = rest[i]
        for j, value in enumerate(generator):
            rest[i + j] ^= _multiply(value, factor)
    return rest[-count:]


def _place(size: int, codewords: list[int]) -> np.ndarray:
    dark, fixed = np.zeros((size, size), bool), np.zeros((size, size), bool)

    # The three big corner squares, each with a blank border.
    ring = np.array([[max(abs(x), abs(y)) not in (2, 4) for x in range(-4, 5)] for y in range(-4, 5)])
    for row, column in ((3, 3), (3, size - 4), (size - 4, 3)):
        top, left = max(row - 4, 0), max(column - 4, 0)
        bottom, right = min(row + 5, size), min(column + 5, size)
        dark[top:bottom, left:right] = ring[top - row + 4:bottom - row + 4, left - column + 4:right - column + 4]
        fixed[top:bottom, left:right] = True

    # The dotted lines between them, and the small square on the bigger size.
    dark[6, 8:size - 8] = dark[8:size - 8, 6] = np.arange(8, size - 8) % 2 == 0
    fixed[6], fixed[:, 6] = True, True
    if size == 25:
        dark[16:21, 16:21] = [[max(abs(x), abs(y)) != 1 for x in range(-2, 3)] for y in range(-2, 3)]
        fixed[16:21, 16:21] = True

    # Two copies of "lowest error correction, pattern 0", which is always these 15 bits.
    for i, bit in enumerate("111011111000100"):
        first = (8, i + (i > 5)) if i < 8 else (15 - i - (i > 8), 8)
        second = (size - 1 - i, 8) if i < 7 else (8, size - 15 + i)
        for spot in (first, second):
            dark[spot], fixed[spot] = bit == "1", True
    dark[size - 8, 8] = fixed[size - 8, 8] = True

    # The data fills what is left, two columns at a time, up and then down.
    bits = iter("".join(f"{byte:08b}" for byte in codewords) + "0" * 7)
    up = True
    for right in [*range(size - 1, 6, -2), 5, 3, 1]:
        for row in range(size - 1, -1, -1) if up else range(size):
            for column in (right, right - 1):
                if not fixed[row, column]:
                    dark[row, column] = (next(bits) == "1") ^ ((row + column) % 2 == 0)
        up = not up
    return dark
