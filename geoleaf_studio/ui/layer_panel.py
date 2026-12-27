# SPDX-License-Identifier: GPL-2.0-or-later
"""How the data of one ticked layer goes out: attributes, precision, format, likely size."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from qgis.core import QgsVectorLayer
from qgis.PyQt.QtCore import QLocale, Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from ..profile.checks import HEAVY_FILE
from ..profile.session import MAX_PRECISION
from ..profile.spec import FLATGEOBUF, GEOJSON
from .losses import LossText
from .studio import Studio

_CHECKED = Qt.CheckState.Checked
_VISIBLE_FIELDS = 110  # pixels
_TEXT_LINES = 3


class LayerPanel(QGroupBox):  # type: ignore[misc]
    """Greyed out while no ticked layer is selected."""

    def __init__(self, studio: Studio, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._studio = studio
        self._source = ""
        self._filling = False
        self.fields = QListWidget()
        self.fields.setMaximumHeight(_VISIBLE_FIELDS)
        self.precision = QSpinBox()
        self.precision.setRange(0, MAX_PRECISION)
        self.precision.setKeyboardTracking(False)
        self.format = QComboBox()
        self.format.addItem("GeoJSON", GEOJSON)
        self.format.addItem("FlatGeobuf", FLATGEOBUF)
        self.weight = QLabel()
        self.weight.setWordWrap(True)
        self.weight.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.weight.setMinimumHeight(_TEXT_LINES * self.fontMetrics().lineSpacing())
        self.lost = QPlainTextEdit()
        self.lost.setReadOnly(True)
        self.lost.setMaximumHeight(_VISIBLE_FIELDS)
        self.lost.setTabChangesFocus(True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        form = QFormLayout(self)
        form.addRow(self.tr("Attributes"), self.fields)
        form.addRow(self.tr("Decimals of the coordinates"), self.precision)
        form.addRow(self.tr("Format"), self.format)
        form.addRow(self.tr("Data"), self.weight)
        form.addRow(self.tr("Not carried over"), self.lost)
        self.fields.itemChanged.connect(self._changed)
        self.precision.valueChanged.connect(self._changed)
        self.format.currentIndexChanged.connect(self._changed)
        self.show_layer("")

    def show_layer(self, source: str, style: str = "") -> None:
        """Fills the panel with how a layer goes out; what is lost is that of one style, or all."""
        held = self._studio.linked(source) if source else None
        layer = self._studio.project.mapLayer(source) if held else None
        self._source = source if layer is not None else ""
        self.setEnabled(layer is not None)
        self.setTitle(layer.name() if layer is not None else self.tr("No ticked layer selected"))
        self._filling = True
        try:
            if held is None or layer is None:
                self.fields.clear()
                self.weight.clear()
                self.lost.clear()
                return
            self._fill_fields(layer, held[1].fields, self._studio.needed(held[0]))
            self.precision.setValue(held[1].precision)
            self.precision.setEnabled(held[1].format == GEOJSON)
            self.format.setCurrentIndex(self.format.findData(held[1].format))
            self.weight.setText(self._weight(held[1].format))
            self.lost.setPlainText(self._lost(style))
        finally:
            self._filling = False

    def _fill_fields(
        self, layer: QgsVectorLayer, kept: tuple[str, ...] | None, needed: set[str]
    ) -> None:
        names = [f.name() for f in layer.fields()]
        if names != [self.fields.item(i).text() for i in range(self.fields.count())]:
            self.fields.clear()
            for name in names:
                QListWidgetItem(name, self.fields)
        for i, name in enumerate(names):
            on, item = kept is None or name in {*kept, *needed}, self.fields.item(i)
            item.setCheckState(_CHECKED if on else Qt.CheckState.Unchecked)
            flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            item.setFlags(flags if name in needed else flags | Qt.ItemFlag.ItemIsEnabled)
            item.setToolTip(self.tr("Used by a style") if name in needed else "")

    def _lost(self, only: str) -> str:
        texts, lines = LossText(self), []
        for style, losses in self._studio.losses(self._source).items():
            found = texts.of(losses) if style in ("", only) or not only else []
            lines += [f"{style}:"] if found and style and not only else []
            lines += [f"• {text}" for text in found]
        return "\n".join(lines) or str(self.tr("Everything is carried over."))

    def _weight(self, form: str) -> str:
        size = self._studio.weight(self._source)
        if form == FLATGEOBUF:
            return str(
                self.tr("A lighter file; the site needs the “flatgeobuf” plugin of GeoLeaf.")
            )
        if size is None:
            return str(self.tr("Size unknown before the export"))
        text = str(self.tr("About {size}")).format(size=QLocale().formattedDataSize(size))
        if size > HEAVY_FILE:
            text += " " + self.tr("— heavy for a browser: prefer FlatGeobuf.")
        return text

    def _changed(self, *_: Any) -> None:
        held = self._studio.linked(self._source) if self._source else None
        if self._filling or held is None:
            return
        items = [self.fields.item(i) for i in range(self.fields.count())]
        kept = tuple(i.text() for i in items if i.checkState() == _CHECKED)
        after = replace(
            held[1],
            fields=None if len(kept) == len(items) else kept,
            precision=self.precision.value(),
            format=self.format.currentData(),
        )
        self._studio.relink(self._source, after)
