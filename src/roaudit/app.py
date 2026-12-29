"""A small local app: drop a place file or folder on a page in your own browser.

The server listens on 127.0.0.1 only, behind a random address, and keeps files in memory.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import socket
import threading
import time
import webbrowser
from importlib.resources import files
from pathlib import Path

from . import __version__
from .engine import scan, scan_files
from .exports import summary
from .report import render_html

MAX_UPLOAD = 1024**3
#: Seconds without a sign of life from the page before the app closes itself.
IDLE_LIMIT = 15 * 60
GOODBYE = 8


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reuse would let another program take over this address.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class App:
    def __init__(self, target: Path | None = None, port: int = 0) -> None:
        self.target = target
        self.token = secrets.token_urlsafe(18)
        self.lock = threading.Lock()
        self.last: dict | None = None
        self.deadline = time.monotonic() + IDLE_LIMIT
        app = self

        class Handler(_Handler):
            owner = app

        self.pages: set[bytes] = set()
        self.server = _Server(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/{self.token}/"

    def touch(self, seconds: float = IDLE_LIMIT) -> None:
        self.deadline = time.monotonic() + seconds

    def page_opened(self, page: bytes) -> None:
        if page:
            self.pages.add(page[:64])
        self.touch()

    def page_closed(self, page: bytes) -> None:
        """Stop soon after the last page closes. A reload opens a page again in time."""
        self.pages.discard(page[:64])
        self.touch(IDLE_LIMIT if self.pages else GOODBYE)

    def run(self) -> None:
        threading.Thread(target=self._watch, daemon=True).start()
        try:
            self.server.serve_forever(poll_interval=0.2)
        finally:
            self.server.server_close()

    def stop(self) -> None:
        self.server.shutdown()

    def _watch(self) -> None:
        while time.monotonic() < self.deadline:
            time.sleep(0.5)
        self.stop()

    def scan_target(self) -> dict:
        if self.target is None:
            raise ValueError("no file was chosen when the app started")
        notes: list[str] = []
        excerpts: dict = {}
        report = scan(self.target, discover_files=True, notes=notes, excerpts=excerpts)
        return self._answer(report, self.target.name, notes, excerpts)

    def scan_upload(self, name: str, uploaded: dict[str, bytes]) -> dict:
        notes: list[str] = []
        excerpts: dict = {}
        return self._answer(scan_files(uploaded, notes, excerpts), name, notes, excerpts)

    def _answer(self, report: dict, name: str, notes: list[str], excerpts: dict) -> dict:
        self.last = report
        html = render_html(report, excerpts, embedded=True)
        return {"name": name, "summary": summary(report), "notes": notes, "html": html}


def unpack(body: bytes) -> tuple[str, dict[str, bytes]]:
    """Split an upload: a 4-byte length, a JSON header and the files one after another."""
    size = int.from_bytes(body[:4], "big")
    header = json.loads(body[4 : 4 + size])
    position, uploaded = 4 + size, {}
    for entry in header["files"]:
        path, length = entry["path"], entry["size"]
        if not isinstance(path, str) or type(length) is not int or length < 0:
            raise ValueError("invalid upload")
        uploaded[path.replace("\\", "/")] = body[position : position + length]
        position += length
    if position != len(body):
        raise ValueError("the upload is incomplete")
    return str(header.get("name", "")), uploaded


def page(target: Path | None) -> tuple[str, str]:
    """Return the start page and the script hashes its security policy must allow."""
    assets = files("roaudit").joinpath("assets")
    # The report opens in a frame that inherits the policy of this page.
    script, report = (assets.joinpath(name).read_text("utf-8").strip() for name in ("app.js", "report.js"))
    hashes = " ".join(
        f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"
        for text in (script, report)
    )
    start = json.dumps({"target": target.name if target else None}).replace("<", "\\u003c")
    html = (
        assets.joinpath("app.html")
        .read_text("utf-8")
        .replace("{{logo}}", assets.joinpath("logo.svg").read_text("utf-8").strip())
        .replace("{{version}}", __version__)
        .replace("{{script}}", script)
        .replace("{{start}}", start)  # Last, because it holds a file name.
    )
    return html, hashes


class _Handler(http.server.BaseHTTPRequestHandler):
    owner: App
    server_version = "RoAudit"
    sys_version = ""

    def log_message(self, *_: object) -> None:
        """Keep file names out of the console."""

    def _parts(self) -> tuple[str, str]:
        """Split "/token/action". Anything else gives an empty token."""
        pieces = self.path.split("/", 2)
        if len(pieces) == 2 and not pieces[0]:
            return pieces[1], "?"
        return (pieces[1], pieces[2]) if len(pieces) == 3 and not pieces[0] else ("", "")

    def _allowed(self) -> bool:
        # The host check stops other websites from reaching the app through a changed DNS name.
        hosts = {f"127.0.0.1:{self.owner.port}", f"localhost:{self.owner.port}"}
        origin = self.headers.get("Origin")
        return (
            self.headers.get("Host") in hosts
            and (origin is None or origin.removeprefix("http://") in hosts)
            and secrets.compare_digest(self._parts()[0].encode(), self.owner.token.encode())
        )

    def _send(self, status: int, body: bytes, kind: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value: dict) -> None:
        self._send(status, json.dumps(value).encode(), "application/json")

    def do_GET(self) -> None:
        if not self._allowed():
            self._send(404, b"Not found", "text/plain")
            return
        self.owner.touch()
        action = self._parts()[1]
        if action == "?":  # The address without its last slash.
            self._send(302, b"", "text/plain", {"Location": f"/{self.owner.token}/"})
        elif action == "":
            html, hashes = page(self.owner.target)
            policy = (
                f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; "
                "connect-src 'self'; frame-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
            self._send(200, html.encode(), "text/html; charset=utf-8", {"Content-Security-Policy": policy})
        elif action == "report" and self.owner.last is not None:
            # A saved report may be shared, so it leaves out the code lines shown on screen.
            self._send(200, render_html(self.owner.last).encode(), "text/html; charset=utf-8")
        elif action == "example":
            data = files("roaudit").joinpath("assets", "example.rbxlx").read_bytes()
            self._send(200, data, "application/octet-stream")
        else:
            self._send(404, b"Not found", "text/plain")

    def do_POST(self) -> None:
        given = self.headers.get("Content-Length") or "0"
        length = int(given) if given.isascii() and given.isdecimal() else MAX_UPLOAD + 1
        if not self._allowed() or length > MAX_UPLOAD:
            self.close_connection = True
            self._send(404 if length <= MAX_UPLOAD else 413, b"Not accepted", "text/plain")
            return
        body = self.rfile.read(length)
        action = self._parts()[1]
        if action in {"bye", "alive"}:
            (self.owner.page_closed if action == "bye" else self.owner.page_opened)(body)
            self._json(200, {})
            return
        self.owner.touch()
        try:
            with self.owner.lock:
                if action == "scan":
                    answer = self.owner.scan_upload(*unpack(body))
                elif action == "rescan":
                    answer = self.owner.scan_target()
                else:
                    self._send(404, b"Not found", "text/plain")
                    return
            self._json(200, answer)
        except (ValueError, KeyError, TypeError) as error:
            text = str(error) if isinstance(error, ValueError) else "the upload could not be read"
            self._json(422, {"error": text[:1].upper() + text[1:]})
        except (OSError, RecursionError, MemoryError):
            self._json(422, {"error": "The file could not be read. Check that it still exists."})
        finally:
            self.owner.touch()


def launch(target: Path | None, open_browser: bool = True, port: int = 0) -> App:
    app = App(target, port)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, [app.url]).start()
    return app
