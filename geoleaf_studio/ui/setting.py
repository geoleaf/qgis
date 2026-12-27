# SPDX-License-Identifier: GPL-2.0-or-later
"""One setting: a box that writes its key in the profile or leaves it out, its field, its help.

Off, the field shows the default GeoLeaf applies. The arrow gives the key back the value QGIS, or
the opened profile, gives it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from qgis.PyQt.QtCore import QObject, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..profile.descriptor import Param
from ..profile.draft import KeyState
from ..profile.forms import Role, first_value, is_deprecated, names_for, widget_for
from ..profile.pointer import MISSING
from .editors import Context, Editor, column, editor_for

_INDENT = 22  # pixels, the width of a box


@dataclass(frozen=True)
class Look:
    """How a setting stands: its key in the profile, and what may be done with it."""

    state: KeyState
    context: Context
    role: Role = Role.EDIT


class Words(QObject):  # type: ignore[misc]
    """What the forms say."""

    def role(self, role: Role) -> str:
        texts = {
            Role.NAMED: self.tr("Set above, with the name of the profile."),
            Role.WRITTEN: self.tr("Written by the plugin."),
            Role.BARRED: self.tr("Another setting of this style excludes it."),
        }
        return str(texts.get(role, ""))

    def help(self, param: Param) -> str:
        """What a key does, as GeoLeaf documents it, its values and its default."""
        lines = [param.help] if param.help else []
        if param.choices:
            values = ", ".join(str(c) for c in param.choices)
            lines.append(self.tr("Permitted values: {values}").format(values=values))
        default = self.tr("none")
        if param.default is not MISSING and param.default is not None:
            default = json.dumps(param.default, ensure_ascii=False)
        lines.append(self.tr("Default: {value}").format(value=default))
        if param.status != "used":
            lines.append(self._status(param.status))
        return "\n".join(line for line in lines if line)

    def _status(self, status: str) -> str:
        texts = {
            "partial": self.tr("Partly read by GeoLeaf"),
            "orphan": self.tr("Declared, never read by GeoLeaf"),
            "dead": self.tr("No longer read by GeoLeaf"),
            "alias": self.tr("Another name of a key"),
            "legacy": self.tr("Former name, still read"),
            "broken": self.tr("Read without effect"),
        }
        return str(texts.get(status, ""))


class Setting(QWidget):  # type: ignore[misc]
    """A row of a form."""

    changed = pyqtSignal(object)
    switched_off = pyqtSignal()
    restored = pyqtSignal()

    def __init__(self, param: Param, label: str) -> None:
        super().__init__()
        self.param = param
        self._words = Words(self)
        self._editor: Editor | None = None
        self._kind: tuple[Any, ...] = ()
        self._default = first_value(param) if param.default is not MISSING else MISSING
        self.switch = QCheckBox(label)
        self.switch.setAccessibleDescription(self.tr("Write this setting in the profile"))
        self.switch.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.back = self._tool("↺", self.tr("Back to its first value"))
        self.more = self._tool("?", self.tr("Help"))
        self.more.setCheckable(True)
        self.note, self._help = self._line(), self._line()
        self._body = QWidget()
        self._place = column(self._body)
        self._place.setContentsMargins(_INDENT, 0, 0, 0)
        for line in (self._help, self.note):
            self._place.addWidget(line)
        head = QHBoxLayout()
        head.addWidget(self.switch, 1)
        head.addWidget(self.back)
        head.addWidget(self.more)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 2, 0, 2)
        rows.setSpacing(2)
        rows.addLayout(head)
        rows.addWidget(self._body)
        self.switch.clicked.connect(self._switched)
        self.back.clicked.connect(lambda *_: self.restored.emit())
        self.more.toggled.connect(self._explain)

    def _tool(self, text: str, name: str) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setAutoRaise(True)
        button.setToolTip(name)
        button.setAccessibleName(f"{name} — {self.switch.text()}")
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return button

    def _line(self) -> QLabel:
        line = QLabel()
        line.setTextFormat(Qt.TextFormat.PlainText)
        line.setWordWrap(True)
        line.hide()
        return line

    def _explain(self, on: bool) -> None:
        self._help.setText(self._words.help(self.param))
        self._help.setVisible(on)

    def show_state(self, look: Look) -> None:
        """Shows the key as it stands; the field changes when the value is of another kind."""
        state, free = look.state, look.role is Role.EDIT
        shown = state.value if state.on else self._default
        self._fit(widget_for(self.param, shown), look.context)
        font = self.switch.font()
        font.setBold(state.touched)
        font.setStrikeOut(is_deprecated(self.param))
        self.switch.setFont(font)
        self.switch.setChecked(state.on)
        self.switch.setEnabled(free)
        self.back.setVisible(state.touched and free)
        if self._editor is not None:
            self._editor.put(shown)
            self._editor.setEnabled(state.on and free)
        self._note(self._words.role(look.role))

    def _fit(self, widget: str, context: Context) -> None:
        kind: tuple[Any, ...] = (widget, names_for(self.param.key, context.attributes))
        if widget == "collection":
            kind = (widget, context.attributes, context.wanted.advanced, context.wanted.deprecated)
        if kind == self._kind:
            return
        self._kind = kind
        if self._editor is not None:
            self._place.removeWidget(self._editor)
            self._editor.hide()
            self._editor.deleteLater()
        self._editor = editor_for(self.param, widget, context)
        self._editor.field.setAccessibleName(self.switch.text())
        self._editor.edited.connect(self.changed)
        self._editor.refused.connect(self._refused)
        self._place.insertWidget(0, self._editor)

    def _note(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _refused(self, wrong: bool) -> None:
        self._note(self.tr("This value cannot be read: it was not kept.") if wrong else "")

    def _switched(self, on: bool) -> None:
        if on:
            self.changed.emit(first_value(self.param))
        else:
            self.switched_off.emit()

    @property
    def editor(self) -> Editor | None:
        return self._editor

    def focus(self) -> None:
        """Puts the user on the field, or on its box while it is off."""
        reason = Qt.FocusReason.OtherFocusReason
        if self._editor is not None and self._editor.isEnabled():
            self._editor.setFocus(reason)
        else:
            self.switch.setFocus(reason)
