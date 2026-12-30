# SPDX-License-Identifier: GPL-2.0-or-later
"""The Export tab: where the profile goes, how far it is, what was not carried over."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..output.folder import (
    FolderMissingError,
    Held,
    TargetAsideError,
    TargetBusyError,
    TargetError,
    TargetExistsError,
    TargetForeignError,
    TargetSourceError,
    left_in,
    look_at,
    look_at_file,
    target_in,
)
from ..output.publish import LateError, Terms, There, look
from ..output.servers import Servers
from ..output.sftp import ServerError
from ..output.source import OpenRefusedError, OriginChangedError
from ..profile.compile import ProfileInvalidError
from ..profile.readme import plugins_of
from ..profile.spec import LayerSpec
from ..reader.data import CancelledError, DataWriteError
from ..reader.layers import LayerMissingError
from ..reader.task import WRITTEN, Destination, Exported, Shipping
from .change_words import ChangeText
from .issues import IssueText
from .losses import LossText
from .server_words import ServerText
from .servers import Calls, ServerPicker, ask
from .studio import NothingTickedError, Studio, settings_folder

_NAMED = 5
FOLDER, ZIP, SERVER = "folder", "zip", "server"
FGB_CEILING = 50 * 1024 * 1024
"""What the plugin of GeoLeaf reads at most of a FlatGeobuf file."""


class Report(QPlainTextEdit):  # type: ignore[misc]
    """What an export says: it scrolls, and a long path is cut into lines, so that it never sets
    the size of the window."""

    def __init__(self) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setTabChangesFocus(True)

    def setText(self, text: str) -> None:  # noqa: N802
        self.setPlainText(text)

    def text(self) -> str:
        return str(self.toPlainText())


class ExportTab(QWidget):  # type: ignore[misc]
    """Exports in the background: QGIS stays usable, and the export can be cancelled. `checked`
    carries what validation found, and whether it blocked the export."""

    checked = pyqtSignal(object, bool)

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.agrees = self._ask
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.form = QComboBox()
        self.form.setObjectName("OutputForm")
        self.form.addItem(self.tr("Folder"), FOLDER)
        self.form.addItem(self.tr("Zip archive"), ZIP)
        self.form.addItem(self.tr("Server (SFTP)"), SERVER)
        self.servers = ServerPicker(Servers(settings_folder() / "servers"))
        self.calls = Calls(lambda question: ask(self, self.tr("Key of the server"), question))
        self.button = QPushButton(self.tr("Export the profile"))
        self.button.setObjectName("ExportButton")
        self.stop = QPushButton(self.tr("Cancel"))
        self.stop.setObjectName("CancelButton")
        self.progress = QProgressBar()
        self.report = Report()
        self.report.setAccessibleName(self.tr("Report of the export"))
        form, line, column = QFormLayout(), QHBoxLayout(), QVBoxLayout(self)
        form.addRow(self.tr("As"), self.form)
        form.addRow(self.tr("Write in"), self.folder)
        form.addRow(self.tr("Send to"), self.servers)
        self._rows = form
        line.addWidget(self.button)
        line.addWidget(self.stop)
        column.addLayout(form)
        column.addLayout(line)
        column.addWidget(self.progress)
        column.addWidget(self.report, 1)
        self.button.clicked.connect(self.export)
        self.stop.clicked.connect(studio.cancel)
        self.form.currentIndexChanged.connect(self._chosen)
        self._chosen()
        self._running(False)

    def release(self) -> None:
        """Stops asking a server: the plugin is going away."""
        self.calls.release()

    def _chosen(self, *_: Any) -> None:
        remote = self.form.currentData() == SERVER
        self._rows.setRowVisible(self.folder, not remote)
        self._rows.setRowVisible(self.servers, remote)

    def _running(self, on: bool) -> None:
        self.button.setEnabled(not on)
        self.stop.setEnabled(on)
        self.progress.setVisible(on)
        self.progress.setValue(0)

    def export(self, *_: Any) -> None:
        """Starts the export, or says why it cannot start."""
        if self._studio.is_busy() or self.calls.is_busy():
            self.report.setText(self.tr("An export or an opening is under way."))
            return
        if self.form.currentData() == SERVER:
            self._ask_server()
            return
        if not self.folder.filePath():
            self.report.setText(self.tr("Choose a destination folder."))
            return
        try:
            to = self._destination(Path(self.folder.filePath()))
        except (TargetError, OpenRefusedError, NothingTickedError, LayerMissingError) as error:
            self.report.setText(self.explain(error))
            return
        except OSError:
            self.report.setText(self.explain(TargetBusyError(self.folder.filePath())))
            return
        self._start(to)

    def _ask_server(self) -> None:
        """Looks at what the server holds, before anything is written."""
        server, profile = self.servers.current(), self._studio.draft.id
        if server is None:
            self.report.setText(self.tr("Add a server first."))
            return
        try:
            client = self.servers.servers.client(server)
        except ServerError as error:
            self.report.setText(ServerText().refused(error))
            return
        address = server.address(profile)

        def looked(there: There | None, error: Exception | None) -> None:
            self.button.setEnabled(True)
            if there is None:
                self.report.setText(self.explain(error or CancelledError()))
                return
            last = self.servers.servers.last(address)
            asked = ServerText().question(there, address, last) if there.digest else ""
            if asked and not self.agrees(asked):
                self._start(None)
                return
            known = self.servers.servers.known(address) if last == there.digest else {}
            terms = Terms(there, self.servers.servers.begin(address), known)
            self._start(Shipping(client, terms))

        self.report.setText(self.tr("Asking the server…"))
        self.button.setEnabled(False)
        self.calls.call(client, lambda go_on: look(client, profile, go_on), looked)

    def _start(self, to: Destination | Shipping | None) -> None:
        """Writes the profile there; `None` when the user keeps what is there."""
        if to is None:
            self.report.setText(self.explain(CancelledError()))
            return
        title = self.tr("GeoLeaf profile “{name}”").format(name=self._studio.label())
        try:
            task = self._studio.export(to, title, self._done)
        except (NothingTickedError, LayerMissingError) as error:
            self.report.setText(self.explain(error))
            return
        self.report.setText(self.tr("Export under way…"))
        self._running(True)
        task.progressChanged.connect(self._advance)

    def _destination(self, chosen: Path) -> Destination | None:
        """Where the profile goes; `None` when the user keeps what is there."""
        if not chosen.is_dir():
            raise FolderMissingError(chosen)
        name, zipped = self._studio.draft.id, self.form.currentData() == ZIP
        path = chosen / f"{name}.zip" if zipped else target_in(chosen, name)
        held = look_at_file(path) if zipped else look_at(path)
        if held is not None and self._studio.sources_in(path):
            raise TargetSourceError(path)
        if held is not None and not self.agrees(self._question(held, zipped)):
            return None
        return Destination(path, zipped, held)

    def _question(self, held: Held, zipped: bool) -> str:
        changes = ChangeText(self).lines(self._studio.foresee(held.path))
        if zipped:
            text = str(self.tr("Replace the archive {path}?")).format(path=held.path)
            return "\n\n".join([text, *changes])
        text = self.tr("Replace the profile “{name}” in {path}? Its {count} file(s) go.")
        lines = [str(text).format(name=held.label, path=held.path, count=held.files)]
        if held.foreign:
            kept = str(self.tr("Kept, as they are not of a profile: {files}"))
            shown = ", ".join(held.foreign[:_NAMED]) + (" …" if len(held.foreign) > _NAMED else "")
            lines.append(kept.format(files=shown))
        lines += changes
        return "\n\n".join(lines)

    def _ask(self, question: str) -> bool:
        return ask(self, self.tr("Replace"), question)

    def _advance(self, share: float) -> None:
        self.progress.setValue(round(share))
        if self.form.currentData() == SERVER and share >= WRITTEN:
            # The bar waits for the end of each file: a heavy one holds it.
            self.report.setText(self.tr("Sending to the server… A heavy file takes a while."))

    def _done(self, result: Exported | None, error: Exception | None) -> None:
        self._running(False)
        if result is None:
            self._failed(error or CancelledError())
            return
        found = result.profile.validation
        self.checked.emit(found, False)
        if result.sent is not None:
            sent = result.sent
            self.servers.servers.note(sent.address, sent.digest, sent.documents)
            lines = ServerText().sent(sent)
        else:
            lines = [self.tr("Profile written: {folder}").format(folder=result.path)]
        if found.warnings:
            text = self.tr("{count} warning(s), listed in the Validation tab")
            lines.append(text.format(count=len(found.warnings)))
        for folder in left_in(result.path.parent) if result.sent is None else ():
            text = self.tr("Left by an export, to look at then delete: {folder}")
            lines.append(text.format(folder=folder))
        plugins = plugins_of(result.profile)
        if plugins:
            text = self.tr("GeoLeaf plugins the site needs: {names}")
            lines.append(text.format(names=", ".join(plugins)))
        for asset in result.profile.assets.values():
            dropped = (asset.summary or {}).get("dropped")
            if dropped:
                text = self.tr("{file}: {count} feature(s) left out, not placeable in degrees")
                lines.append(text.format(file=asset.path, count=dropped))
            if asset.path.endswith(".fgb") and asset.size > FGB_CEILING:
                text = self.tr(
                    "{file}: over 50 MB, GeoLeaf will not load it; keep fewer attributes"
                )
                lines.append(text.format(file=asset.path))
        self.report.setText("\n".join([*lines, *self._losses(self._studio.specs, result)]))

    def _failed(self, error: Exception) -> None:
        if isinstance(error, ProfileInvalidError):
            self.checked.emit(error.validation, True)
        if isinstance(error, LateError):
            self.servers.servers.note(error.address, error.digest)
        self.report.setText(self.explain(error))

    def explain(self, error: Exception) -> str:
        """Why nothing was written, in words."""
        if isinstance(error, ProfileInvalidError):
            text = self.tr("Nothing was written: {count} error(s), listed in the Validation tab.")
            return str(text).format(count=len(error.validation.errors))
        if isinstance(error, DataWriteError):
            return str(self.tr("The data of “{layer}” could not be written: {reason}")).format(
                layer=error.layer, reason=error.reason
            )
        if isinstance(error, ServerError):
            return ServerText().refused(error)
        if isinstance(error, OpenRefusedError):
            error = OriginChangedError(self._studio.draft.origin)
        known = {
            OriginChangedError: self.tr(
                "The opened profile has changed or is no longer there ({0}): open it again."
            ),
            NothingTickedError: self.tr("No layer is ticked."),
            CancelledError: self.tr("Export cancelled: nothing was written."),
            LayerMissingError: self.tr("The layer “{0}” is no longer readable in the project."),
            FolderMissingError: self.tr("Folder not found: {0}"),
            TargetForeignError: self.tr("{0} is not a GeoLeaf profile: it was left alone."),
            TargetExistsError: self.tr("{0} has changed in the meantime: it was left alone."),
            TargetSourceError: self.tr(
                "A layer of the project reads its data in {0}: export elsewhere."
            ),
            TargetAsideError: self.tr(
                "The former profile could not be put back: it is whole in {0}."
            ),
            TargetBusyError: self.tr("{0} is in use or cannot be written: it was left alone."),
        }
        text = known.get(type(error), self.tr("The export failed: {0}"))
        return str(text).format(error)

    def _losses(self, layers: list[LayerSpec], result: Exported) -> list[str]:
        """What was left behind, by layer and by style."""
        lines, texts = [], LossText(self)
        lines += [f"• {text}" for text in texts.of(self._studio.lost)]
        left = [i for i in result.profile.validation.warnings if i.key == "retired"]
        lines += [f"• {IssueText(self).of(issue)}" for issue in left]
        for layer in layers:
            own = texts.of(layer.lost)
            lines += [f"{layer.label}:", *(f"  • {text}" for text in own)] if own else []
            for style in layer.styles:
                found = texts.of([*style.lost, *result.lost.get((layer.id, style.id), ())])
                if found:
                    title = self.tr("{layer}, style {style}:")
                    lines.append(title.format(layer=layer.label, style=style.label))
                    lines += [f"  • {text}" for text in found]
        if not lines:
            return [str(self.tr("Everything was carried over."))]
        return [str(self.tr("Not carried over:")), *lines]
