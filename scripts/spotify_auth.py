#!/usr/bin/env python3
"""Log in to Spotify once and save the refresh token.

Run it on a computer with a browser. It asks for your app's Client ID and Client
secret if config.yaml does not have them yet, and saves them there:

    python scripts/spotify_auth.py

Then send it to the Pi:

    ./scripts/send_to_pi.sh you@ledboard.local --push-login

To run it on the
Pi itself, forward the port from your computer first, then open the printed link:

    ssh -L 8888:127.0.0.1:8888 you@ledboard.local
    python scripts/spotify_auth.py --no-browser
"""
from __future__ import annotations

import argparse
import getpass
import html
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.config import DEFAULTS_PATH, load_config, set_value                                             # noqa: E402
from lyric_matrix.services.spotify import SCOPES, SpotifyError, Token, TokenStore, request_token  # noqa: E402

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
WAIT_SECONDS = 300


def wait_for_callback(host: str, port: int, path: str, state: str) -> str:
    """Serve one page on localhost and return the code Spotify sends to it."""
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path != path:             # browsers also ask for /favicon.ico
                self.send_error(404)
                return
            if not secrets.compare_digest(query.get("state", ""), state):
                message = "That response did not come from this login attempt. Run the script again."
            elif "code" in query:
                result["code"] = query["code"]
                message = "Logged in. You can close this tab."
            else:
                result["error"] = query.get("error", "unknown error")
                message = f"Spotify said: {result['error']}"
            body = f"<h2 style='font-family:sans-serif'>{html.escape(message)}</h2>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass    # the default logger would print the code

    deadline = time.monotonic() + WAIT_SECONDS
    with HTTPServer((host, port), Handler) as server:
        server.timeout = 1
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if "code" not in result:
        sys.exit(f"Login failed: {result.get('error', 'nobody finished logging in within 5 minutes')}")
    return result["code"]


def save_app_keys(path: Path, saved: dict, client_id: str, client_secret: str) -> None:
    """Remember keys that were typed in, now that Spotify has accepted them."""
    if (saved["client_id"], saved["client_secret"]) == (client_id, client_secret):
        return
    text = (path if path.exists() else DEFAULTS_PATH).read_text()
    text = set_value(text, "spotify", "client_id", client_id)
    text = set_value(text, "spotify", "client_secret", client_secret)
    path.touch(mode=0o600)
    path.chmod(0o600)       # only you can read it
    path.write_text(text)
    print(f"Saved your app keys to {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--client-id", default="", help="your app's Client ID")
    parser.add_argument("--new-secret", action="store_true", help="ask for the Client secret again")
    parser.add_argument("--no-browser", action="store_true", help="print the link instead of opening it")
    args = parser.parse_args()

    config = load_config(args.config)
    spotify = config.spotify
    client_id = args.client_id or spotify.client_id or input("Client ID, from your app's page: ").strip()
    client_secret = "" if args.new_secret else spotify.client_secret
    if not client_secret:
        print("On your app's page, copy the Client secret. Paste it here and press Return.")
        client_secret = getpass.getpass("Client secret (stays hidden): ").strip()
    if not client_id or not client_secret:
        sys.exit("Both are needed. The README says where to find them.")
    redirect = urlparse(spotify.redirect_uri)
    if redirect.hostname != "127.0.0.1" or not redirect.port:
        sys.exit("redirect_uri must look like http://127.0.0.1:8888/callback. Spotify rejects 'localhost'.")

    state = secrets.token_urlsafe(16)
    link = f"{AUTHORIZE_URL}?" + urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": spotify.redirect_uri,
        "scope": SCOPES, "state": state,
    })
    print(f"Open this link if a browser does not open by itself:\n\n{link}\n")
    if not args.no_browser:
        webbrowser.open(link)

    code = wait_for_callback(redirect.hostname, redirect.port, redirect.path, state)
    try:
        body = request_token(client_id, client_secret, {
            "grant_type": "authorization_code", "code": code, "redirect_uri": spotify.redirect_uri,
        })
    except SpotifyError as error:
        sys.exit(f"Could not get a token: {error}\nIf the secret was wrong, run this again with --new-secret.")
    save_app_keys(config.source_path, spotify, client_id, client_secret)

    now = time.time()
    path = config.paths.data / "spotify_token.json"
    TokenStore(path).save(Token(body["refresh_token"], body["access_token"], now + body["expires_in"], now))
    print(f"Saved to {path}")
    print("If the display runs on another machine, send it over with ./scripts/send_to_pi.sh and --push-login.")


if __name__ == "__main__":
    main()
