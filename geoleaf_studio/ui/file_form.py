# SPDX-License-Identifier: GPL-2.0-or-later
"""The form of a profile file: a search, then every setting the descriptor gives it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from qgis.gui import QgsFilterLineEdit
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..profile.commands import restore, set_value, switch_off
from ..profile.descriptor import Param, load_descriptor
from ..profile.draft import DraftFile, key_state
from ..profile.forms import HIDDEN, Filter, matches, role_of, top_level, with_blocks
from ..profile.pointer import parse_pointer
from .collection import CollectionEditor, lead_to
from .editors import Context
from .menu import FunctionEditor
from .setting import Look, Setting
from .studio import Studio


@dataclass(frozen=True)
class _Page:
    """The settings of one kind of file, drawn once and shown for any file of that kind."""

    area: QScrollArea
    rows: tuple[Setting, ...]


class FileForm(QWidget):  # type: ignore[misc]
    """Shows a file of the draft, and turns every gesture into a command."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio, self._path = studio, ""
        self._params: tuple[Param, ...] = ()
        self._spelled: dict[int, tuple[Param, ...]] = {}  # the keys to draw, by those described
        self._pages: dict[int, _Page] = {}
        self._stale = False
        self.search = QgsFilterLineEdit()
        self.search.setPlaceholderText(self.tr("Search a setting"))
        self.search.setAccessibleName(self.search.placeholderText())
        self.modified = QCheckBox(self.tr("Changed"))
        self.advanced = QCheckBox(self.tr("Advanced"))
        self.deprecated = QCheckBox(self.tr("Deprecated"))
        self.count = QLabel()
        self.pages = QStackedWidget()
        boxes = QHBoxLayout()
        for box in (self.modified, self.advanced, self.deprecated):
            boxes.addWidget(box)
            box.toggled.connect(self.refresh)
        boxes.addStretch(1)
        boxes.addWidget(self.count)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.search)
        column.addLayout(boxes)
        column.addWidget(self.pages, 1)
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(150)
        self._wait.timeout.connect(self.refresh)
        self._found: QWidget | None = None
        self._reach = QTimer(self)
        self._reach.setSingleShot(True)
        self._reach.setInterval(50)
        self._reach.timeout.connect(self._scroll)
        self.search.textChanged.connect(lambda *_: self._wait.start())
        studio.changed.connect(self.sync)
        studio.reset.connect(self.sync)

    def _file(self) -> DraftFile | None:
        return self._studio.draft.files.get(self._path)

    def show_file(self, path: str) -> None:
        """Shows the settings of a file; none when the profile does not hold it."""
        self._path = path
        given = load_descriptor().params(path) if self._file() else ()
        self._params = self._spelled.setdefault(id(given), with_blocks(given))
        self.sync()

    def sync(self, *_: Any) -> None:
        """Follows the draft: at once when it is on screen, else when it comes back to it."""
        self._stale = not self.isVisible()
        if not self._stale:
            self.refresh()

    def showEvent(self, event: Any) -> None:  # noqa: N802  a Qt name
        super().showEvent(event)
        if self._stale:
            self._stale = False
            self.refresh()

    def _page(self) -> _Page:
        held = self._pages.get(id(self._params))
        if held is not None:
            return held
        inside = QWidget()
        column = QVBoxLayout(inside)
        rows = []
        for param in top_level(self._params):
            row = Setting(param, param.key)
            row.changed.connect(lambda value, p=param: self._set(p, value))
            row.switched_off.connect(lambda p=param: self._run(switch_off(self._path, p.pointer)))
            row.restored.connect(lambda p=param: self._run(restore(self._path, p.pointer)))
            column.addWidget(row)
            rows.append(row)
        column.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inside)
        self.pages.addWidget(area)
        page = _Page(area, tuple(rows))
        self._pages[id(self._params)] = page
        return page

    def refresh(self, *_: Any) -> None:
        """Shows every setting as it stands, those the filter keeps."""
        file = self._file()
        self.setEnabled(file is not None and bool(self._params))
        if file is None or not self._params:
            self.count.clear()
            return
        page = self._page()
        self.pages.setCurrentWidget(page.area)
        wanted = Filter(
            self.search.text(),
            self.modified.isChecked(),
            self.advanced.isChecked(),
            self.deprecated.isChecked(),
        )
        names = self._studio.attributes(self._path)
        context = Context(self._params, names, CollectionEditor, FunctionEditor, wanted)
        shown = whole = 0
        for row in page.rows:
            role = role_of(row.param, file, self._params)
            state = key_state(file, row.param.pointer)
            seen = role not in HIDDEN and matches(row.param, state.touched, wanted)
            whole += role not in HIDDEN
            shown += seen
            row.setVisible(seen)
            if seen:
                row.show_state(Look(state, context, role))
        self.count.setText(self.tr("{shown} of {total}").format(shown=shown, total=whole))

    def _set(self, param: Param, value: Any) -> None:
        self._run(set_value(self._path, param.pointer, value))

    def _run(self, command: Any) -> None:
        self._studio.execute(command)

    def lead_to(self, pointer: str) -> None:
        """Shows the setting a finding is about, whatever the filter hides."""
        if self._file() is None or not self._params:
            return
        self.search.clear()
        self.modified.setChecked(False)
        self.refresh()
        page = self._page()
        rows = [(row, row.param.key.split(".")) for row in page.rows]
        self._found = lead_to(rows, parse_pointer(pointer))
        self._reach.start()

    def _scroll(self) -> None:
        """Brings the setting on screen, once the form has its final height."""
        if self._found is not None and self._params:
            self._page().area.ensureWidgetVisible(self._found)
