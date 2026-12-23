"""The control page for your phone, and the restart and shut down buttons.

Anyone on the same Wi-Fi can open it. So it can only change what is on screen and
the settings listed in phone_settings.py, and it never shows keys or logins.
"""
from __future__ import annotations

import json
import logging
import re
import socket
import socketserver
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from . import phone_settings

log = logging.getLogger(__name__)

ACTIONS = {"next", "auto", "show", "screen_on", "screen_off", "restart", "shutdown", "set"}
MAX_BODY = 4000
PAGE = Path(__file__).with_name("remote.html")


class RemoteControl:
    """`status()` returns what the page shows. `send((action, value))` hands a tap to the render loop."""

    def __init__(self, host: str, port: int, status: Callable[[], dict], send: Callable[[tuple[str, Any]], None]):
        self.port = 0
        self._server: _Server | None = None
        try:
            self._server = _Server((host, port), _handler(status, send))
        except OSError as error:       # the display matters more than its remote
            log.warning("phone_page_off", extra={"port": port, "reason": str(error),
                                                 "fix": "choose another remote.port in config.yaml"})
            return
        self.port = self._server.server_address[1]

    def start(self) -> None:
        if self._server:
            threading.Thread(target=self._server.serve_forever, name="phone-page", daemon=True).start()
            log.info("phone_page_ready", extra={"port": self.port})

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # The usual one looks up this machine's name, which can hang for seconds on a Mac.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def _handler(status: Callable[[], dict], send: Callable[[tuple[str, Any]], None]):
    class Handler(BaseHTTPRequestHandler):
        timeout = 10       # a phone that wanders off must not hold a thread forever

        def do_GET(self) -> None:
            if not _is_our_address(self.headers.get("Host", "")):
                self._reply(403)
            elif self.path == "/":
                self._reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/state":
                self._reply(200, json.dumps(status()).encode(), "application/json")
            else:
                self._reply(404)

        def do_POST(self) -> None:
            # Browsers do not let other websites send JSON here, so a random page can't press buttons.
            if (self.path != "/do" or self.headers.get("Content-Type") != "application/json"
                    or not _is_our_address(self.headers.get("Host", ""))):
                self._reply(403)
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= MAX_BODY:
                    raise ValueError
                send(_read_tap(json.loads(self.rfile.read(length))))
            except ValueError:
                self._reply(400)
                return
            self._reply(200)

        def _reply(self, code: int, body: bytes = b"", kind: str = "text/plain") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass    # the page asks for news every two seconds
    return Handler


def _read_tap(body: Any) -> tuple[str, Any]:
    """Check what the page sent: {"action": "show", "value": "fire"}. Raises ValueError."""
    if not isinstance(body, dict) or body.get("action") not in ACTIONS:
        raise ValueError
    action, value = body["action"], body.get("value", "")
    if action == "set":
        if not isinstance(value, list) or len(value) != 2 or not phone_settings.valid(*value):
            raise ValueError
    elif not isinstance(value, str):
        raise ValueError
    return action, value


def _is_our_address(host: str) -> bool:
    """False for a public website's name that was pointed at this machine to get around the browser's rules."""
    name = re.sub(r":\d+$", "", host).lower()
    return (re.fullmatch(r"[\d.]+|\[[\da-f:.]+\]", name) is not None or "." not in name or name.endswith(".local")
            or name.partition(".")[0] == socket.gethostname().partition(".")[0].lower())


def local_address() -> str:
    """This machine's address on the Wi-Fi."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))     # sends nothing. It only picks the network that would be used
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def system_power(action: str) -> str:
    """Restart or shut down the Pi. Returns what went wrong, or nothing."""
    command = {"restart": "reboot", "shutdown": "poweroff"}[action]
    log.info("power", extra={"action": action})
    try:
        # install_pi.sh allows exactly these two commands without a password.
        result = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", command],
                                capture_output=True, text=True, timeout=30)
        problem = result.stderr.strip() if result.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as error:
        problem = str(error)
    if problem:
        log.error("power_failed", extra={"action": action, "reason": problem})
        return f"The Pi would not {'restart' if action == 'restart' else 'shut down'}. Run install_pi.sh on it again."
    return ""
