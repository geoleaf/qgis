# SPDX-License-Identifier: GPL-2.0-or-later
"""The life of the plugin in QGIS, and its trial window: tick layers, choose a folder, export."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.gui import QgsDockWidget, QgsFileWidget
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QAction, QIcon
from qgis.PyQt.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .output.folder import FolderMissingError, TargetExistsError
from .profile.compile import ProfileInvalidError
from .profile.spec import LayerSpec
from .reader.layers import ExportError, export_profile

TITLE = "GeoLeaf Studio"
_HERE = Path(__file__).resolve().parent
_LAYER_ID = Qt.ItemDataRole.UserRole


class StudioDock(QgsDockWidget):  # type: ignore[misc]
    """Lists the vector layers of a project, top first, each with a box."""

    def __init__(self, project: QgsProject, parent: QWidget | None = None) -> None:
        super().__init__(TITLE, parent)
        self.setObjectName("GeoLeafStudioDock")
        self._project = project
        self.name = QLineEdit(project.title() or self.tr("My map"))
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([self.tr("Layer")])
        self.report = QLabel()
        self.report.setWordWrap(True)
        self.report.setTextFormat(Qt.TextFormat.PlainText)
        button = QPushButton(self.tr("Export the profile"))
        button.setObjectName("ExportButton")
        button.clicked.connect(self.export)
        form = QFormLayout()
        form.addRow(self.tr("Name"), self.name)
        form.addRow(self.tr("Folder"), self.folder)
        body = QWidget()
        column = QVBoxLayout(body)
        column.addLayout(form)
        for widget in (self.tree, button, self.report):
            column.addWidget(widget)
        self.setWidget(body)
        project.layersAdded.connect(self.refresh)
        project.layersRemoved.connect(self.refresh)
        self.refresh()

    def release(self) -> None:
        """Stops listening to the project."""
        self._project.layersAdded.disconnect(self.refresh)
        self._project.layersRemoved.disconnect(self.refresh)

    def refresh(self, *_: Any) -> None:
        """Rebuilds the list, keeping the boxes of the layers still there."""
        ticked = {la.id() for la in self.chosen()}
        self.tree.clear()
        for layer in self._project.layerTreeRoot().layerOrder():
            if isinstance(layer, QgsVectorLayer) and layer.isSpatial():
                item = QTreeWidgetItem(self.tree, [layer.name()])
                item.setData(0, _LAYER_ID, layer.id())
                state = Qt.CheckState.Checked if layer.id() in ticked else Qt.CheckState.Unchecked
                item.setCheckState(0, state)

    def chosen(self) -> list[QgsVectorLayer]:
        """The ticked layers, top first."""
        rows = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        ticked = [r for r in rows if r.checkState(0) == Qt.CheckState.Checked]
        found = [self._project.mapLayer(r.data(0, _LAYER_ID)) for r in ticked]
        return [la for la in found if la is not None]

    def export(self, *_: Any) -> Path | None:
        """Writes the profile and reports it, losses included."""
        if not self.folder.filePath():
            self.report.setText(self.tr("Choose a destination folder."))
            return None
        parent = Path(self.folder.filePath())
        try:
            target, layers = export_profile(self.name.text(), self.chosen(), self._project, parent)
        except (
            ExportError,
            FolderMissingError,
            ProfileInvalidError,
            TargetExistsError,
            OSError,
        ) as error:
            self.report.setText(self._explain(error))
            return None
        written = self.tr("Profile written: {folder}").format(folder=target)
        self.report.setText(f"{written}\n{self._losses(layers)}")
        return target

    def _explain(self, error: Exception) -> str:
        if isinstance(error, FolderMissingError):
            return str(self.tr("Folder not found: {folder}")).format(folder=error.path)
        if isinstance(error, TargetExistsError):
            return str(self.tr("The folder already exists: {folder}")).format(folder=error.path)
        if isinstance(error, ProfileInvalidError):
            first = error.validation.errors[0]
            return str(self.tr("GeoLeaf would refuse this profile, at {where}: {reason}")).format(
                where=f"{first.path}{first.pointer}", reason=f"{first.key} {first.detail}".rstrip()
            )
        return str(error)

    def _losses(self, layers: list[LayerSpec]) -> str:
        line = self.tr("{layer}, style {style}: {loss}")
        lines = [
            line.format(
                layer=layer.label, style=style.label, loss=f"{loss.kind} {loss.detail}".rstrip()
            )
            for layer in layers
            for style in layer.styles
            for loss in style.lost
        ]
        if not lines:
            return str(self.tr("Everything was carried over."))
        return "\n".join([self.tr("Not carried over:"), *lines])


class GeoLeafStudio:
    """The plugin QGIS loads. What `initGui` and `show` add, `unload` removes."""

    def __init__(self, iface: Any) -> None:
        self._iface = iface
        self._action: QAction | None = None
        self._translator: QTranslator | None = None
        self.dock: StudioDock | None = None

    def initGui(self) -> None:
        """Adds the translation and the menu entry."""
        translator = QTranslator()
        language = QgsApplication.locale()[:2]
        if translator.load(str(_HERE / "i18n" / f"geoleaf_studio_{language}.qm")):
            QCoreApplication.installTranslator(translator)
            self._translator = translator
        self._action = QAction(QIcon(str(_HERE / "icon.png")), TITLE, self._iface.mainWindow())
        self._action.triggered.connect(self.show)
        self._iface.addPluginToWebMenu(TITLE, self._action)

    def show(self, *_: Any) -> None:
        """Opens the window, created at the first call."""
        if self.dock is None:
            self.dock = StudioDock(QgsProject.instance(), self._iface.mainWindow())
            self._iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.show()

    def unload(self) -> None:
        """Removes everything the plugin added to QGIS."""
        if self._action is not None:
            self._iface.removePluginWebMenu(TITLE, self._action)
            self._action.deleteLater()
            self._action = None
        if self.dock is not None:
            self.dock.release()
            self._iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator = None
