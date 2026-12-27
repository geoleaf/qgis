# SPDX-License-Identifier: GPL-2.0-or-later
"""The preview: the profile as an export would write it, in the browser, by the real GeoLeaf.

It is written in a temporary folder by the very code of the export, and follows what changes in the
window. What the page finds wrong comes back here. Nothing of it lasts longer than QGIS.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QObject, QTimer, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices

from ..output.engine import (
    Engine,
    EngineAlteredError,
    EngineWriteError,
    Package,
)
from ..output.engine_lock import ABSENT, PACKAGES
from ..output.preview_server import Heard, PreviewServer
from ..output.preview_site import Shown, Site
from ..profile.icons import sprite_of
from ..profile.readme import plugins_of
from ..profile.spec import LayerLink
from ..reader.data import CancelledError, DataJob
from ..reader.layers import LayerMissingError, data_file
from ..reader.net import DownloadError, download
from ..reader.task import Destination, Exported, ExportTask, Kept, Work, export
from .readme_words import ReadmeText
from .studio import NothingTickedError, Studio, settings_folder

_PREFIX = "geoleaf-preview-"
_STALE = 7 * 86400
_LULL = 700
"""Milliseconds without a gesture before the preview is written again."""
Signature = tuple[str, LayerLink, str]


def fetch(package: Package, go_on: Callable[[int], bool]) -> bytes:
    """Downloads a package through the network settings of QGIS."""
    data = download(package.address, package.size, go_on)
    if not data:
        raise CancelledError
    return data


def _sweep() -> None:
    """Removes the folders that a QGIS that crashed left behind, a week later."""
    for folder in Path(tempfile.gettempdir()).glob(f"{_PREFIX}*"):
        try:
            if folder.is_dir() and time() - folder.stat().st_mtime > _STALE:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue


@dataclass(frozen=True)
class _Going:
    """A writing under way: its work, and what the data of each layer was asked with."""

    work: Work
    turn: int
    asked: dict[str, Signature]


class Preview(QObject):  # type: ignore[misc]
    """The preview of the draft. `state` says how far it is; `problems` is what the page said."""

    changed = pyqtSignal()
    refused = pyqtSignal(object)
    """What kept the profile from being written: an exception."""
    _heard = pyqtSignal(object)

    CLOSED, LOADING, WRITING, OPEN, DRAWN = range(5)

    def __init__(self, studio: Studio, engine: Engine | None = None) -> None:
        super().__init__()
        home = settings_folder() / "engine"
        self.engine = engine or Engine(home, PACKAGES)
        self.fetch = fetch
        self.browse: Callable[[str], Any] = lambda url: QDesktopServices.openUrl(QUrl(url))
        self.state, self.share = self.CLOSED, 0
        self.problems: list[str] = []
        self.lacks: list[str] = []
        self._studio = studio
        self._task: ExportTask | None = None
        self._server: PreviewServer | None = None
        self._home: tempfile.TemporaryDirectory[str] | None = None
        self._turn, self._to_open = 0, False
        self._data: dict[str, tuple[Signature, Kept]] = {}
        self._lull = QTimer(self)
        self._lull.setSingleShot(True)
        self._lull.setInterval(_LULL)
        self._lull.timeout.connect(lambda: self._write(self._data))
        self._heard.connect(self._hear)
        studio.changed.connect(self._follow)
        studio.reset.connect(self.close)

    @property
    def address(self) -> str:
        return self._server.address if self._server else ""

    def show(self) -> None:
        """Writes everything again, data included, and opens the browser."""
        self._to_open = True
        if self.engine.is_ready():
            self._write({})
            return
        self._tell(self.LOADING)

        def work(report: Callable[[float], bool]) -> None:
            self.engine.install(self.fetch, report)

        def done(_result: None, error: Exception | None) -> None:
            self._task = None
            if error is not None:
                self._fail(error)
            elif self.engine.is_ready():  # else cancelled before it began
                self._write({})
            else:
                self._fail(CancelledError())

        self._run(ExportTask(self.tr("Engine of the GeoLeaf preview"), work, done))

    def _run(self, task: ExportTask) -> None:
        self._stop()
        self._task = task
        task.progressChanged.connect(self._advance)
        QgsApplication.taskManager().addTask(task)

    def _stop(self) -> None:
        """Forgets the work under way: another takes its place."""
        if self._task is not None:
            self._task.forget()
            self._task = None

    def _advance(self, share: float) -> None:
        self.share = round(share)
        self.changed.emit()

    def _tell(self, state: int) -> None:
        self.state, self.share = state, 0
        self.changed.emit()

    def _follow(self) -> None:
        if self._server is not None:
            self._lull.start()

    def _write(self, data: dict[str, tuple[Signature, Kept]]) -> None:
        """Writes the profile beside the one on show; the data given is not written again when
        nothing asks for it."""
        self._lull.stop()
        try:
            going = self._going(data)
        except (NothingTickedError, LayerMissingError) as error:
            self._fail(error)
            return
        if self._home is None:
            _sweep()
            self._home = tempfile.TemporaryDirectory(prefix=_PREFIX, ignore_cleanup_errors=True)
        folder = Path(self._home.name) / str(going.turn)
        folder.mkdir()
        to = Destination(folder / going.work.draft.id)
        self._tell(self.WRITING)

        def work(report: Callable[[float], bool]) -> Exported:
            return export(going.work, to, report)

        def done(result: Exported | None, error: Exception | None) -> None:
            self._task = None
            if result is None:
                self._fail(error or CancelledError())
            else:
                self._show(result, going)

        self._run(ExportTask(self.tr("GeoLeaf preview"), work, done))

    def _going(self, data: dict[str, tuple[Signature, Kept]]) -> _Going:
        read = self._studio.again()
        asked = {job.layer_id: self._signature(job) for job in read.jobs if not job.computed}
        kept = {
            i: data[i][1] for i, signature in asked.items() if i in data and data[i][0] == signature
        }
        words, sprite = ReadmeText().words(), sprite_of(read.specs)
        work = Work(read.draft, read.jobs, words, sprite, tuple(read.noticed), kept)
        self._turn += 1
        return _Going(work, self._turn, asked)

    def _signature(self, job: DataJob) -> Signature:
        """What makes the data of a layer: attributes worked out aside, which follow its style."""
        layer = self._studio.project.mapLayer(job.link.source)
        return job.layer_id, job.link, layer.subsetString() if layer else ""

    def _show(self, result: Exported, going: _Going) -> None:
        """Puts the profile just written in place of the one on show."""
        profile, before = result.profile, None
        links = {job.layer_id: job.link for job in going.work.jobs}
        self._data = {}
        for layer_id, signature in going.asked.items():
            path = data_file(layer_id, links[layer_id])
            self._data[layer_id] = signature, Kept(profile.assets[path], result.path / path)
        if self._server is None:
            self._server = PreviewServer(Site(self.engine.folder), self._heard.emit)
            self._server.open()
        site = self._server.site
        if site.shown is not None:
            before = site.shown.folder.parent
        site.shown = Shown(result.path, profile.id, self._studio.label(), going.turn)
        self.problems = []
        self.lacks = [name for name in plugins_of(profile) if name in ABSENT]
        self._tell(self.OPEN)
        if before is not None:
            shutil.rmtree(before, ignore_errors=True)
        if self._to_open:
            self._to_open = False
            self.browse(self.address)

    def _hear(self, heard: Heard) -> None:
        """Takes what the page says, unless it is about a former state of the profile."""
        shown = self._server.site.shown if self._server else None
        if shown is None or heard.turn not in (None, shown.turn):
            return
        if heard.text:
            self.problems.append(heard.text)
        elif self.state == self.OPEN:
            self.state = self.DRAWN
        self.changed.emit()

    def _fail(self, error: Exception) -> None:
        """The profile on show, if there is one, stays."""
        self._to_open = False
        self._tell(self.OPEN if self._server else self.CLOSED)
        self.refused.emit(error)

    def close(self) -> None:
        """Stops the server and removes what was written."""
        self._lull.stop()
        self._stop()
        self._to_open, self._data, self.problems = False, {}, []
        if self._server is not None:
            self._server.close()
            self._server = None
        if self._home is not None:
            self._home.cleanup()
            self._home = None
        self._tell(self.CLOSED)

    def release(self) -> None:
        """Closes for good: the plugin is going away."""
        self._studio.changed.disconnect(self._follow)
        self._studio.reset.disconnect(self.close)
        if self._task is not None:
            self._task.abandon()
        self.close()


class PreviewText(QObject):  # type: ignore[misc]
    """What the window says of the preview."""

    _SHOWN = 5

    def question(self, engine: Engine) -> str:
        text = self.tr(
            "The preview needs GeoLeaf {version}. Download it from registry.npmjs.org ({size} MB)?"
            " It is asked once and kept on this computer."
        )
        return str(text).format(version=engine.version, size=round(engine.size / 1e6))

    def state(self, preview: Preview) -> str:
        """How far the preview is, and what the page found wrong."""
        texts = {
            Preview.CLOSED: "",
            Preview.LOADING: self.tr("Preview: downloading GeoLeaf, {share} %"),
            Preview.WRITING: self.tr("Preview: writing the profile, {share} %"),
            Preview.OPEN: self.tr("Preview open in your browser; it follows your changes."),
            Preview.DRAWN: self.tr("Preview: the map is drawn; it follows your changes."),
        }
        lines = [str(texts[preview.state]).format(share=preview.share)]
        if preview.state in (Preview.OPEN, Preview.DRAWN) and preview.lacks:
            text = self.tr("Not in the preview, as it is not published yet: {names}")
            lines.append(str(text).format(names=", ".join(preview.lacks)))
        if preview.problems:
            text = self.tr("The page reports {count} problem(s):")
            lines.append(str(text).format(count=len(preview.problems)))
            lines += [f"• {problem}" for problem in preview.problems[: self._SHOWN]]
            if len(preview.problems) > self._SHOWN:
                lines.append("…")
        return "\n".join(lines)

    def refusal(self, error: Exception) -> str | None:
        """Why the engine is not there; `None` when the profile is what went wrong."""
        if isinstance(error, DownloadError):
            text = str(self.tr("GeoLeaf could not be downloaded: {reason}"))
            return text.format(reason=error)
        if isinstance(error, EngineAlteredError):
            text = str(self.tr("What was received for {name} is not what was expected: refused."))
            return text.format(name=error.package)
        if isinstance(error, EngineWriteError):
            return str(self.tr("GeoLeaf could not be written on this computer."))
        if isinstance(error, CancelledError):
            return str(self.tr("Preview cancelled."))
        return None
