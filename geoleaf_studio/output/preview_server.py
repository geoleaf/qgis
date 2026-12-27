# SPDX-License-Identifier: GPL-2.0-or-later
"""Serves the preview to the browser of this computer, and to nothing else.

It listens on 127.0.0.1 only, on a port the system picks, under an address nobody can guess. A
request that names another host is refused: a site could otherwise point its own name here.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from threading import Thread
from typing import Any
from urllib.parse import unquote, urlsplit

from .preview_site import Site

_HOST = "127.0.0.1"
_PATIENCE = 30
_MAX_REPORT = 8192
_MAX_TEXT = 500
_RANGE = re.compile(r"bytes=(\d*)-(\d*)", re.ASCII)


@dataclass(frozen=True)
class Heard:
    """What a page said: `text` is what went wrong, empty when the map is drawn. `turn` is the
    state of the profile it is about, when the page knew it."""

    turn: int | None
    text: str = ""


def _heard(body: bytes) -> Heard | None:
    try:
        said = json.loads(body)
        kind, turn = said["kind"], said.get("turn")
        text = str(said["text"])[:_MAX_TEXT] if kind == "problem" else ""
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    if kind not in ("problem", "ready") or (kind == "problem" and not text):
        return None
    return Heard(turn if type(turn) is int else None, text)


class PreviewServer(ThreadingHTTPServer):
    """Runs in its own threads from `open` to `close`. `hear` is called from one of them."""

    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False  # on Windows, another program could take the port over

    def __init__(self, site: Site, hear: Callable[[Heard], None]) -> None:
        super().__init__((_HOST, 0), _Handler)
        self.site = site
        self.hear = hear
        self.key = secrets.token_urlsafe(18)

    def server_bind(self) -> None:
        """Without the name lookup of the parent class, which can take seconds on Windows."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = _HOST, self.server_address[1]

    @property
    def origin(self) -> str:
        return f"http://{_HOST}:{self.server_port}"

    @property
    def address(self) -> str:
        """The page to open."""
        return f"{self.origin}/{self.key}/"

    def open(self) -> None:
        Thread(target=self.serve_forever, name="geoleaf-preview", daemon=True).start()

    def close(self) -> None:
        self.shutdown()
        self.server_close()

    def handle_error(self, *_: Any) -> None:
        """A browser that goes away in the middle of a file is no event."""


class _Handler(BaseHTTPRequestHandler):
    server: PreviewServer
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "GeoLeafStudio", ""
    timeout = _PATIENCE

    def log_message(self, *_: Any) -> None:
        """Nothing is written anywhere: addresses hold the key."""

    def _path(self) -> str | None:
        """The path under the key; `None` when the request is not for this preview."""
        if self.headers.get("Host") != f"{_HOST}:{self.server.server_port}":
            return None
        first, _, rest = urlsplit(self.path).path.removeprefix("/").partition("/")
        if not secrets.compare_digest(first.encode(), self.server.key.encode()):
            return None
        return unquote(rest)

    def do_GET(self) -> None:
        path = self._path()
        found = None if path is None else self.server.site.find(path)
        if found is None:
            self._answer(HTTPStatus.NOT_FOUND)
            return
        content, kind = found
        if isinstance(content, bytes):
            self._answer(HTTPStatus.OK, kind, len(content))
            if self.command != "HEAD":
                self.wfile.write(content)
            return
        self._send_file(content, kind)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        said = self.headers.get("Content-Length", "")
        length = int(said) if said.isascii() and said.isdigit() else _MAX_REPORT + 1
        ours = self.headers.get("Origin") == self.server.origin
        if self._path() != "report" or not ours or length > _MAX_REPORT:
            self.close_connection = True  # the body is left unread
            self._answer(HTTPStatus.FORBIDDEN)
            return
        heard = _heard(self.rfile.read(length))
        if heard is not None:
            self.server.hear(heard)
        self._answer(HTTPStatus.NO_CONTENT if heard else HTTPStatus.BAD_REQUEST)

    def _send_file(self, file: Path, kind: str) -> None:
        try:
            source = file.open("rb")
        except OSError:
            self._answer(HTTPStatus.NOT_FOUND)
            return
        with source:
            size = file.stat().st_size
            part = self._part(size)
            if part is None:
                self._answer(HTTPStatus.OK, kind, size, {"Accept-Ranges": "bytes"})
                if self.command != "HEAD":
                    shutil.copyfileobj(source, self.wfile)
                return
            start, end = part
            if start >= end:
                about = {"Content-Range": f"bytes */{size}"}
                self._answer(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, more=about)
                return
            about = {"Content-Range": f"bytes {start}-{end - 1}/{size}", "Accept-Ranges": "bytes"}
            self._answer(HTTPStatus.PARTIAL_CONTENT, kind, end - start, about)
            if self.command != "HEAD":
                source.seek(start)
                self.wfile.write(source.read(end - start))

    def _part(self, size: int) -> tuple[int, int] | None:
        """The bytes asked for, `None` for the whole file. FlatGeobuf is read in pieces."""
        asked = _RANGE.fullmatch(self.headers.get("Range", ""))
        if asked is None or not any(asked.groups()):
            return None
        first, last = asked.groups()
        if not first:
            return max(size - int(last), 0), size
        return int(first), min(int(last) + 1, size) if last else size

    def _answer(
        self,
        status: HTTPStatus,
        kind: str = "text/plain",
        length: int = 0,
        more: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        if status != HTTPStatus.NO_CONTENT:
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(length))
        for name, value in {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Cross-Origin-Resource-Policy": "same-origin",
            **(more or {}),
        }.items():
            self.send_header(name, value)
        self.end_headers()
