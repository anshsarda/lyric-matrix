import numpy as np
import pytest

from lyric_matrix import qr
from lyric_matrix.fonts import load_font
from lyric_matrix.phone_code import SECONDS, WAIT_FOR_WIFI, PhoneCode

# Made with a separate, well known program: segno.make("HTTP://192.168.1.20", error="l", mask=0, boost_error=False)
KNOWN = """
#######...#.#.#######
#.....#.....#.#.....#
#.###.#.#.#...#.###.#
#.###.#.....#.#.###.#
#.###.#..#..#.#.###.#
#.....#..###..#.....#
#######.#.#.#.#######
........#.##.........
###.#####.#.###...#..
#.##.#.###.#..#######
#####.#.###.#.##.....
##.##..#####....#....
#.....#####.#..##...#
........####........#
#######.##.##.#..##..
#.....#.#..##.....#..
#.###.#.##.####.##...
#.###.#.....####.###.
#.###.#.####.#...##.#
#.....#.#....###..###
#######.#...##.#.#..#
"""


def test_matches_a_known_good_code():
    rows = ["".join("#" if dark else "." for dark in row) for row in qr.make("HTTP://192.168.1.20")]
    assert rows == KNOWN.split()


def test_picks_a_size_or_says_no():
    assert qr.make("HTTP://192.168.100.200").shape == (21, 21)
    assert qr.make("HTTP://192.168.100.200:8080").shape == (25, 25)
    assert qr.make("A" * 48) is None
    assert qr.make("http://lower.case") is None


@pytest.mark.parametrize("size", [(64, 32), (128, 32), (64, 64), (32, 32), (32, 16)])
@pytest.mark.parametrize("name, port", [("ledboard.local", 80), ("ledsim.local", 8080), ("", 8080)])
def test_fits_every_panel(clock, size, name, port):
    code = PhoneCode(*size, load_font("tom-thumb"), port, name, lambda: "192.168.100.200", clock)
    frame = code.frame()
    assert frame.shape == (size[1], size[0], 3) and frame.any()


def test_waits_for_wifi_then_goes_away(clock):
    addresses = ["127.0.0.1", "127.0.0.1", "10.0.0.7"]
    code = PhoneCode(64, 32, load_font("tom-thumb"), 80, "ledboard.local", lambda: addresses.pop(0), clock)
    assert code.frame() is None and code.frame() is None and len(addresses) == 2     # asks once a second
    clock.now += 1.1
    assert code.frame() is None
    clock.now += 1.1
    assert np.any(code.frame())
    clock.now += SECONDS + 1
    assert code.frame() is None

    offline = PhoneCode(64, 32, load_font("tom-thumb"), 80, "", lambda: "127.0.0.1", clock)
    clock.now += WAIT_FOR_WIFI + 1
    offline._find_address = lambda: "10.0.0.7"
    assert offline.frame() is None       # too late to be useful, so don't interrupt
