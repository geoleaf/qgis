# SPDX-License-Identifier: GPL-2.0-or-later
"""The preview: the bytes of an export, on this computer only, that follow the window."""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import tarfile
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from qgis.core import QgsApplication, QgsProject, QgsSingleSymbolRenderer
from qgis.PyQt.QtWidgets import QToolButton

from geoleaf_studio.output.engine import CORE, Engine, EngineAlteredError, Package
from geoleaf_studio.profile.paths import PROFILE_FILE
from geoleaf_studio.reader.net import DownloadError, download
from geoleaf_studio.reader.task import ExportTask
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.preview import Preview
from tests_qgis.support import cities, disc, export, wait

DATA = "layers/villes_a_voir/data/villes_a_voir.geojson"


def _packed() -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        entry = tarfile.TarInfo("package/dist/geoleaf.esm.js")
        entry.size = 4
        tar.addfile(entry, io.BytesIO(b"core"))
    return out.getvalue()


def _package(data: bytes) -> Package:
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    return Package(CORE, "9.9.9", len(data), digest)


@contextmanager
def _window(folder: Path) -> Iterator[tuple[StudioDock, Any, list[str]]]:
    """A window on a small layer, with a small engine; the pages it opens are listed."""
    project, data, opened = QgsProject(), _packed(), []
    layer = cities(project)
    dock = StudioDock(project)
    dock.preview.engine = Engine(folder / "engine", [_package(data)])
    dock.preview.fetch = lambda _package, _go_on: data
    dock.preview.browse = opened.append
    dock.agrees = lambda _question: True
    dock.studio.tick([layer.id()], True)
    try:
        yield dock, layer, opened
    finally:
        dock.release()
        dock.deleteLater()
        project.clear()


def _get(address: str, path: str = "", said: dict[str, Any] | None = None) -> tuple[int, bytes]:
    host, _, key = address.removeprefix("http://").partition("/")
    connection = http.client.HTTPConnection(host, timeout=10)
    headers = {"Origin": f"http://{host}"}
    connection.request("POST" if said else "GET", f"/{key}{path}", json.dumps(said), headers)
    answer = connection.getresponse()
    out = answer.status, answer.read()
    connection.close()
    return out


def _turn(dock: StudioDock) -> int:
    server = dock.preview._server
    return server.site.shown.turn if server and server.site.shown else 0


def test_the_preview_shows_what_an_export_writes_byte_for_byte() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, _layer, opened):
        dock.findChild(QToolButton, "PreviewButton").click()
        wait(lambda: bool(opened))
        out = Path(folder) / "export"
        out.mkdir()
        result, error = export(dock.studio, out)
        assert error is None, error
        name = result.profile.id
        files = [p for p in result.path.rglob("*") if p.is_file()]
        assert len(files) > 5
        for file in files:
            path = f"profiles/{name}/{file.relative_to(result.path).as_posix()}"
            assert _get(opened[0], path) == (200, file.read_bytes()), path
        assert _get(opened[0], "dist/geoleaf.esm.js") == (200, b"core")


def test_the_preview_follows_the_window_and_spares_the_data() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, layer, opened):
        # Classes would be worked out again each time: they follow the style.
        layer.setRenderer(QgsSingleSymbolRenderer(disc("200,0,0,255")))
        dock.show_preview()
        wait(lambda: bool(opened))
        shown = dock.preview._server.site.shown
        first = (shown.folder / DATA).stat().st_ino
        dock.studio.set_label("Autre nom")
        wait(lambda: _turn(dock) == 2)
        now = dock.preview._server.site.shown
        assert json.loads((now.folder / PROFILE_FILE).read_text("utf-8"))["label"] == "Autre nom"
        assert (now.folder / DATA).stat().st_ino == first, "the data was written again"
        assert not shown.folder.exists() and len(opened) == 1
        dock.show_preview()
        wait(lambda: len(opened) == 2)
        assert (dock.preview._server.site.shown.folder / DATA).stat().st_ino != first


def test_the_data_follows_the_attributes_and_the_classes() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, layer, opened):
        dock.show_preview()
        wait(lambda: bool(opened))
        link = dock.studio.linked(layer.id())[1]
        dock.studio.relink(layer.id(), link.__class__(**{**vars(link), "fields": ("rang",)}))
        wait(lambda: _turn(dock) == 2)
        data = json.loads((dock.preview._server.site.shown.folder / DATA).read_text("utf-8"))
        assert "note" not in data["features"][0]["properties"]


def test_what_the_page_says_comes_back_to_the_window() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, _layer, opened):
        dock.show_preview()
        wait(lambda: bool(opened))
        assert _get(opened[0], "report", {"kind": "ready", "turn": 1})[0] == 204
        wait(lambda: dock.preview.state == Preview.DRAWN)
        _get(opened[0], "report", {"kind": "problem", "text": "ancien", "turn": 0})
        _get(opened[0], "report", {"kind": "problem", "text": "<b>tuile</b>", "turn": 1})
        wait(lambda: bool(dock.preview.problems))
        assert dock.preview.problems == ["<b>tuile</b>"]
        assert "• <b>tuile</b>" in dock.preview_note.text()


def test_a_refused_profile_leaves_the_last_map_and_says_why() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, layer, opened):
        dock.show_preview()
        wait(lambda: bool(opened))
        dock.studio.tick([layer.id()], False)
        wait(lambda: bool(dock.notice.text()))
        assert _turn(dock) == 1 and _get(opened[0])[0] == 200
        dock.studio.undo()
        wait(lambda: _turn(dock) > 1)


def test_closing_leaves_nothing() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, _layer, opened):
        dock.show_preview()
        wait(lambda: bool(opened))
        home = Path(dock.preview._home.name)
        assert home.is_dir()
        dock.findChild(QToolButton, "ClosePreview").click()
        assert not home.exists() and dock.preview_note.text() == ""
        try:
            _get(opened[0])
        except OSError:
            pass
        else:
            raise AssertionError("the server still answers")
        dock.studio.set_label("Encore")
        assert not dock.preview._lull.isActive()


def test_the_engine_is_asked_for_once_and_never_taken_altered() -> None:
    with tempfile.TemporaryDirectory() as folder, _window(Path(folder)) as (dock, _layer, opened):
        asked: list[str] = []
        dock.agrees = lambda question: bool(asked.append(question))
        dock.show_preview()
        assert "9.9.9" in asked[0] and dock.preview.state == Preview.CLOSED
        dock.agrees = lambda question: not asked.append(question)
        good, dock.preview.fetch = dock.preview.fetch, lambda *_: b"autre"
        refusals: list[Exception] = []
        dock.preview.refused.connect(refusals.append)
        dock.show_preview()
        wait(lambda: bool(refusals))
        assert isinstance(refusals[0], EngineAlteredError) and CORE in dock.notice.text()
        assert not opened and not dock.preview.engine.is_ready()
        dock.preview.fetch = good
        dock.show_preview()
        wait(lambda: len(opened) == 1)
        dock.show_preview()
        wait(lambda: len(opened) == 2)
        assert len(asked) == 3


def _in_background(work: Callable[[], Any]) -> tuple[Any, Any]:
    out: list[Any] = []
    task = ExportTask("essai", lambda _report: work(), lambda *found: out.extend(found))
    QgsApplication.taskManager().addTask(task)
    wait(lambda: bool(out))
    return out[0], out[1]


def test_a_download_goes_through_qgis_and_stops_when_told() -> None:
    body = b"x" * 300_000

    class Files(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200 if self.path == "/bon" else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
    Thread(target=server.serve_forever, daemon=True).start()
    root = f"http://127.0.0.1:{server.server_port}"
    try:
        whole = _in_background(lambda: download(f"{root}/bon", len(body), lambda _done: True))
        assert whole == (body, None)
        heavy = _in_background(lambda: download(f"{root}/bon", 1000, lambda _done: True))
        assert heavy == (b"", None)
        stopped = _in_background(lambda: download(f"{root}/bon", len(body), lambda _done: False))
        assert stopped == (b"", None)
        _none, error = _in_background(lambda: download(f"{root}/non", 10**6, lambda _done: True))
        assert isinstance(error, DownloadError)
    finally:
        server.shutdown()
        server.server_close()
