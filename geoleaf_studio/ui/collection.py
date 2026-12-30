# SPDX-License-Identifier: GPL-2.0-or-later
"""A collection — themes, sections, rules, basemaps — edited element by element.

The list on top, the settings of the chosen element under it. The collection is written whole: a
key the descriptor does not know inside an element is carried along.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QWidget,
)

from ..profile.descriptor import Param
from ..profile.draft import KeyState
from ..profile.forms import Filter, elements, first_element, inner_key, matches, title_of
from ..profile.json_text import UNSAFE_KEYS, Json
from ..profile.pointer import MISSING, get_at, remove_at, set_at
from .editors import Context, Editor, column
from .menu import FunctionText
from .setting import Look, Setting

_ROW = 20  # pixels, one line of the list
_LEAST, _MOST = 3, 8


@dataclass(frozen=True)
class _Element:
    """An element, by its key in a map or its rank in a list."""

    key: str
    content: Json


class CollectionEditor(Editor):
    """A field like the others: it holds the collection, and gives the next one."""

    def __init__(self, param: Param, context: Context) -> None:
        self.list = QListWidget()
        self.list.setAccessibleName(param.key)
        super().__init__(QWidget())
        self._param, self._context = param, context
        self._map = param.collection == "map"
        self._rows: list[tuple[Setting, list[str]]] = []
        self._quiet = False
        self.setFocusProxy(self.list)
        self.key = QLineEdit()
        self.key.setPlaceholderText(self.tr("Identifier of the new element"))
        self.key.setAccessibleName(self.key.placeholderText())
        self.add = self._button("+", self.tr("Add an element"), self._add)
        self.remove = self._button("−", self.tr("Remove the element"), self._remove)
        self.up = self._button("↑", self.tr("Move up"), lambda: self._move(-1))
        self.down = self._button("↓", self.tr("Move down"), lambda: self._move(1))
        self._form = QWidget()
        self._column = column(self._form)
        self._lay_out()
        self.list.currentRowChanged.connect(self._chosen)
        self.key.returnPressed.connect(self._add)

    def _lay_out(self) -> None:
        bar = QHBoxLayout()
        shown: Sequence[QWidget] = (self.key, self.add, self.remove)
        if not self._map:
            shown = (self.add, self.remove, self.up, self.down)
        for widget in shown:
            bar.addWidget(widget)
        if not self._map:
            bar.addStretch(1)
        body = column(self.field)
        body.addWidget(self.list)
        body.addLayout(bar)
        body.addWidget(self._form)

    def _button(self, text: str, name: str, run: Any) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(name)
        button.setAccessibleName(name)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.clicked.connect(lambda *_: run())
        return button

    # The elements

    def _elements(self) -> list[_Element]:
        if isinstance(self._held, dict):
            return [_Element(k, v) for k, v in self._held.items()]
        if isinstance(self._held, list):
            return [_Element(str(i), v) for i, v in enumerate(self._held)]
        return []

    def _show(self, _value: Any) -> None:
        held, row, names = self._elements(), max(self.list.currentRow(), 0), FunctionText()
        self._quiet = True
        self.list.clear()
        for i, element in enumerate(held, 1):
            fallback = element.key if self._map else self.tr("Element {n}").format(n=i)
            QListWidgetItem(
                title_of(element.content, names.title(element.content, fallback)), self.list
            )
        self.list.setFixedHeight(_ROW * min(max(len(held), _LEAST), _MOST) + 8)
        self.list.setCurrentRow(min(row, len(held) - 1))
        self._quiet = False
        self._chosen()

    def _give(self, held: list[_Element], row: int) -> None:
        """Hands over the next collection, its chosen element given by rank."""
        after: Any = [e.content for e in held]
        if self._map:
            after = {e.key: e.content for e in held}
        self._held = after
        self._quiet = True
        self.list.setCurrentRow(row)  # what the redraw keeps
        self._quiet = False
        self._show(after)
        self.list.setCurrentRow(row)
        self.edited.emit(after)

    def _add(self) -> None:
        held, key = self._elements(), str(self.list.count())
        content = first_element(self._param, self._context.params)
        if self._map:
            key = self.key.text().strip()
            if not key or key in UNSAFE_KEYS or any(e.key == key for e in held):
                self.refused.emit(True)
                self.key.setFocus()
                return
            named = f"{self._param.key}[].id"
            content = {"id": key} if any(p.key == named for p in self._context.params) else content
            self.key.clear()
        self.refused.emit(False)
        self._give([*held, _Element(key, content)], len(held))

    def _remove(self) -> None:
        held, row = self._elements(), self.list.currentRow()
        if 0 <= row < len(held):
            self._give(held[:row] + held[row + 1 :], min(row, len(held) - 2))

    def _move(self, by: int) -> None:
        held, row = self._elements(), self.list.currentRow()
        if 0 <= row < len(held) and 0 <= row + by < len(held):
            held[row], held[row + by] = held[row + by], held[row]
            self._give(held, row + by)

    # The settings of one element

    def _build(self) -> None:
        """Draws the settings once, when an element is first shown."""
        wanted = Filter(
            advanced=self._context.wanted.advanced, deprecated=self._context.wanted.deprecated
        )
        for param in elements(self._param, self._context.params):
            keys = inner_key(self._param, param).split(".")
            row = Setting(param, ".".join(keys))
            row.setProperty("rare", not matches(param, False, wanted))
            row.changed.connect(lambda value, k=keys: self._write(k, value))
            row.switched_off.connect(lambda k=keys: self._write(k, MISSING))
            self._column.addWidget(row)
            self._rows.append((row, keys))

    def _chosen(self, *_: Any) -> None:
        if self._quiet:
            return
        held, row = self._elements(), self.list.currentRow()
        there = 0 <= row < len(held)
        for button, on in (
            (self.remove, there),
            (self.up, row > 0),
            (self.down, 0 <= row < len(held) - 1),
        ):
            button.setEnabled(on)
        self._form.setVisible(there)
        if not there:
            return
        if not self._rows:
            self._build()
        for setting, keys in self._rows:
            value = get_at(held[row].content, keys)
            state = KeyState(value is not MISSING, value, False)
            setting.setVisible(state.on or not setting.property("rare"))
            setting.show_state(Look(state, self._context))

    def _write(self, keys: list[str], value: Any) -> None:
        held, row = self._elements(), self.list.currentRow()
        if not 0 <= row < len(held):
            return
        content = held[row].content
        after = remove_at(content, keys) if value is MISSING else set_at(content, keys, value)
        held[row] = _Element(held[row].key, after)
        self._give(held, row)

    def focus_at(self, keys: list[str]) -> Setting | None:
        """Shows an element, then the setting in it that a pointer leads to, and gives it."""
        names = [e.key for e in self._elements()]
        if not keys or keys[0] not in names:
            self.list.setFocus()
            return None
        self.list.setCurrentRow(names.index(keys[0]))
        return lead_to(self._rows, keys[1:])


def lead_to(rows: Sequence[tuple[Setting, list[str]]], keys: list[str]) -> Setting | None:
    """Focuses the setting nearest to a pointer: the one it names, or that holds it."""
    for depth in range(len(keys), 0, -1):
        for setting, own in rows:
            if own == keys[:depth]:
                setting.show()
                if isinstance(setting.editor, CollectionEditor) and len(keys) > depth:
                    return setting.editor.focus_at(keys[depth:]) or setting
                setting.focus()
                return setting
    under = next((s for s, own in rows if keys and own[: len(keys)] == keys), None)
    if under is not None:
        under.focus()
    return under
