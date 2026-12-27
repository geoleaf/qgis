# SPDX-License-Identifier: GPL-2.0-or-later
"""The window: its boxes, its history, the draft kept with the project, its life in QGIS."""

from __future__ import annotations

import tempfile
from pathlib import Path

from qgis.core import QgsApplication, QgsProject
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QLocale, Qt
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
)

from geoleaf_studio.plugin import GeoLeafStudio, StudioDock
from geoleaf_studio.profile.spec import Loss
from geoleaf_studio.ui.layers_tab import rows
from geoleaf_studio.ui.losses import LossText
from tests_qgis.support import FakeIface, cities, export, wait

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


def test_a_long_report_never_sets_the_size_of_the_window() -> None:
    dock = StudioDock(QgsProject())
    empty = dock.minimumSizeHint()
    dock.export_tab.report.setText("\n".join(["C:/" + "x" * 400] * 300))
    assert dock.minimumSizeHint() == empty and empty.height() < 700
    assert dock.export_tab.report.text().count("\n") == 299


def test_a_new_name_keeps_the_folder_of_a_profile_that_went_out() -> None:
    """The identifier follows the name until the profile goes out, then only its own field."""
    project = QgsProject()
    layer = cities(project)
    dock = StudioDock(project)
    tab, studio = dock.project_tab, dock.studio
    studio.tick([layer.id()], True)
    studio.set_label("Mes villes")
    assert studio.draft.id == "mes_villes", "coché, pas encore écrit"
    with tempfile.TemporaryDirectory() as folder:
        assert export(studio, Path(folder))[1] is None
    studio.set_label("Villes de France")
    assert studio.draft.id == "mes_villes" and studio.label() == "Villes de France"
    tab.identifier.setText("../Pas Bon")
    tab.identifier.editingFinished.emit()
    assert studio.draft.id == tab.identifier.text() == "mes_villes" and not tab.said.isHidden()
    assert "../Pas Bon" in tab.said.text()
    tab.identifier.setText("villes-2027")
    tab.identifier.editingFinished.emit()
    assert studio.draft.id == "villes-2027" and studio.label() == "Villes de France"
    assert tab.said.isHidden()
    studio.set_label("Encore")
    assert studio.draft.id == "villes-2027", "choisi par l'utilisateur"


def test_a_named_draft_that_comes_with_the_project_keeps_its_folder() -> None:
    project = QgsProject()
    layer = cities(project)
    first = StudioDock(project).studio
    first.tick([layer.id()], True)
    late = StudioDock(project).studio
    late.set_label("Sentiers")
    assert late.draft.id == "sentiers", "jamais nommé, jamais écrit"
    other = StudioDock(project).studio
    other.set_label("Risques")
    assert other.draft.id == "sentiers"


def test_a_profile_out_before_its_project_is_saved_keeps_its_folder() -> None:
    project = QgsProject()
    layer = cities(project)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        first = StudioDock(project).studio
        first.tick([layer.id()], True)
        kept = first.draft.id
        assert export(first, Path(folder))[1] is None
        assert project.write(str(Path(folder) / "essai.qgz"))
        late = StudioDock(project).studio
        late.set_label("Risques")
        assert late.draft.id == kept and late.label() == "Risques"
        project.clear()


def test_saving_under_another_name_leaves_the_profiles_to_their_project() -> None:
    project = QgsProject()
    layer = cities(project)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        assert project.write(str(Path(folder) / "a.qgz"))
        first = project.fileName()
        studio = StudioDock(project).studio
        studio.tick([layer.id()], True)
        kept = studio.draft.id
        assert export(studio, Path(folder))[1] is None and project.write(
            str(Path(folder) / "b.qgz")
        )
        assert studio.memory.of(Path(), kept, first) is not None
        project.clear()


def test_every_list_has_a_name_and_the_undo_tip_shows_a_name_as_it_is() -> None:
    project = QgsProject()
    layer = cities(project)
    dock = StudioDock(project)
    dock.studio.tick([layer.id()], True)
    for view in dock.findChildren(QAbstractItemView):
        if isinstance(view, QListWidget | QTreeWidget):
            assert view.accessibleName(), f"{view.objectName()} de {type(view.parent()).__name__}"
    dock.studio.set_label("<img src=x>")
    assert "<img" not in dock.undo.toolTip()


def test_the_note_of_a_module_stays_on_top() -> None:
    dock = StudioDock(QgsProject())
    dock.resize(430, 900)
    dock.show()
    dock.tabs.setCurrentWidget(dock.modules_tab)
    QCoreApplication.processEvents()
    note = dock.modules_tab.note
    assert note.isVisible() and note.y() == 0 and note.height() < 100
    dock.hide()


def test_what_qgis_calls_otherwise_is_said_with_its_words() -> None:
    texts = LossText()
    said = texts.of(
        [
            Loss("renderer", "heatmapRenderer"),
            Loss("symbol-layer", "SvgMarker"),
            Loss("label-placement", "AroundPoint"),
            Loss("renderer", "inconnu"),
        ]
    )
    assert not any(w in " ".join(said) for w in ("heatmapRenderer", "SvgMarker", "AroundPoint"))
    assert "inconnu" in said[3]
