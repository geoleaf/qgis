# SPDX-License-Identifier: GPL-2.0-or-later
"""The saved servers: their form, their test, and the key of one never seen."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qgis.core import QgsApplication
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import QObject, Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..output.publish import test
from ..output.servers import Servers
from ..output.sftp import AddressError, Client, KeyUnknownError, Server, ServerError
from ..reader.task import ExportTask
from .server_words import ServerText

_MAX_PORT = 65535
_WAYS = 3
Work = Callable[[Callable[[], bool]], Any]
"""Asks a server; what it is given says whether to go on."""


class Calls(QObject):  # type: ignore[misc]
    """Runs a question to a server in the background. A server never seen is put to the user, then
    asked again."""

    def __init__(self, asks: Callable[[str], bool]) -> None:
        super().__init__()
        self.asks = asks
        self._task: ExportTask | None = None

    def is_busy(self) -> bool:
        return self._task is not None

    def call(
        self,
        client: Client,
        work: Work,
        done: Callable[[Any, Exception | None], None],
        left: int = _WAYS,
    ) -> None:
        """Calls `done` on the main thread, with the answer or what went wrong."""

        def finished(result: Any, error: Exception | None) -> None:
            self._task = None
            if isinstance(error, KeyUnknownError) and left:
                self._meet(client, work, done, left)
            else:
                done(result, error)

        self._run(work, finished)

    def _meet(self, client: Client, work: Work, done: Any, left: int) -> None:
        def finished(key: Any, error: Exception | None) -> None:
            self._task = None
            if error is not None or key is None:
                done(None, error or KeyUnknownError())
                return
            if not self.asks(ServerText().key(key)):
                done(None, KeyUnknownError())
                return
            try:
                client.trust(key)
            except OSError as refused:
                done(None, refused)
                return
            self.call(client, work, done, left - 1)

        self._run(client.unknown, finished)

    def _run(self, work: Work, done: Any) -> None:
        title = self.tr("GeoLeaf server")
        self._task = ExportTask(title, lambda report: work(lambda: report(0)), done)
        QgsApplication.taskManager().addTask(self._task)

    def release(self) -> None:
        if self._task is not None:
            self._task.abandon()
            self._task = None


def ask(parent: QWidget, title: str, question: str) -> bool:
    """A question whose careful answer is the default."""
    buttons = QMessageBox.StandardButton
    box = QMessageBox(QMessageBox.Icon.Question, title, question, parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setStandardButtons(buttons.Yes | buttons.No)
    box.setDefaultButton(buttons.No)
    return bool(box.exec() == buttons.Yes)


class ServerPicker(QWidget):  # type: ignore[misc]
    """Picks one of the saved servers, or opens their form."""

    def __init__(self, servers: Servers) -> None:
        super().__init__()
        self.servers = servers
        self.names = QComboBox()
        self.names.setObjectName("ServerName")
        self.names.setAccessibleName(self.tr("Server"))
        self.manage = QPushButton(self.tr("Servers…"))
        self.manage.clicked.connect(self._manage)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.names, 1)
        row.addWidget(self.manage)
        self.fill()

    def fill(self) -> None:
        """Lists the servers again; the one chosen stays, by its name."""
        chosen = self.names.currentText()
        self.names.clear()
        for server in self.servers.all():
            self.names.addItem(server.name or server.host, server)
        self.names.setCurrentIndex(
            max(self.names.findText(chosen), 0) if self.names.count() else -1
        )

    def current(self) -> Server | None:
        found: Server | None = self.names.currentData()
        return found

    def _manage(self, *_: Any) -> None:
        if ServersDialog(self.servers, self).exec():
            self.fill()


class ServersDialog(QDialog):  # type: ignore[misc]
    """Adds, changes, tests and removes servers. Nothing is kept before OK."""

    def __init__(self, servers: Servers, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Servers"))
        self._servers, self._held = servers, servers.all()
        self._filling = False
        self.calls = Calls(lambda question: ask(self, self.tr("Key of the server"), question))
        self.names = QListWidget()
        self.names.setAccessibleName(self.tr("Servers"))
        self.name, self.host, self.user = QLineEdit(), QLineEdit(), QLineEdit()
        self.folder, self.jump, self.port = QLineEdit(), QLineEdit(), QSpinBox()
        self.key = QgsFileWidget()
        self.port.setRange(0, _MAX_PORT)
        self.port.setSpecialValueText(self.tr("as in the SSH settings"))
        self.host.setPlaceholderText(self.tr("name, address, or alias of the SSH settings"))
        self.folder.setPlaceholderText("/var/www/carte/profiles")
        self.jump.setPlaceholderText(self.tr("user@host:port"))
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._lay_out()
        self.names.currentRowChanged.connect(self._fill)
        for field in (self.name, self.host, self.user, self.folder, self.jump):
            field.textEdited.connect(self._keep)
        self.port.valueChanged.connect(self._keep)
        self.key.fileChanged.connect(self._keep)
        self._list(0)

    def _lay_out(self) -> None:
        add, remove = QPushButton(self.tr("Add")), QPushButton(self.tr("Remove"))
        self.try_it = QPushButton(self.tr("Test"))
        self.add, self.remove = add, remove
        left, form, column = QVBoxLayout(), QFormLayout(), QVBoxLayout()
        left.addWidget(self.names)
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        left.addLayout(buttons)
        for label, field in (
            (self.tr("Name"), self.name),
            (self.tr("Host"), self.host),
            (self.tr("Port"), self.port),
            (self.tr("User"), self.user),
            (self.tr("Folder of the profiles"), self.folder),
            (self.tr("Through the server"), self.jump),
            (self.tr("Private key"), self.key),
        ):
            form.addRow(label, field)
        note = QLabel(
            self.tr(
                "Your SSH settings, keys and agent are used. No password is asked nor kept. These"
                " servers are saved on this computer, never in the project."
            )
        )
        note.setWordWrap(True)
        self.box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        column.addLayout(form)
        for widget in (note, self.try_it, self.said):
            column.addWidget(widget)
        column.addStretch(1)
        column.addWidget(self.box)
        row = QHBoxLayout(self)
        row.addLayout(left, 1)
        row.addLayout(column, 2)
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        self.try_it.clicked.connect(self.test)
        self.box.accepted.connect(self.accept)
        self.box.rejected.connect(self.reject)

    def _list(self, row: int) -> None:
        self._filling = True
        self.names.clear()
        self.names.addItems([s.name or s.host or "…" for s in self._held])
        self._filling = False
        self.names.setCurrentRow(min(row, len(self._held) - 1))
        self._fill(self.names.currentRow())

    def _fill(self, row: int) -> None:
        if self._filling:
            return
        there = 0 <= row < len(self._held)
        server = self._held[row] if there else Server("", "", "")
        self._filling = True
        self.name.setText(server.name)
        self.host.setText(server.host)
        self.port.setValue(server.port)
        self.user.setText(server.user)
        self.folder.setText(server.folder)
        self.jump.setText(server.jump)
        self.key.setFilePath(server.key)
        self._filling = False
        self.said.clear()
        for field in (self.name, self.host, self.port, self.user, self.folder, self.jump, self.key):
            field.setEnabled(there)
        self.remove.setEnabled(there)
        self.try_it.setEnabled(there)

    def current(self) -> Server:
        """The server of the form."""
        return Server(
            self.name.text().strip(),
            self.host.text().strip(),
            self.folder.text().strip(),
            self.user.text().strip(),
            self.port.value(),
            self.jump.text().strip(),
            self.key.filePath().strip(),
        )

    def _keep(self, *_: Any) -> None:
        row = self.names.currentRow()
        if self._filling or not 0 <= row < len(self._held):
            return
        self._held[row] = self.current()
        self.names.item(row).setText(self._held[row].name or self._held[row].host or "…")

    def _add(self, *_: Any) -> None:
        self._held.append(Server(self.tr("New server"), "", ""))
        self._list(len(self._held) - 1)
        self.name.setFocus()
        self.name.selectAll()

    def _remove(self, *_: Any) -> None:
        row = self.names.currentRow()
        del self._held[row]
        self._list(row)

    def test(self, *_: Any) -> None:
        """Goes to the server and says what came of it."""
        try:
            client = self._servers.client(self.current())
        except ServerError as error:
            self.said.setText(ServerText().refused(error))
            return
        self.said.setText(self.tr("Asking the server…"))
        own = (self.names, self.add, self.remove, self.try_it)
        for widget in own:
            widget.setEnabled(False)

        def done(_result: Any, error: Exception | None) -> None:
            for widget in own:
                widget.setEnabled(True)
            if error is None:
                self.said.setText(self.tr("The server answers, and its folder can be written."))
            elif isinstance(error, ServerError):
                self.said.setText(ServerText().refused(error))
            else:
                self.said.setText(str(error))

        self.calls.call(client, lambda go_on: test(client, go_on), done)

    def accept(self) -> None:
        """Saves the servers, once each of them can be used."""
        for row, server in enumerate(self._held):
            try:
                server.check()
            except AddressError as error:
                self.names.setCurrentRow(row)
                self.said.setText(ServerText().refused(error))
                return
        try:
            self._servers.save(self._held)
        except OSError as refused:
            self.said.setText(str(refused))
            return
        super().accept()

    def done(self, result: int) -> None:
        self.calls.release()
        super().done(result)
