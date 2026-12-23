"""The things that go wrong in weeks of running: lost Wi-Fi, bad files, power cuts, strange songs."""
import socket
import stat
import threading

import numpy as np
import pytest

from lyric_matrix import fonts, manager as manager_module
from lyric_matrix.app import App
from lyric_matrix.config import ConfigError, load_config
from lyric_matrix.display import MemoryDisplay
from lyric_matrix.files import save_text
from lyric_matrix.fonts import left_to_right, load_font, tidy
from lyric_matrix.modes.now_playing import NowPlaying
from lyric_matrix.remote import _Server, _handler
from lyric_matrix.services import spotify as spotify_module
from lyric_matrix.services.playback import PlaybackState
from lyric_matrix.services.spotify import (AuthRequired, RateLimited, SpotifyError, SpotifyPoller, Token, TokenStore,
                                           parse_track)
from lyric_matrix.services.worker import PeriodicWorker


class FakeClient:
    """Raises or returns whatever is next in line."""
    login_age = 0

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = 0

    def reload_token(self):
        return False

    def currently_playing(self):
        self.asked += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


NOTHING = (None, 0.0, False, 0.0)


def poller(*answers):
    return SpotifyPoller(FakeClient(*answers), PlaybackState(), 1.0, lambda track: None)


# ---- files ---------------------------------------------------------------

def test_saving_replaces_the_whole_file_and_keeps_its_permissions(tmp_path):
    path = tmp_path / "new folder" / "a.json"
    save_text(path, "one", private=True)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    (path.parent / "a.json.new").write_text("half a fi")     # left behind by a power cut
    save_text(path, "two")
    assert path.read_text() == "two"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["a.json"]


@pytest.mark.parametrize("content", [b"", b"\x00" * 200, b"[]", b"null", b'{"refresh_token": "x"', b"\xff\xfe"])
def test_the_app_starts_with_damaged_files(config, content):
    data = config.paths.data
    data.mkdir()
    for name in ("spotify_token.json", "phone.json", "last_album.json"):
        (data / name).write_bytes(content)
    config.spotify.update(client_id="id", client_secret="secret")
    app = App(config, MemoryDisplay(64, 32))
    app.frame(0.02)
    assert not app._poller._client._token


def test_an_unreadable_login_is_not_fatal(tmp_path):
    (tmp_path / "token").mkdir()            # reading a folder fails like a permission problem does
    assert TokenStore(tmp_path / "token").load() is None


@pytest.mark.parametrize("text", ["display: {brightness: bright}", "rotation: {skip: fire}", "rotation: {order: null}",
                                  "weather: {latitude: north}", "weather: {refresh_minutes: 0}"])
def test_wrong_kinds_of_values_get_a_readable_error(tmp_path, text):
    (tmp_path / "config.yaml").write_text(text)
    with pytest.raises(ConfigError):
        load_config(tmp_path / "config.yaml")


# ---- Spotify -------------------------------------------------------------

def test_a_refused_login_is_tried_again_later(monkeypatch, clock):
    monkeypatch.setattr(spotify_module.time, "monotonic", clock)
    it = poller(AuthRequired("bad day"), NOTHING)
    it.step()
    it.step()
    assert it._client.asked == 1 and it.auth_required.is_set()
    clock.now += spotify_module.LOGIN_RETRY_SECONDS + 1
    it.step()
    assert it._client.asked == 2 and not it.auth_required.is_set()


def test_a_new_login_is_never_overwritten_by_the_old_one(tmp_path, monkeypatch):
    store = TokenStore(tmp_path / "token.json")
    store.save(Token("old", "", 0, authorized_at=100))
    client = spotify_module.SpotifyClient("id", "secret", store)
    store.save(Token("new", "", 0, authorized_at=200))      # send_to_pi.sh --push-login
    used = []
    monkeypatch.setattr(spotify_module, "request_token",
                        lambda _id, _secret, form, _session: used.append(form["refresh_token"]) or {"access_token": "a"})
    client._valid_token(False)
    assert used == ["new"]
    assert store.load().refresh_token == "new"


def test_the_phone_page_hears_about_long_trouble_only():
    it = poller(SpotifyError("no network"))
    for _ in range(3):
        it.step()
    assert it.problem == ""
    it.step()
    assert "can't reach Spotify" in it.problem
    it._client.answers = [SpotifyError("/me returned 403: no")]
    it.step()
    assert "Premium" in it.problem
    it._client.answers = [RateLimited(7200)]
    it.step()
    assert "about 2 hours" in it.problem
    it._client.answers = [NOTHING]
    it.step()
    assert it.problem == ""


@pytest.mark.parametrize("header", ["nan", "inf", "-5", "soon", "999999999999"])
def test_strange_retry_after_headers(header):
    class Response:
        headers = {"Retry-After": header}

        def json(self):
            raise ValueError

    assert 1 <= spotify_module._rate_limit_from(Response()).retry_after <= spotify_module.LONGEST_WAIT


def test_a_silent_board_asks_less_often(monkeypatch, clock):
    monkeypatch.setattr(spotify_module.time, "monotonic", clock)
    it = poller(NOTHING)
    assert it.step() == 1.0
    clock.now += spotify_module.QUIET_AFTER + 1
    assert it.step() == spotify_module.QUIET_POLL_SECONDS


@pytest.mark.parametrize("item", [
    {"type": "track"},
    {"type": "track", "name": None, "artists": None, "album": None, "duration_ms": None},
    {"type": "track", "name": "x", "artists": [None, {"name": None}, {}], "album": {"images": [{}, {"width": None}]}},
])
def test_songs_with_missing_details(item):
    track = parse_track(item)
    assert track.name and track.art_url == ""


def test_a_worker_outlives_any_answer():
    calls, done = [], threading.Event()

    class Odd(PeriodicWorker):
        error_wait = 0.01

        def step(self):
            calls.append(1)
            if len(calls) == 1:
                return None
            if len(calls) == 2:
                raise RuntimeError
            done.set()
            return float("inf")

    worker = Odd()
    worker.start()
    assert done.wait(5)
    assert worker._thread.is_alive()
    worker.stop()


# ---- running for weeks ---------------------------------------------------

def test_a_screen_left_on_for_days_starts_over(config, monkeypatch):
    config.transitions["style"] = "cut"
    app = App(config, MemoryDisplay(64, 32), demo=True)
    app.manager.show("vinyl")
    while app.manager.current is None or app.manager.incoming:
        app.frame(0.05)
    vinyl = app.manager.current
    vinyl._time = 1e6
    app.manager._since_setup = manager_module.START_OVER
    app.frame(0.05)
    assert app.manager.current is vinyl and vinyl._time < 1


def test_a_broken_command_or_code_does_not_stop_the_board(config):
    app = App(config, MemoryDisplay(64, 32), demo=True)

    class Broken:
        def frame(self):
            raise OSError("too many open files")

    app._code = Broken()
    app._commands.put(("set", None))
    app._commands.put(("screen_off", ""))
    app.frame(0.02)
    assert app._code is None and app._dark


def test_a_phone_that_hangs_up_is_not_worth_a_traceback(capfd):
    server = _Server(socket.create_server(("127.0.0.1", 0)), _handler(dict, print))
    try:
        raise BrokenPipeError
    except BrokenPipeError:
        server.handle_error(None, None)
    server.server_close()
    assert capfd.readouterr().err == ""


# ---- titles --------------------------------------------------------------

@pytest.mark.parametrize("title, artist", [
    ("夜に駆ける", "YOASOBI"), ("봄날", "방탄소년단"), ("月亮代表我的心", "鄧麗君"), ("告白气球", "周杰伦"),
    ("Pretender", "Official髭男dism"), ("アイドル (Remix)", "ヨルシカ, 米津玄師"), ("Straße nach Ænima", "Łona & Mø"),
    ("שיר אהבה", "עומר אדם")])
def test_other_scripts_have_no_question_marks(config, title, artist):
    mode = NowPlaying(64, 32, None, {}, load_font("6x10"), load_font("tom-thumb"), 90)
    choices = [(load_font("9x18B"), 1), (load_font("6x10"), 2)]
    for text in (title, artist):
        font, rows = mode._fit(text, choices, load_font("5x7"))
        assert all(font.can_show(row) for row in rows)


def test_japanese_breaks_between_characters_and_english_between_words(config):
    mode = NowPlaying(64, 32, None, {}, load_font("6x10"), load_font("tom-thumb"), 90)
    font = load_font("6x10")
    rows = mode._wrap(font, "月亮代表我的心")
    assert len(rows) == 2 and "".join(rows) == "月亮代表我的心"
    assert mode._wrap(font, "Hotel California") == ["Hotel", "California"]


@pytest.mark.parametrize("before, after", [
    ("Happy 😀🎉", "Happy"), ("👍🏽 Yes ❤️ no", "Yes ❤ no"), ("e\u0301te\u0301\n new\tline", "été new line"),
    ("🔥🔥", "🔥🔥"), ("", "")])
def test_tidy(before, after):
    assert tidy(before) == after


def test_hebrew_runs_right_to_left_and_english_does_not():
    assert left_to_right("אבג (Remix 20)") == "(20 Remix) גבא"
    assert left_to_right("Song (Remix)") == "Song (Remix)"


@pytest.mark.parametrize("text", ["", " ", "\x00\x07", "🔥" * 300, "\u202e\u200d", "a" * 5000, "\ud800", "\U0010ffff", "한" * 200])
def test_nothing_in_a_title_can_crash_it(config, text):
    mode = NowPlaying(64, 32, None, {}, load_font("6x10"), load_font("tom-thumb"), 90)
    font, rows = mode._fit(text, [(load_font("9x18B"), 1), (load_font("6x10"), 2)], load_font("6x10"))
    for row in rows:
        assert font.render(row).shape[0] == font.height


def test_every_wide_character_fits_between_the_lines():
    glyphs = fonts.wide_glyphs()
    assert len(glyphs) > 20000
    assert all(g.bitmap.shape == (10, 10) and g.advance <= 10 for g in glyphs.values())
    image = load_font("6x10").render("夜")
    assert image.shape == (10, 10) and np.count_nonzero(image) > 20
