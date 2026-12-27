# SPDX-License-Identifier: GPL-2.0-or-later
"""What a project fills in by itself, and what is checked before it goes out."""

from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsEditorWidgetSetup,
    QgsFeature,
    QgsGeometry,
    QgsLayerTreeModel,
    QgsMapThemeCollection,
    QgsProject,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsVectorLayer,
)

from geoleaf_studio.profile.draft import content
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.export_tab import ExportTab
from geoleaf_studio.ui.studio import Studio
from tests_qgis.support import cities, export, studio_of, wait

ON_MAP = "layers/villes_a_voir/villes_a_voir_config.json"


def tracks(project: QgsProject) -> QgsVectorLayer:
    layer = QgsVectorLayer("LineString?crs=EPSG:4326&field=nom:string", "Pistes", "memory")
    feature = QgsFeature(layer.fields())
    feature.setAttributes(["Nord"])
    feature.setGeometry(QgsGeometry.fromWkt("LINESTRING(2 48, 3 49)"))
    layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    project.addMapLayer(layer, False)
    return layer


def rich() -> tuple[QgsProject, QgsVectorLayer, QgsVectorLayer]:
    """Towns in a group, tracks in a group inside it, two map themes, a form, metadata."""
    project = QgsProject()
    towns, lines, root = cities(project), tracks(project), project.layerTreeRoot()
    outer = root.insertGroup(0, "Terrain")
    inner = outer.addGroup("Réseau")
    inner.setExpanded(False)
    inner.addLayer(lines)
    towns.setFieldAlias(0, "Nom de la ville")
    towns.setEditorWidgetSetup(2, QgsEditorWidgetSetup("Hidden", {}))
    towns.setDisplayExpression('"nom"')
    held = towns.metadata()
    held.setRights(["© Mairie"])
    held.setLicenses(["Licence Ouverte 2.0"])
    towns.setMetadata(held)
    themes: QgsMapThemeCollection = project.mapThemeCollection()
    towns.styleManager().setCurrentStyle("étoiles")
    root.findLayer(lines.id()).setItemVisibilityChecked(False)
    state = themes.createThemeFromCurrentState(root, _tree_model(project))
    themes.insert("Villes seules", state)
    towns.styleManager().setCurrentStyle(towns.styleManager().styles()[0])
    about = project.metadata()
    about.setAbstract("Où aller.")
    project.setMetadata(about)
    return project, towns, lines


def test_a_theme_says_what_it_loses() -> None:
    """A class off in the style itself is no loss; one off in the theme only is."""
    project = QgsProject()
    layer = cities(project)
    held = layer.renderer()
    held.updateCategoryRenderState(0, False)
    root, themes = project.layerTreeRoot(), project.mapThemeCollection()
    themes.insert("Tel quel", themes.createThemeFromCurrentState(root, _tree_model(project)))
    record = themes.mapThemeState("Tel quel").layerRecords()[0]
    record.usingLegendItems = True
    record.checkedLegendItems = {held.legendSymbolItems()[1].ruleKey()}
    themes.insert("Tel quel", _state(record))
    studio = studio_of(project, [layer], "Carte")
    studio.check()
    assert studio.lost == (), studio.lost
    record.checkedLegendItems = {held.legendSymbolItems()[0].ruleKey()}
    themes.insert("Moins", _state(record))
    record.currentStyle = "étoiles"
    themes.insert("Autre", _state(record))
    studio.set_styles(layer.id(), [layer.styleManager().currentStyle()])
    studio.check()
    found = {(loss.kind, loss.detail) for loss in studio.lost}
    assert found == {("theme-classes", "Moins"), ("theme-style", "Autre")}, found


def _state(record: Any) -> Any:
    state = QgsMapThemeCollection.MapThemeRecord()
    state.addLayerRecord(record)
    return state


def _tree_model(project: QgsProject) -> Any:
    model = QgsLayerTreeModel(project.layerTreeRoot())
    KEEP.append(model)
    return model


KEEP: list[Any] = []


def test_the_project_fills_the_profile_in() -> None:
    project, towns, lines = rich()
    studio = studio_of(project, [towns, lines], "Carte")
    draft = studio.draft
    config = content(draft, ON_MAP)
    assert config["data"]["attribution"] == "© Mairie"
    assert config["data"]["licence"] == "Licence Ouverte 2.0"
    fields = config["attributes"]["fields"]
    assert [f["label"] for f in fields] == ["Nom de la ville", "rang"], "attribut masqué absent"
    assert config["attributes"]["titleField"] == "properties.nom"
    assert fields[0]["display"]["surfaces"][0] == "tooltip" and fields[1]["primitive"] == "number"
    layers = content(draft, "config/core/layers.json")["layers"]
    assert [la["id"] for la in layers] == ["pistes", "villes_a_voir"], "ordre de QGIS"
    ui = content(draft, "config/core/ui.json")
    sections = {s["id"]: s for s in ui["layerManagerConfig"]["sections"]}
    assert sections[layers[0]["layerManagerId"]]["label"] == "Terrain / Réseau"
    assert sections[layers[0]["layerManagerId"]]["collapsedByDefault"] is True
    themes = content(draft, "config/core/themes.json")
    assert [t["label"] for t in themes["themes"]] == ["Carte", "Villes seules"]
    main, alone = themes["themes"]
    assert content(draft, "config/plugins/theme-selector.json") == {"enabled": True}
    assert [e["visible"] for e in main["layers"]] == [False, True], "case de la légende"
    stars = next(s.id for s in studio.linked(towns.id())[1].styles if s.name == "étoiles")
    assert alone["layers"] == [{"id": "villes_a_voir", "visible": True, "style": stars}]
    assert content(draft, "profile.json")["description"] == "Où aller."


def test_the_starting_view_is_that_of_the_project() -> None:
    project, towns, _ = rich()
    box = QgsRectangle(2.0, 48.0, 3.0, 49.0)
    crs = QgsCoordinateReferenceSystem("EPSG:4326")
    project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(box, crs))
    studio = studio_of(project, [towns], "Carte")
    assert content(studio.draft, "profile.json")["map"] == {"bounds": [[48, 2], [49, 3]]}
    towns.setTitle("x")
    studio.undo()
    assert not studio.draft.links and not content(studio.draft, "config/core/layers.json").get(
        "layers"
    )


def test_what_leaves_is_checked() -> None:
    """A path of this computer in the data is counted, one in a document blocks."""
    project = QgsProject()
    layer = cities(project)
    layer.dataProvider().changeAttributeValues({1: {2: "C:\\Users\\lea\\photo.jpg"}})
    dock = StudioDock(project)
    dock.studio.tick([layer.id()], True)
    with tempfile.TemporaryDirectory() as folder:
        done, error = export(dock.studio, Path(folder))
        assert error is None
        found = {(i.key, i.detail) for i in done.profile.validation.warnings}
        assert ("local-path-data", "1") in found, found
        held = layer.metadata()
        held.setRights(["D:\\donnees\\villes.shp"])
        layer.setMetadata(held)
        tab = dock.export_tab
        tab.folder.setFilePath(folder)
        tab.agrees = lambda _question: True
        tab.export()
        wait(tab.button.isEnabled)
        assert dock.tabs.currentWidget() is dock.validation_tab, "l'erreur est montrée"
    issues = dock.validation_tab.list
    issues.setCurrentItem(issues.topLevelItem(0))
    dock.validation_tab.go.click()
    assert dock.tabs.currentWidget() is dock.layers_tab
    assert dock.layers_tab.tree.currentItem().text(0) == layer.name(), "le constat mène à sa couche"
    dock.release()


def test_the_check_foresees_the_export() -> None:
    """Without writing the data, the same errors and no false one."""
    project = QgsProject()
    layer = cities(project)
    dock = StudioDock(project)
    dock.validation_tab.check()
    assert dock.validation_tab.list.topLevelItemCount() == 0
    dock.studio.tick([layer.id()], True)
    found = dock.studio.check()
    assert not found.errors, found.errors
    dock.validation_tab.check()
    assert dock.validation_tab.list.topLevelItemCount() == len(found.issues) > 0
    dock.studio.set_label("Autre")
    before = dock.validation_tab.summary.text()
    dock.validation_tab.check()
    assert dock.validation_tab.summary.text() != before, "constats périmés signalés"
    dock.release()


def test_an_export_replaces_only_what_the_user_agrees_to() -> None:
    project = QgsProject()
    studio = studio_of(project, [cities(project)], "Carte")
    dock_tab = _tab(studio)
    asked: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        dock_tab.folder.setFilePath(folder)
        for zipped, name in ((False, "carte"), (True, "carte.zip")):
            dock_tab.form.setCurrentIndex(int(zipped))
            target = Path(folder) / name
            _run(dock_tab)
            assert target.exists() and not asked
            stamp = target.stat().st_mtime_ns
            dock_tab.agrees = lambda question: bool(asked.append(question))
            _run(dock_tab)
            assert len(asked) == 1 and target.stat().st_mtime_ns == stamp, "refus respecté"
            dock_tab.agrees = lambda _question: True
            _run(dock_tab)
            assert target.stat().st_mtime_ns != stamp, dock_tab.report.text()
            asked.clear()
        with zipfile.ZipFile(Path(folder) / "carte.zip") as archive:
            names = archive.namelist()
            root = json.loads(archive.read("carte/profile.json"))
            assert "README.md" in names and f"carte/{root['bundleFile']}" in names
        assert (Path(folder) / "carte" / "README.md").exists()
        assert sorted(p.name for p in Path(folder).iterdir()) == ["carte", "carte.zip"]


def _tab(studio: Studio) -> Any:
    return ExportTab(studio)


def _run(tab: Any) -> None:
    tab.export()
    wait(tab.button.isEnabled)
