"""The phone page, over real HTTP, driving the real app with music playing."""
import json
import time
import urllib.error
import urllib.request

import pytest

from lyric_matrix import remote as remote_module
from lyric_matrix.app import App
from lyric_matrix.config import load_config
from lyric_matrix.display import MemoryDisplay
from lyric_matrix.remote import RemoteControl

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(port, path, body=None, kind="application/json", host="ledboard.local"):
    data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data, {"Content-Type": kind, "Host": host})
    try:
        with OPENER.open(request, timeout=5) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, b""


class Board:
    """The real app with the demo song playing, and a phone tapping on it."""

    def __init__(self, config, size, power=None):
        config.transitions.update(seconds=0.1, lyrics_seconds=0.1)
        self.app = App(config, MemoryDisplay(*size), demo=True, power=power,
                       listener=remote_module.listen("127.0.0.1", 0))      # any free port
        self.port = self.app._remote.port
        self.app._demo._resume_at = 0
        self.app._demo.start()
        self.app._remote.start()

    def tap(self, action, value=""):
        assert ask(self.port, "/do", {"action": action, "value": value})[0] == 200

    def wait(self, check, **wanted):
        for _ in range(400):
            self.app.frame(1 / 60)
            state = json.loads(ask(self.port, "/state")[1])
            if all(state[k] == v for k, v in wanted.items()) and self.app.manager.incoming is None and check(state):
                return state
            time.sleep(0.005)
        raise AssertionError(f"wanted {wanted}, got {state}")

    def until(self, **wanted):
        return self.wait(lambda state: True, **wanted)


@pytest.fixture(params=[(64, 32), (128, 32)], ids=["one panel", "two panels"])
def board(request, config):
    board = Board(config, request.param)
    yield board
    board.app.close()


def test_switching_screens_during_a_song(board):
    assert "Paper Satellites" in board.until(showing="spotify_lyrics", auto=True)["song"]
    board.tap("show", "fire")
    board.until(showing="fire", pinned="fire", auto=False)
    assert board.app.display.frame.any()
    board.tap("next")
    board.until(showing="starfield", pinned="")
    board.tap("auto")
    board.until(showing="spotify_lyrics", auto=True)
    board.tap("screen_off")
    board.until(dark=True)
    assert not board.app.display.frame.any()
    board.tap("next")                   # asking for a screen turns it back on
    board.until(dark=False, auto=False)
    assert board.app.display.frame.any()


def test_every_setting_works_now_and_after_a_restart(board, tmp_path):
    changes = {"display.brightness": 40, "display.night.enabled": True, "display.night.start": "00:00",
               "display.night.end": "23:59", "display.night.brightness": 7, "spotify.show": "title",
               "lyrics.offset_ms": -200, "rotation.dwell_seconds": 30, "rotation.skip": ["fire"]}
    board.until(showing="spotify_lyrics")
    board.tap("set", ["display.brightness", 40])
    board.wait(lambda state: board.app._brightness == 40)
    before = board.app.display.frame.copy()
    for name, value in changes.items():
        board.tap("set", [name, value])
    board.until(settings=changes)
    mode = next(m for m in board.app.manager.modes if m.priority)
    assert (mode.settings["show"], mode.settings["offset_ms"]) == ("title", -200)
    assert (before != board.app.display.frame).any()
    assert {m.dwell for m in board.app.manager.modes if not m.priority} == {30}

    board.app.close()
    home = tmp_path / "config.yaml"
    home.write_text(f"paths: {{data: {json.dumps(str(tmp_path / 'data'))}}}\ndisplay: {{brightness: 90}}\n")
    again = load_config(home)
    assert (again.display.brightness, again.display.night.brightness, again.spotify.show) == (40, 7, "title")
    assert again.rotation.skip == ["fire"] and again.display.chain == 2
    assert load_config(home, ["display.brightness=55"]).display.brightness == 55     # --set still wins
    for broken in ("{", "[]", '{"display.brightness": 900, "hardware.gpio_slowdown": 9}'):
        (tmp_path / "data" / "phone.json").write_text(broken)
        assert load_config(home).display.brightness == 90


def test_starting_on_one_screen_still_lets_the_phone_switch(config):
    board = Board(config, (64, 32))
    board.app.manager.locked = "fire"
    try:
        board.until(showing="fire", pinned="fire", auto=False)
        board.tap("next")
        board.until(showing="starfield", pinned="")
        board.tap("auto")
        board.until(showing="spotify_lyrics", auto=True)
    finally:
        board.app.close()


def test_power_buttons(config):
    asked = []
    board = Board(config, (64, 32), power=lambda action: asked.append(action) or "it broke")
    try:
        board.tap("shutdown")
        board.until(notice="it broke")
        board.tap("restart")
        board.wait(lambda state: asked == ["shutdown", "restart"])
        board.app._power = None         # on a computer, so nothing must happen to it
        board.tap("shutdown")
        board.wait(lambda state: "finished board" in state["notice"])
    finally:
        board.app.close()
    assert len(asked) == 2


def test_power_runs_only_what_the_installer_allowed(monkeypatch):
    ran = []

    class Result:
        returncode, stderr = 1, "a password is required"

    monkeypatch.setattr(remote_module.subprocess, "run", lambda command, **_: ran.append(command) or Result)
    assert "install_pi.sh" in remote_module.system_power("shutdown")
    Result.returncode = 0
    assert remote_module.system_power("restart") == ""
    assert ran == [["sudo", "-n", "/usr/bin/systemctl", "poweroff"], ["sudo", "-n", "/usr/bin/systemctl", "reboot"]]


def test_bad_requests_change_nothing():
    taps = []
    remote = RemoteControl(remote_module.listen("127.0.0.1", 0), dict, taps.append)
    remote.start()
    try:
        assert b"<title>LED board" in ask(remote.port, "/")[1]
        assert ask(remote.port, "/config.yaml")[0] == 404
        assert ask(remote.port, "/do", {"action": "quit"})[0] == 400
        assert ask(remote.port, "/do", {"action": "show", "value": ["x"]})[0] == 400
        assert ask(remote.port, "/do", b"[]")[0] == 400
        assert ask(remote.port, "/do", b"x" * 5000)[0] == 400
        for name, value in (("spotify.client_secret", "x"), ("display.brightness", 0), ("display.brightness", True),
                            ("display.night.start", "25:00"), ("rotation.skip", "fire"), (["x"], 1)):
            assert ask(remote.port, "/do", {"action": "set", "value": [name, value]})[0] == 400
        # Other websites: a plain form, and a name of theirs pointed at this machine.
        assert ask(remote.port, "/do", {"action": "next"}, kind="text/plain")[0] == 403
        assert ask(remote.port, "/do", {"action": "next"}, host="evil.example.com")[0] == 403
        assert ask(remote.port, "/state", host="evil.example.com:8080")[0] == 403
        assert ask(remote.port, "/state", host="192.168.1.20:8080")[0] == 200
        assert taps == [("opened", "")]
    finally:
        remote.stop()


def test_a_busy_port_falls_back_and_never_stops_the_display(monkeypatch):
    with remote_module.listen("127.0.0.1", 0) as first, remote_module.listen("127.0.0.1", 0) as second:
        busy, spare = first.getsockname()[1], second.getsockname()[1]
        monkeypatch.setattr(remote_module, "SPARE_PORT", 0)
        with remote_module.listen("127.0.0.1", busy) as other:
            assert other.getsockname()[1] not in (0, busy)
        monkeypatch.setattr(remote_module, "SPARE_PORT", spare)
        assert remote_module.listen("127.0.0.1", busy) is None


def test_the_code_shows_until_a_phone_opens_the_page(config, monkeypatch):
    monkeypatch.setattr("lyric_matrix.app.local_address", lambda: "192.168.1.20")
    app = App(config, MemoryDisplay(64, 32), demo=True, listener=remote_module.listen("0.0.0.0", 0))
    app._remote.start()
    code = app._code
    try:
        app.frame(0.02)
        assert code.frame() is not None and app.display.frame.max() > 150
        app._commands.put(("screen_off", ""))
        app.frame(0.02)
        assert app.display.frame.any()       # the code still shows on a dark screen
        ask(app._remote.port, "/state")
        app.frame(0.02)
        assert code.frame() is not None      # a page that was already open does not count
        ask(app._remote.port, "/")
        app.frame(0.02)
        assert code.frame() is None and not app.display.frame.any()
        ask(app._remote.port, "/do", {"action": "code"})
        app.frame(0.02)
        assert code.frame() is not None
    finally:
        app.close()
