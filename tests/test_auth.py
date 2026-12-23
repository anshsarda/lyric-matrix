"""The whole Spotify login, with a pretend browser and a pretend Spotify."""
import json
import stat
import sys
import threading
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import spotify_auth                                                  # noqa: E402
from lyric_matrix.services.spotify import AuthRequired               # noqa: E402

SECRET = "0123456789e0123456789"


@pytest.fixture
def login(tmp_path, monkeypatch):
    config = tmp_path / "config.yaml"

    def browser(link):
        query = {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}
        back = f"{query['redirect_uri']}?code=yes&state={query['state']}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        threading.Timer(0.3, lambda: opener.open(back).read()).start()

    def run(*flags, answer=None):
        def token(client_id, client_secret, form):
            assert (client_id, client_secret, form["code"]) == ("my-id", SECRET, "yes")
            if answer:
                raise answer
            return {"refresh_token": "r", "access_token": "a", "expires_in": 3600}

        monkeypatch.setattr(spotify_auth, "request_token", token)
        monkeypatch.setattr(sys, "argv", ["spotify_auth.py", "--config", str(config), *flags])
        spotify_auth.main()

    # A free port, in case something on this machine uses 8888.
    config.write_text(f'spotify:\n  redirect_uri: "http://127.0.0.1:18888/callback"\npaths:\n  data: {tmp_path / "data"}\n')
    monkeypatch.setattr(spotify_auth.webbrowser, "open", browser)
    monkeypatch.setattr(spotify_auth.getpass, "getpass", lambda prompt: f" {SECRET}\n")
    return run, config, tmp_path / "data" / "spotify_token.json"


def test_login_asks_once_and_saves_privately(login, monkeypatch, capsys):
    run, config, token = login
    run("--client-id", "my-id")
    assert yaml.safe_load(config.read_text())["spotify"]["client_secret"] == SECRET
    assert json.loads(token.read_text())["refresh_token"] == "r"
    assert {stat.S_IMODE(p.stat().st_mode) for p in (config, token)} == {0o600}
    assert SECRET not in capsys.readouterr().out

    monkeypatch.setattr(spotify_auth.getpass, "getpass", lambda prompt: pytest.fail("asked again"))
    run()


def test_a_refused_secret_is_not_saved(login):
    run, config, token = login
    with pytest.raises(SystemExit, match="--new-secret"):
        run("--client-id", "my-id", answer=AuthRequired("invalid_client"))
    assert SECRET not in config.read_text() and not token.exists()
