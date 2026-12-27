# SPDX-License-Identifier: GPL-2.0-or-later
"""Which layer of QGIS a layer of the profile goes with, and what it takes from it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ..output.source import OpenRefusedError
from ..profile.spec import DATA, SETTINGS, STYLES
from .studio import Studio

_NONE = "none"


class TiePanel(QWidget):  # type: ignore[misc]
    """Shown for the layers of an opened profile, and for those QGIS no longer has."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self._layer = ""
        self.source = QComboBox()
        self.source.setObjectName("TieSource")
        self.source.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        names = {
            DATA: self.tr("Data"),
            STYLES: self.tr("Styles"),
            SETTINGS: self.tr("Name, attributes, credit"),
        }
        self.boxes = {part: QCheckBox(name) for part, name in names.items()}
        self.every = QPushButton(self.tr("Same for every tied layer"))
        self.note = QLabel()
        self.note.setWordWrap(True)
        boxes = QHBoxLayout()
        for box in self.boxes.values():
            boxes.addWidget(box)
            box.clicked.connect(self._taken)
        boxes.addStretch(1)
        self._form = QFormLayout(self)
        self._form.addRow(self.tr("QGIS layer"), self.source)
        self._form.addRow(self.tr("Takes from it"), boxes)
        self._form.addRow("", self.every)
        self._form.addRow(self.note)
        self.source.activated.connect(self._tied)
        self.every.clicked.connect(self._spread)
        self.show_layer("")

    def show_layer(self, layer_id: str) -> None:
        """Shows a layer of the profile; nothing for one that simply follows QGIS."""
        studio = self._studio
        link = studio.draft.links.get(layer_id)
        opened, gone = studio.is_opened(layer_id), layer_id in studio.missing()
        self._layer = layer_id if opened or gone else ""
        self.setVisible(bool(self._layer))
        if not self._layer:
            return
        self.source.clear()
        held = studio.project.mapLayer(link.source) if link else None
        self.source.addItem(held.name() if held else self.tr("— none —"), "")
        if held and opened:
            self.source.addItem(self.tr("— none —"), _NONE)
        found = studio.candidates(layer_id)
        names = [layer.name() for layer in found]
        for layer in found:
            twice = names.count(layer.name()) > 1
            self.source.addItem(self._placed(layer) if twice else layer.name(), layer.id())
        takes = link.takes if link else frozenset()
        for part, box in self.boxes.items():
            box.setChecked(part in takes)
            box.setEnabled(held is not None and opened)
        self.every.setEnabled(held is not None and opened)
        self.note.setText("" if held else self._advice(gone))
        self.note.setVisible(not held)

    def _placed(self, layer: Any) -> str:
        """A name borne by several layers, with the group that tells them apart."""
        node = self._studio.project.layerTreeRoot().findLayer(layer.id())
        group = node.parent().name() if node is not None and node.parent() is not None else ""
        return f"{layer.name()} — {group}" if group else str(layer.name())

    def _advice(self, gone: bool) -> str:
        if gone:
            return str(self.tr("The layer it came from is not in the project: choose another one."))
        return str(self.tr("Goes out as it is in the profile."))

    def _takes(self) -> frozenset[str]:
        return frozenset(part for part, box in self.boxes.items() if box.isChecked())

    def _taken(self, *_: Any) -> None:
        self._apply([self._layer])

    def _spread(self, *_: Any) -> None:
        self._apply(list(self._studio.draft.links))

    def _apply(self, layers: list[str]) -> None:
        self._try(lambda: self._studio.take(layers, self._takes()))

    def _try(self, gesture: Callable[[], None]) -> None:
        shown = self._layer
        try:
            gesture()
        except (OpenRefusedError, OSError):
            self.show_layer(shown)
            self.note.setText(self.tr("The opened profile is no longer there: nothing changed."))
            self.note.setVisible(True)

    def _tied(self, *_: Any) -> None:
        source, layer = self.source.currentData(), self._layer
        if source == _NONE:
            self._try(lambda: self._studio.untie(layer))
        elif source:
            self._try(lambda: self._studio.tie(layer, source))
