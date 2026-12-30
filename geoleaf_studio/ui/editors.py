# SPDX-License-Identifier: GPL-2.0-or-later
"""The fields a setting is typed in, one per kind of value.

Each holds a value (`put`), and says when the user has finished with another one (`edited`): a
gesture is one step of the history, not one per keystroke. What cannot be read is said beside the
field (`refused`) and never reaches the profile.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, override

from qgis.gui import QgsColorButton, QgsScaleWidget
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFocusEvent
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..profile.descriptor import Param
from ..profile.forms import Filter, is_scale, names_for, names_function, number
from ..profile.pointer import MISSING

_LINES = 4
_JSON_LINES = 6
_ROW = 20  # pixels, one line of a list
_SHOWN = 6
_ON, _OFF = Qt.CheckState.Checked, Qt.CheckState.Unchecked


@dataclass(frozen=True)
class Context:
    """What a field may need to know of its form: the keys of the file, the attributes of its
    layer, what the user asked to see, and how a collection and a function of the menu are drawn."""

    params: tuple[Param, ...]
    attributes: tuple[str, ...]
    collection: Callable[[Param, Context], Editor]
    function: Callable[[], Editor]
    wanted: Filter = field(default_factory=Filter)


class Editor(QWidget):  # type: ignore[misc]
    """A field. `put` never speaks: only the user does."""

    edited = pyqtSignal(object)
    refused = pyqtSignal(bool)

    def __init__(self, field: QWidget, *beside: QWidget) -> None:
        super().__init__()
        self.field = field
        self._held: Any = MISSING
        self.setFocusProxy(field)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(field, 1)
        for widget in beside:
            line.addWidget(widget)

    def put(self, value: Any) -> None:
        """Shows a value, `MISSING` for none."""
        self._held = value
        self.refused.emit(False)
        self._show(value)

    def _show(self, value: Any) -> None:
        raise NotImplementedError

    def _say(self, value: Any) -> None:
        """What the user has typed, when it is new."""
        self.refused.emit(False)
        if type(value) is not type(self._held) or value != self._held:
            self._held = value
            self.edited.emit(value)


class TextEditor(Editor):
    """A line of text, with names to choose from when the key names something."""

    def __init__(self, names: Sequence[str] = ()) -> None:
        self.line = QLineEdit()
        super().__init__(self.line)
        self.offer(names)
        self.line.editingFinished.connect(self._done)

    def offer(self, names: Sequence[str]) -> None:
        completer = QCompleter(list(names), self.line) if names else None
        if completer is not None:
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.line.setCompleter(completer)

    def _show(self, value: Any) -> None:
        self.line.setText(value if isinstance(value, str) else "")
        self.line.setCursorPosition(0)

    def _done(self) -> None:
        text = self.line.text()
        if text or self._held is not MISSING:
            self._say(text)


class NameEditor(Editor):
    """The name of an attribute: chosen in the list, or typed."""

    def __init__(self, names: Sequence[str]) -> None:
        self.box = QComboBox()
        self.box.setEditable(True)
        self.box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        super().__init__(self.box)
        self.box.addItems(list(names))
        self.box.activated.connect(self._done)
        self.box.lineEdit().editingFinished.connect(self._done)

    def _show(self, value: Any) -> None:
        self.box.setEditText(value if isinstance(value, str) else "")

    def _done(self, *_: Any) -> None:
        text = self.box.currentText()
        if text or self._held is not MISSING:
            self._say(text)


class NumberEditor(Editor):
    """A number, within the bounds of its key."""

    def __init__(self, param: Param) -> None:
        self.line = QLineEdit()
        super().__init__(self.line)
        self._param = param
        bounds = ["" if b is None else f"{b:g}" for b in (param.min, param.max)]
        if any(bounds):
            self.line.setToolTip(" … ".join(bounds))
        self.line.editingFinished.connect(self._done)

    def _show(self, value: Any) -> None:
        self.line.setText("" if value is MISSING or value is None else json.dumps(value))

    def _done(self) -> None:
        text = self.line.text()
        if not text and self._held is MISSING:
            return
        value = number(text, self._param)
        if value is None:
            self.refused.emit(True)
        else:
            self._say(value)


class ScaleEditor(Editor):
    """A scale, as QGIS writes them; none is `null`."""

    def __init__(self) -> None:
        self.scale = QgsScaleWidget()
        self.scale.setAllowNull(True)
        self._quiet = False
        super().__init__(self.scale)
        self.scale.scaleChanged.connect(self._done)

    def _show(self, value: Any) -> None:
        self._quiet = True
        if isinstance(value, int | float) and value > 0:
            self.scale.setScale(float(value))
        else:
            self.scale.setNull()
        self._quiet = False

    def _done(self, *_: Any) -> None:
        if not self._quiet:
            self._say(None if self.scale.isNull() else round(self.scale.scale()))


class SwitchEditor(Editor):
    """Yes or no."""

    def __init__(self) -> None:
        self.box = QCheckBox(self.tr("Yes"))
        super().__init__(self.box)
        self.box.toggled.connect(self._name)
        self.box.clicked.connect(lambda on: self._say(bool(on)))
        self._name(False)

    def _name(self, on: bool) -> None:
        self.box.setText(self.tr("Yes") if on else self.tr("No"))

    def _show(self, value: Any) -> None:
        self.box.setChecked(value is True)


class ChoiceEditor(Editor):
    """One value of a closed list."""

    def __init__(self, values: Sequence[Any]) -> None:
        self.box = QComboBox()
        super().__init__(self.box)
        for value in values:
            self.box.addItem(str(value), value)
        self.box.activated.connect(lambda i: self._say(self.box.itemData(i)))

    def _show(self, value: Any) -> None:
        self.box.setCurrentIndex(-1 if value is MISSING else self.box.findData(value))


class ColorEditor(Editor):
    """A colour: typed as the profile writes it, or picked."""

    def __init__(self) -> None:
        self.line, self.button = QLineEdit(), QgsColorButton()
        self.button.setShowNull(False)
        super().__init__(self.line, self.button)
        self.line.editingFinished.connect(self._typed)
        self.button.colorChanged.connect(self._picked)

    def _show(self, value: Any) -> None:
        text = value if isinstance(value, str) else ""
        self.line.setText(text)
        self.button.blockSignals(True)
        self.button.setColor(QColor(text) if QColor.isValidColorName(text) else QColor())
        self.button.blockSignals(False)

    def _typed(self) -> None:
        text = self.line.text().strip()
        if not text:
            if self._held is not MISSING:
                self.refused.emit(True)
            return
        self._say(text)

    def _picked(self, color: QColor) -> None:
        if color.isValid():
            self.line.setText(color.name())
            self._say(color.name())


class _Page(QPlainTextEdit):  # type: ignore[misc]
    """Several lines, done with when the focus leaves."""

    left = pyqtSignal()

    def __init__(self, lines: int) -> None:
        super().__init__()
        self.setTabChangesFocus(True)
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 2 * self.frameWidth() + 8)

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.left.emit()


class TagsEditor(Editor):
    """A list of texts, one per line."""

    def __init__(self) -> None:
        self.page = _Page(_LINES)
        super().__init__(self.page)
        self.page.setPlaceholderText(self.tr("One value per line"))
        self.page.left.connect(self._done)

    def _show(self, value: Any) -> None:
        self.page.setPlainText("\n".join(value) if isinstance(value, list) else "")

    def _done(self) -> None:
        lines = [line.strip() for line in self.page.toPlainText().splitlines()]
        found = [line for line in lines if line]
        if found or self._held is not MISSING:
            self._say(found)


class ChecklistEditor(Editor):
    """A list of texts out of a closed one: a box each. One the list does not know is kept."""

    def __init__(self, values: Sequence[Any]) -> None:
        self.list = QListWidget()
        super().__init__(self.list)
        self._known = [str(v) for v in values]
        self.list.setFixedHeight(_ROW * min(len(self._known), _SHOWN) + 8)
        self.list.itemChanged.connect(self._done)

    def _show(self, value: Any) -> None:
        held = value if isinstance(value, list) else []
        self.list.blockSignals(True)
        self.list.clear()
        for name in dict.fromkeys([*self._known, *held]):
            QListWidgetItem(name, self.list).setCheckState(_ON if name in held else _OFF)
        self.list.blockSignals(False)

    def _done(self, *_: Any) -> None:
        items = [self.list.item(i) for i in range(self.list.count())]
        self._say([i.text() for i in items if i.checkState() == _ON])


class JsonEditor(Editor):
    """Any value, as JSON: what no other field can show."""

    def __init__(self) -> None:
        self.page = _Page(_JSON_LINES)
        super().__init__(self.page)
        font = self.page.font()
        font.setFamily("monospace")
        self.page.setFont(font)
        self.page.left.connect(self._done)

    def _show(self, value: Any) -> None:
        text = "" if value is MISSING else json.dumps(value, ensure_ascii=False, indent=2)
        self.page.setPlainText(text)

    def _done(self) -> None:
        text = self.page.toPlainText().strip()
        if not text and self._held is MISSING:
            return
        try:
            value = json.loads(text, parse_constant=_no_constant)
        except (ValueError, RecursionError):
            self.refused.emit(True)
            return
        if json.dumps(value) != json.dumps(self._held if self._held is not MISSING else None):
            self._held = value
            self.edited.emit(value)
        self.refused.emit(False)


def _no_constant(name: str) -> Any:
    raise ValueError(name)  # NaN and Infinity are not JSON


def editor_for(  # noqa: PLR0911  one answer per kind of field
    param: Param, widget: str, context: Context
) -> Editor:
    """The field of a setting."""
    names = names_for(param.key, context.attributes)
    if widget == "collection":
        return context.collection(param, context)
    if widget == "tags":
        choices = names if names is not None else param.choices
        return ChecklistEditor(choices) if choices else TagsEditor()
    if widget in ("text", "url"):
        if names_function(param):
            return context.function()
        words = [str(c) for c in param.choices]
        return TextEditor(words) if names is None else NameEditor(names)
    if widget == "number":
        return ScaleEditor() if is_scale(param) else NumberEditor(param)
    if widget == "dropdown":
        return ChoiceEditor(param.enum)
    simple = {"checkbox": SwitchEditor, "color": ColorEditor}
    return simple.get(widget, JsonEditor)()


def column(parent: QWidget) -> QVBoxLayout:
    """A column without margins, for a widget made of others."""
    out = QVBoxLayout(parent)
    out.setContentsMargins(0, 0, 0, 0)
    return out
