"""The trial window: tick layers, choose a folder, write the profile."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

from qgis.core import QgsProject, QgsVectorLayer
from qgis.gui import QgsDockWidget, QgsFileWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QAction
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

from .output.folder import export_folder
from .profile.build import ProfileSpec
from .reader.layers import read_profile

TITLE = "GeoLeaf Studio"
_LAYER_ID = Qt.ItemDataRole.UserRole


class StudioDock(QgsDockWidget):  # type: ignore[misc]
    """Lists the vector layers of a project, top first, each with a box."""

    def __init__(self, project: QgsProject, parent: QWidget | None = None) -> None:
        super().__init__(TITLE, parent)
        self.setObjectName("GeoLeafStudioDock")
        self._project = project
        self.name = QLineEdit(project.title() or "Ma carte")
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Couche"])
        self.report = QLabel()
        self.report.setWordWrap(True)
        self.report.setTextFormat(Qt.TextFormat.PlainText)
        button = QPushButton("Exporter le profil")
        button.clicked.connect(self.export)
        form = QFormLayout()
        form.addRow("Nom", self.name)
        form.addRow("Dossier", self.folder)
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
            self.report.setText("Choisir un dossier de destination.")
            return None
        read = partial(read_profile, self.name.text(), self.chosen(), self._project)
        try:
            target, spec = export_folder(Path(self.folder.filePath()), read)
        except (OSError, RuntimeError, ValueError) as error:
            self.report.setText(str(error))
            return None
        self.report.setText(f"Profil écrit : {target}\n{_losses(spec)}")
        return target


def _losses(spec: ProfileSpec) -> str:
    lines = [
        f"{layer.label}, style {style.label} : {loss.kind} {loss.detail}".rstrip()
        for layer in spec.layers
        for style in layer.styles
        for loss in style.lost
    ]
    return "Non repris :\n" + "\n".join(lines) if lines else "Tout a été repris."


class GeoLeafStudio:
    """The plugin QGIS loads."""

    def __init__(self, iface: Any) -> None:
        self._iface = iface
        self._action: QAction | None = None
        self.dock: StudioDock | None = None

    def initGui(self) -> None:
        self._action = QAction(TITLE, self._iface.mainWindow())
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
        self._iface.removePluginWebMenu(TITLE, self._action)
        if self.dock is not None:
            self.dock.release()
            self._iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
