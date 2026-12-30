# SPDX-License-Identifier: GPL-2.0-or-later
"""The Map tab (the files of the core) and the Modules tab: a list, and the form of the choice."""

from __future__ import annotations

from typing import Any

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..profile.commands import add_file, add_module, remove_file, remove_module
from ..profile.descriptor import load_descriptor
from ..profile.draft import empty_draft
from ..profile.menu import start_menu
from ..profile.paths import CORE_DIR, MENU_FILE, module_path
from .file_form import FileForm
from .studio import Studio

_NAME = Qt.ItemDataRole.UserRole
_CHECKED, _UNCHECKED = Qt.CheckState.Checked, Qt.CheckState.Unchecked


def _stem(path: str) -> str:
    return path.rsplit("/", 1)[-1].removesuffix(".json")


class CoreTab(QWidget):  # type: ignore[misc]
    """One file of `config/core/` at a time."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.files = QComboBox()
        self.files.setObjectName("CoreFiles")
        self.files.setAccessibleName(self.tr("Settings of the map"))
        self._first = {p: f.base for p, f in empty_draft("x").files.items()}
        self._first[MENU_FILE] = start_menu()
        self._fill()
        self.note = QLabel(
            self.tr(
                "Without this file, GeoLeaf arranges the menu itself. Create it to choose the "
                "tabs, and the functions of each one. A function that is switched off stays hidden."
            )
        )
        self.note.setWordWrap(True)
        self.add = QPushButton()
        self.remove = QPushButton(self.tr("Go back to the menu of GeoLeaf"))
        self.form = FileForm(studio)
        column = QVBoxLayout(self)
        for widget in (self.files, self.note, self.add, self.remove):
            column.addWidget(widget)
        column.addWidget(self.form, 1)
        column.addStretch(0)  # keeps the note on top while the form is hidden
        self.files.currentIndexChanged.connect(self.sync)
        self.add.clicked.connect(self._add)
        self.remove.clicked.connect(lambda *_: self._studio.execute(remove_file(self._path())))
        self.sync()

    def _fill(self) -> None:
        """The files of the core. One that only serves an opened profile shows with it."""
        names, held = self._names(), self._studio.draft.files
        known = [p for p in load_descriptor().files if p.startswith(f"{CORE_DIR}/")]
        there = {_stem(p) for p in known if p in self._first or p in held}
        if there == {self.files.itemData(i) for i in range(self.files.count())}:
            return
        chosen = self.files.currentData()
        self.files.blockSignals(True)
        self.files.clear()
        rank = list(names)
        for name in sorted(there, key=lambda n: rank.index(n) if n in names else len(rank)):
            self.files.addItem(names.get(name, name), name)
        self.files.setCurrentIndex(max(self.files.findData(chosen), 0))
        self.files.blockSignals(False)

    def _names(self) -> dict[str, str]:
        return {
            "ui": self.tr("Interface and layer list"),
            "menu": self.tr("Menu"),
            "basemaps": self.tr("Basemaps"),
            "themes": self.tr("Themes"),
            "layers": self.tr("Order of the layers"),
            "features": self.tr("Map options"),
            "mapping": self.tr("Mappings"),
        }

    def _path(self) -> str:
        return f"{CORE_DIR}/{self.files.currentData()}.json"

    def sync(self, *_: Any) -> None:
        self._fill()
        there, menu = self._path() in self._studio.draft.files, self._path() == MENU_FILE
        self.add.setText(self.tr("Create the menu") if menu else self.tr("Add this file"))
        self.add.setVisible(not there)
        self.note.setVisible(menu and not there)
        self.remove.setVisible(menu and there)
        self.form.show_file(self._path())
        self.form.setVisible(there)

    def _add(self, *_: Any) -> None:
        path = self._path()
        self._studio.execute(add_file(path, self._first[path]))

    def lead_to(self, path: str, pointer: str) -> None:
        index = self.files.findData(_stem(path))
        if index >= 0:
            self.files.setCurrentIndex(index)
            self.form.lead_to(pointer)


class ModulesTab(QWidget):  # type: ignore[misc]
    """A box per module: ticked, its file is in the profile."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.list = QListWidget()
        self.list.setObjectName("ModuleList")
        self.list.setAccessibleName(self.tr("Modules"))
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.form = FileForm(studio)
        below = QWidget()
        column = QVBoxLayout(below)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.note)
        column.addWidget(self.form, 1)
        column.addStretch(0)  # keeps the note on top while the form is hidden
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.list)
        split.addWidget(below)
        split.setStretchFactor(1, 1)
        QVBoxLayout(self).addWidget(split)
        self._fill()
        self.list.itemChanged.connect(self._ticked)
        self.list.currentItemChanged.connect(self._chosen)
        self.list.setCurrentRow(0)

    def _fill(self) -> None:
        """The modules of the descriptor, then those of the profile it does not know."""
        known, held = load_descriptor().modules, set(self._studio.draft.module_ids())
        self.list.blockSignals(True)
        chosen = self.list.currentRow()
        self.list.clear()
        for name in [*sorted(known), *sorted(held - known.keys())]:
            plugin = name in known and known[name].origin == "plugin"
            text = self.tr("{name} — GeoLeaf plugin").format(name=name) if plugin else name
            item = QListWidgetItem(text, self.list)
            item.setData(_NAME, name)
            item.setCheckState(_CHECKED if name in held else _UNCHECKED)
        self.list.setCurrentRow(chosen)
        self.list.blockSignals(False)

    def sync(self, *_: Any) -> None:
        self._fill()
        self._chosen()

    def _ticked(self, item: QListWidgetItem) -> None:
        name, on = item.data(_NAME), item.checkState() == _CHECKED
        self.list.setCurrentItem(item)
        self._studio.execute(add_module(name) if on else remove_module(name))

    def _chosen(self, *_: Any) -> None:
        item = self.list.currentItem()
        name = item.data(_NAME) if item is not None else ""
        module = load_descriptor().modules.get(name)
        there = name in self._studio.draft.module_ids()
        lines = []
        if module is None and name:
            lines.append(
                self.tr(
                    "This version of the plugin does not know this module: it goes out as it is."
                )
            )
        if module is not None and module.origin == "plugin":
            package = f"@geoleaf-plugins/{name}"
            lines.append(self.tr("The site must install {package}.").format(package=package))
        if not there and name:
            lines.append(self.tr("Tick the module to set it."))
        self.note.setText("\n".join(lines))
        self.note.setVisible(bool(lines))
        self.form.show_file(module_path(name) if there else "")
        self.form.setVisible(there)

    def lead_to(self, path: str, pointer: str) -> None:
        name = _stem(path)
        for row in range(self.list.count()):
            if self.list.item(row).data(_NAME) == name:
                self.list.setCurrentRow(row)
                self.form.lead_to(pointer)
                return
