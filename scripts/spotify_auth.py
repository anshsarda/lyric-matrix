#!/usr/bin/env python3
"""Log in to Spotify once and save the refresh token.

Run it on a computer with a browser:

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
import html
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lyric_matrix.config import load_config                                             # noqa: E402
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--no-browser", action="store_true", help="print the link instead of opening it")
    args = parser.parse_args()

    config = load_config(args.config)
    spotify = config.spotify
    if not spotify.client_id or not spotify.client_secret:
        sys.exit("Put your client_id and client_secret in config.yaml first. The README says where to get them.")
    redirect = urlparse(spotify.redirect_uri)
    if redirect.hostname != "127.0.0.1" or not redirect.port:
        sys.exit("redirect_uri must look like http://127.0.0.1:8888/callback. Spotify rejects 'localhost'.")

    state = secrets.token_urlsafe(16)
    link = f"{AUTHORIZE_URL}?" + urlencode({
        "client_id": spotify.client_id, "response_type": "code", "redirect_uri": spotify.redirect_uri,
        "scope": SCOPES, "state": state,
    })
    print(f"Open this link if a browser does not open by itself:\n\n{link}\n")
    if not args.no_browser:
        webbrowser.open(link)

    code = wait_for_callback(redirect.hostname, redirect.port, redirect.path, state)
    try:
        body = request_token(spotify.client_id, spotify.client_secret, {
            "grant_type": "authorization_code", "code": code, "redirect_uri": spotify.redirect_uri,
        })
    except SpotifyError as error:
        sys.exit(f"Could not get a token: {error}")

    now = time.time()
    path = config.paths.data / "spotify_token.json"
    TokenStore(path).save(Token(body["refresh_token"], body["access_token"], now + body["expires_in"], now))
    print(f"Saved to {path}")
    print("If the display runs on another machine, copy that file to the same place there.")


if __name__ == "__main__":
    main()
