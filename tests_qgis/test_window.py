# SPDX-License-Identifier: GPL-2.0-or-later
"""The window: its boxes, its history, the draft kept with the project, its life in QGIS."""

from __future__ import annotations

import tempfile
from pathlib import Path

from qgis.core import QgsApplication, QgsProject
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QLocale, Qt
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QPushButton, QTreeWidgetItem

from geoleaf_studio.plugin import GeoLeafStudio, StudioDock
from geoleaf_studio.ui.layers_tab import rows
from tests_qgis.support import FakeIface, cities, wait

ON, OFF, PARTLY = (
    Qt.CheckState.Checked,
    Qt.CheckState.Unchecked,
    Qt.CheckState.PartiallyChecked,
)


def test_life_cycle() -> None:
    """In French, and nothing left once unloaded; twice, as a reload does."""
    QgsApplication.setLocale(QLocale("fr"))
    iface = FakeIface()
    for _ in range(2):
        plugin = GeoLeafStudio(iface)
        plugin.initGui()
        assert not iface.actions[0].icon().isNull(), "icône"
        plugin.show()
        assert plugin.dock.findChild(QPushButton, "ExportButton").text() == "Exporter le profil"
        tab = plugin.dock.export_tab
        tab.export()
        assert tab.report.text() == "Choisir un dossier de destination."
        with tempfile.TemporaryDirectory() as folder:
            tab.folder.setFilePath(folder)
            tab.export()
        assert tab.report.text() == "Aucune couche cochée."
        plugin.unload()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not iface.actions and not iface.window.findChildren(StudioDock)
        assert not iface.window.findChildren(QAction), "action restée"
        said = QCoreApplication.translate("ExportTab", "Export the profile")
        assert said == "Export the profile", "traducteur resté"


def _row(dock: StudioDock, name: str) -> QTreeWidgetItem:
    tree = dock.layers_tab.tree
    return next(r for r in rows(tree.invisibleRootItem()) if r.text(0) == name)


def test_boxes_history_and_default_style() -> None:
    """Every box is one gesture, undone and redone to the exact state."""
    project = QgsProject()
    layer = cities(project)
    group = project.layerTreeRoot().addGroup("Fonds")
    project.layerTreeRoot().removeLayer(layer)
    group.addLayer(layer)
    project.setDirty(False)
    dock = StudioDock(project)
    assert not project.isDirty(), "ouvrir la fenêtre ne change rien"
    first = layer.styleManager().currentStyle()
    _row(dock, "Fonds").setCheckState(0, ON)
    states = [_row(dock, n).checkState(0) for n in ("Fonds", "Villes à voir", first, "étoiles")]
    assert states == [ON] * 4 and project.isDirty()
    ticked = dock.studio.draft
    _row(dock, first).setCheckState(0, OFF)
    assert _row(dock, "Villes à voir").checkState(0) == PARTLY
    assert _row(dock, "étoiles").text(1) and not _row(dock, first).text(1), "style par défaut"
    dock.undo.trigger()
    assert dock.studio.draft == ticked and _row(dock, first).checkState(0) == ON
    dock.layers_tab.tree.setCurrentItem(_row(dock, "étoiles"))
    dock.layers_tab.default.click()
    styles = dock.studio.linked(layer.id())[1].styles
    assert [s.name for s in styles] == ["étoiles", first]
    dock.layers_tab.panel.precision.setValue(3)
    assert dock.studio.linked(layer.id())[1].precision == 3
    for _ in range(2):
        dock.undo.trigger()
    assert dock.studio.draft == ticked
    dock.undo.trigger()
    assert _row(dock, "Fonds").checkState(0) == OFF and not dock.undo.isEnabled()
    dock.redo.trigger()
    assert dock.studio.draft == ticked
    dock.release()


def test_the_tree_follows_the_project() -> None:
    project = QgsProject()
    layer = cities(project)
    dock = StudioDock(project)
    _row(dock, "Villes à voir").setCheckState(0, ON)
    layer.styleManager().addStyleFromLayer("neuf")
    wait(lambda: any(r.text(0) == "neuf" for r in rows(dock.layers_tab.tree.invisibleRootItem())))
    assert _row(dock, "neuf").checkState(0) == OFF, "un style neuf attend d'être coché"
    project.removeMapLayer(layer)
    wait(lambda: "villes_a_voir" in dock.layers_tab.tree.topLevelItem(0).text(0))
    dock.layers_tab.tree.topLevelItem(0).setCheckState(0, OFF)
    assert not dock.studio.draft.links
    wait(lambda: not dock.layers_tab.tree.topLevelItemCount())
    dock.release()


def test_the_draft_lives_with_the_project() -> None:
    """QG-02: closed and opened again, the project gives the draft back."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        project = QgsProject()
        layer = cities(project)
        dock = StudioDock(project)
        dock.project_tab.name.setText("Mes villes")
        dock.project_tab.name.editingFinished.emit()
        _row(dock, layer.name()).setCheckState(0, ON)
        held = dock.studio.draft
        path = str(Path(folder) / "essai.qgz")
        assert project.write(path)
        project.clear()
        assert not dock.studio.draft.links, "un projet vidé repart de zéro"
        assert project.read(path)
        assert dock.studio.draft == held and dock.studio.label() == "Mes villes"
        project.writeEntry("GeoLeafStudio", "/draft", "{abîmé")
        assert project.write(path) and project.read(path)
        assert dock.studio.unreadable and not dock.studio.draft.links
        dock.release()
        project.clear()
