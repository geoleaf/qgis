# SPDX-License-Identifier: GPL-2.0-or-later
"""The Layers tab: the tree of QGIS, a box per layer and per named style."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from qgis.core import QgsLayerTree, QgsLayerTreeGroup, QgsVectorLayer
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QHeaderView,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..profile.paths import layer_config_path, layer_style_path
from ..profile.spec import BASEMAP, GEOJSON, IMAGE, SERVED, LayerLink
from ..reader.layers import is_exportable, style_names
from ..reader.services import why_refused
from .file_form import FileForm
from .layer_panel import LayerPanel
from .numbers import size_text
from .services import ServiceText
from .studio import Studio
from .tie_panel import TiePanel
from .validation_tab import tip

GROUP, LAYER, STYLE = "group", "layer", "style"
MISSING, UNTIED, REFUSED = "missing", "untied", "refused"
KIND = Qt.ItemDataRole.UserRole
SOURCE = KIND + 1
_STATES = Qt.CheckState


def _state(on: int, whole: int) -> Qt.CheckState:
    if on == 0:
        return _STATES.Unchecked
    return _STATES.Checked if on == whole else _STATES.PartiallyChecked


def rows(item: QTreeWidgetItem) -> Iterator[QTreeWidgetItem]:
    """The rows under one, at any depth."""
    for i in range(item.childCount()):
        yield item.child(i)
        yield from rows(item.child(i))


class LayersTab(QWidget):  # type: ignore[misc]
    """The rows follow the project, the boxes follow the draft."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self._services = ServiceText(self)
        self._watched: dict[str, Any] = {}
        self.tree = QTreeWidget()
        self.tree.setObjectName("LayersTree")
        self.tree.setAccessibleName(self.tr("Layers of the project"))
        self.tree.setHeaderLabels([self.tr("Layer"), self.tr("Data")])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.default = QPushButton(self.tr("Make this the default style"))
        self.default.setObjectName("DefaultStyleButton")
        self.panel, self.ties = LayerPanel(studio), TiePanel(studio)
        self._untied: dict[str, str] = {}
        self.form = FileForm(studio)
        self.parts = QTabWidget()
        data, column = QWidget(), QVBoxLayout()
        data.setLayout(column)
        column.addWidget(self.ties)
        column.addWidget(self.panel)
        column.addStretch(1)
        self.parts.addTab(data, self.tr("Data and losses"))
        self.parts.addTab(self.form, self.tr("Settings"))
        above, split = QWidget(), QSplitter(Qt.Orientation.Vertical)
        rows_of = QVBoxLayout(above)
        rows_of.setContentsMargins(0, 0, 0, 0)
        rows_of.addWidget(self.tree, 1)
        rows_of.addWidget(self.default)
        split.addWidget(above)
        split.addWidget(self.parts)
        split.setChildrenCollapsible(False)
        QVBoxLayout(self).addWidget(split)
        # A project changes in bursts, and never in the middle of a click on a box.
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(0)
        self._later.timeout.connect(self.rebuild)
        self.tree.itemChanged.connect(self._ticked)
        self.tree.currentItemChanged.connect(self._selected)
        self.default.clicked.connect(self._make_default)
        for signal in self._signals():
            signal.connect(self._schedule)
        self.rebuild()

    def _signals(self) -> list[Any]:
        project = self._studio.project
        root = project.layerTreeRoot()
        return [
            project.layersAdded,
            project.layersRemoved,
            root.layerOrderChanged,
            root.nameChanged,
            root.addedChildren,
            root.removedChildren,
        ]

    def release(self) -> None:
        """Stops listening to the project."""
        self._later.stop()
        for signal in self._signals():
            signal.disconnect(self._schedule)
        self._watch({})

    def _schedule(self, *_: Any) -> None:
        self._later.start()

    def _renamed(self, before: str, after: str) -> None:
        manager = self.sender()
        for source, layer in self._watched.items():
            if layer.styleManager() == manager:
                self._studio.rename_style(source, before, after)

    def _watch(self, layers: dict[str, Any]) -> None:
        """Listens to the styles of these layers only; one gone took its signals with it."""
        for source in self._watched.keys() - layers.keys():
            if self._studio.project.mapLayer(source) is not None:
                for signal in self._style_signals(self._watched[source]):
                    signal.disconnect(self._schedule)
                self._watched[source].styleManager().styleRenamed.disconnect(self._renamed)
        for source in layers.keys() - self._watched.keys():
            for signal in self._style_signals(layers[source]):
                signal.connect(self._schedule)
            layers[source].styleManager().styleRenamed.connect(self._renamed)
        self._watched = layers

    @staticmethod
    def _style_signals(layer: Any) -> list[Any]:
        manager = layer.styleManager()
        return [manager.styleAdded, manager.styleRemoved, manager.styleRenamed]

    # Rows

    def rebuild(self) -> None:
        """Lists the project again, selection and open rows kept."""
        chosen = self._key(self.tree.currentItem())
        shut = {self._key(r) for r in rows(self.tree.invisibleRootItem()) if not r.isExpanded()}
        known = {self._key(r) for r in rows(self.tree.invisibleRootItem())}
        self._studio.forget_weights()
        self.tree.blockSignals(True)
        self.tree.clear()
        self._fill(self.tree.invisibleRootItem(), self._studio.project.layerTreeRoot())
        for layer_id in self._studio.missing():
            text = self.tr("{layer} (no longer in the project)").format(layer=layer_id)
            self._row(self.tree.invisibleRootItem(), text, MISSING, layer_id)
        self._untied = self._studio.untied()
        if self._untied:
            only = self._row(
                self.tree.invisibleRootItem(), self.tr("Only in the profile"), GROUP, ""
            )
            for layer_id, name in self._untied.items():
                self._row(only, name, UNTIED, layer_id)
        for row in rows(self.tree.invisibleRootItem()):
            key = self._key(row)
            row.setExpanded(key not in shut if key in known else row.data(0, KIND) == GROUP)
        self.tree.blockSignals(False)
        self._watch({la.id(): la for la in self._studio.layers()})
        again = (r for r in rows(self.tree.invisibleRootItem()) if self._key(r) == chosen)
        self.tree.setCurrentItem(next(again, None))
        self.sync()

    @staticmethod
    def _key(row: QTreeWidgetItem | None) -> tuple[Any, ...]:
        return () if row is None else (row.data(0, KIND), row.data(0, SOURCE), row.text(0))

    def _row(self, parent: Any, text: str, kind: str, source: str) -> QTreeWidgetItem:
        row = QTreeWidgetItem(parent, [text])
        row.setData(0, KIND, kind)
        row.setData(0, SOURCE, source)
        row.setCheckState(0, _STATES.Unchecked)
        return row

    def _fill(self, parent: Any, group: QgsLayerTreeGroup) -> None:
        for node in group.children():
            if QgsLayerTree.isGroup(node):
                row = self._row(parent, node.name(), GROUP, "")
                self._fill(row, node)
                if not row.childCount():
                    parent.removeChild(row)
                continue
            layer = node.layer()
            if is_exportable(layer):
                row = self._row(parent, layer.name(), LAYER, layer.id())
                for name in style_names(layer) if isinstance(layer, QgsVectorLayer) else ():
                    self._row(row, name, STYLE, layer.id())
            elif why_refused(layer):
                row = self._row(parent, layer.name(), REFUSED, layer.id())
                row.setDisabled(True)
                row.setText(1, self.tr("cannot go out"))
                for column in (0, 1):
                    row.setToolTip(column, tip(self._services.refused(why_refused(layer))))

    # Boxes

    def sync(self, *_: Any) -> None:
        """Sets every box from the draft; no row moves, as a click may be under way."""
        self.tree.blockSignals(True)
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            self._sync(root.child(i))
        self.tree.blockSignals(False)
        if self._untied != self._studio.untied():  # a profile was opened, or a layer tied
            self._schedule()
        self._selected()

    def _sync(self, row: QTreeWidgetItem) -> tuple[int, int]:
        """Sets a row and those under it; how many layers are ticked under it, out of how many."""
        kind, source = row.data(0, KIND), row.data(0, SOURCE)
        if kind == GROUP:
            counts = [self._sync(row.child(i)) for i in range(row.childCount())]
            on, whole = sum(c[0] for c in counts), sum(c[1] for c in counts)
            row.setCheckState(0, _state(on, whole))
            return on, whole
        if kind in (MISSING, UNTIED):
            row.setCheckState(0, _STATES.Checked)
            return 1, 1
        if kind == REFUSED:
            row.setCheckState(0, _STATES.Unchecked)
            return 0, 0
        held = self._studio.linked(source)
        names = [s.name for s in held[1].styles] if held else []
        for i in range(row.childCount()):
            child = row.child(i)
            child.setCheckState(0, _state(child.text(0) in names, 1))
            child.setText(1, self.tr("default") if names[:1] == [child.text(0)] else "")
        whole = max(row.childCount(), len(names))
        row.setCheckState(0, _state(len(names), whole) if whole else _state(int(bool(held)), 1))
        row.setText(1, self._how(source, held[1]) if held else "")
        return int(held is not None), 1

    def _how(self, source: str, link: LayerLink) -> str:
        """What goes out of a layer: its size, or that it stays at its service, or as opened."""
        if not link.takes:
            return str(self.tr("as in the profile"))
        form = link.format
        served = {
            BASEMAP: self.tr("basemap"),
            IMAGE: self.tr("served image"),
            SERVED: self.tr("read at its service"),
        }
        size = self._studio.weight(source) if form == GEOJSON else None
        if size is None:
            return str(served.get(form, ""))
        return f"≈ {size_text(size)}"

    def _ticked(self, row: QTreeWidgetItem, column: int) -> None:
        if column:
            return
        kind, source = row.data(0, KIND), row.data(0, SOURCE)
        on = row.checkState(0) == _STATES.Checked
        if kind == STYLE:
            self._style(row, source, on)
        elif kind == GROUP:
            layers = [r.data(0, SOURCE) for r in rows(row) if r.data(0, KIND) == LAYER]
            self._studio.tick(layers, on)
            for held in [r.data(0, SOURCE) for r in rows(row) if r.data(0, KIND) == UNTIED]:
                self._studio.forget(held)
        elif kind in (MISSING, UNTIED):
            self._studio.forget(source)
            self._schedule()
        else:
            self._studio.tick([source], on)
        self.sync()

    def _style(self, row: QTreeWidgetItem, source: str, on: bool) -> None:
        held = self._studio.linked(source)
        names = [s.name for s in held[1].styles] if held else []
        kept = [n for n in names if n != row.text(0)]
        self._studio.set_styles(source, [*kept, row.text(0)] if on else kept)

    # Selection

    def _selected(self, *_: Any) -> None:
        row = self.tree.currentItem()
        kind = row.data(0, KIND) if row is not None else ""
        source = row.data(0, SOURCE) if kind in (LAYER, STYLE) else ""
        held = self._studio.linked(source) if source else None
        if kind in (MISSING, UNTIED):
            self.ties.show_layer(row.data(0, SOURCE))
            self.panel.show_layer("")
            self.panel.setVisible(False)
            path = layer_config_path(row.data(0, SOURCE))
            self.form.show_file(path if path in self._studio.draft.files else "")
            self.default.setEnabled(False)
            return
        self.ties.show_layer(held[0] if held else "")
        self.panel.setVisible(True)
        self.panel.show_layer(source, row.text(0) if kind == STYLE else "")
        self._show_settings(source, row.text(0) if kind == STYLE else "")
        ticked = kind == STYLE and row.checkState(0) == _STATES.Checked
        self.default.setEnabled(ticked and not row.text(1))

    def _show_settings(self, source: str, style: str) -> None:
        """The file of the row chosen: the configuration of a layer, or one of its styles."""
        held = self._studio.linked(source) if source else None
        path = layer_config_path(held[0]) if held and held[1].format != BASEMAP else ""
        if held and style:
            known = {s.name: s.id for s in held[1].styles}
            path = layer_style_path(held[0], known[style]) if style in known else ""
        name = self.tr("Settings of the style") if style else self.tr("Settings of the layer")
        self.parts.setTabText(1, name)
        self.form.show_file(path)

    def lead_to(self, source: str, style: str, pointer: str) -> None:
        """Shows the setting a finding is about."""
        self.select(source, style)
        self.parts.setCurrentWidget(self.form)
        self.form.lead_to(pointer)

    def lead_to_file(self, layer_id: str, path: str, pointer: str) -> None:
        """The same, for a layer that is only in the profile."""
        for row in rows(self.tree.invisibleRootItem()):
            if row.data(0, KIND) == UNTIED and row.data(0, SOURCE) == layer_id:
                self.tree.setCurrentItem(row)
                self.tree.scrollToItem(row)
        self.parts.setCurrentWidget(self.form)
        self.form.show_file(path)
        self.form.lead_to(pointer)

    def select(self, source: str, style: str = "") -> None:
        """Shows the row of a layer, or of one of its styles."""
        for row in rows(self.tree.invisibleRootItem()):
            kind, held = row.data(0, KIND), row.data(0, SOURCE)
            if (
                held == source
                and kind == (STYLE if style else LAYER)
                and style in ("", row.text(0))
            ):
                self.tree.setCurrentItem(row)
                self.tree.scrollToItem(row)
                return

    def _make_default(self, *_: Any) -> None:
        row = self.tree.currentItem()
        held = self._studio.linked(row.data(0, SOURCE)) if row is not None else None
        if held:
            others = [s.name for s in held[1].styles if s.name != row.text(0)]
            self._studio.set_styles(row.data(0, SOURCE), [row.text(0), *others])
