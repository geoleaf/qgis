# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests that need QGIS, run without a window: `make test-qgis`. Exits 1 on the first failure."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsGeometry,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsRendererCategory,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QLocale
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QMainWindow, QPushButton

from demo.build import DemoError, build
from geoleaf_studio.output.folder import export_folder
from geoleaf_studio.plugin import GeoLeafStudio, StudioDock
from geoleaf_studio.reader.layers import read_profile

ORACLE = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "qml-oracle"


def cities(project: QgsProject) -> QgsVectorLayer:
    """Three points in Lambert 93: categorized and labelled in one style, starred in the other."""
    uri = "Point?crs=EPSG:2154&field=nom:string&field=rang:int"
    layer = QgsVectorLayer(uri, "Villes à voir", "memory")
    rows = [
        ("Paris", 1, 652000, 6862000),
        ("Lyon", 2, 842000, 6520000),
        ("Brest", 3, 146000, 6837000),
    ]
    for name, rank, x, y in rows:
        feature = QgsFeature(layer.fields())
        feature.setAttributes([name, rank])
        feature.setGeometry(QgsGeometry.fromWkt(f"POINT({x} {y})"))
        layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    colors = {1: "200,0,0,255", 2: "0,0,200,255"}
    symbols = {
        k: QgsMarkerSymbol.createSimple({"color": v, "size": "3", "outline_width": "0.2"})
        for k, v in colors.items()
    }
    categories = [QgsRendererCategory(k, s, f"Rang {k}") for k, s in symbols.items()]
    layer.setRenderer(QgsCategorizedSymbolRenderer("rang", categories))
    settings, text = QgsPalLayerSettings(), QgsTextFormat()
    settings.fieldName = "nom"
    text.setSize(11)
    settings.setFormat(text)
    settings.scaleVisibility, settings.minimumScale, settings.maximumScale = True, 9000000, 0
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    layer.setScaleBasedVisibility(True)
    layer.setMinimumScale(20000000)
    layer.setMaximumScale(1000)
    layer.styleManager().addStyleFromLayer("étoiles")
    layer.styleManager().setCurrentStyle("étoiles")
    layer.renderer().updateSymbols(QgsMarkerSymbol.createSimple({"name": "star"}))
    layer.styleManager().setCurrentStyle(layer.styleManager().styles()[0])
    layer.setSubsetString("rang < 3")
    project.addMapLayer(layer)
    return layer


def test_export() -> None:
    project = QgsProject()
    layer = cities(project)
    project.setDirty(False)
    before = (layer.styleManager().currentStyle(), layer.renderer().type(), layer.subsetString())
    with tempfile.TemporaryDirectory() as folder:
        target, spec = export_folder(
            Path(folder), lambda root: read_profile("Ma carte", [layer], project, root)
        )
        data = json.loads(
            (target / "layers/villes_a_voir/data/villes_a_voir.geojson").read_text("utf-8")
        )
        folder_styles = target / "layers/villes_a_voir/styles"
        style = json.loads(
            (folder_styles / f"{spec.layers[0].styles[0].id}.json").read_text("utf-8")
        )
        assert target.name == "ma_carte" and [p.name for p in Path(folder).iterdir()] == [
            "ma_carte"
        ]
    assert [f["properties"]["nom"] for f in data["features"]] == ["Paris", "Lyon"], "filtre QGIS"
    lon, lat = data["features"][0]["geometry"]["coordinates"]
    assert abs(lon - 2.3458) < 1e-3 and abs(lat - 48.8562) < 1e-3, "reprojection"
    assert [r["when"]["value"] for r in style["styleRules"]] == [1, 2]
    assert style["styleRules"][0]["style"]["fillColor"] == "#c80000"
    assert style["styleRules"][0]["legend"]["label"] == "Rang 1"
    assert style["scaleConfig"] == {"minScale": 20000000, "maxScale": 1000}
    assert style["labelScale"] == {"minScale": 9000000, "maxScale": None}
    assert style["label"]["field"] == "nom" and style["label"]["font"]["sizePt"] == 11
    assert len(spec.layers[0].styles) == 2
    assert "star" in {loss.detail for loss in spec.layers[0].styles[1].lost}, "perte listée"
    after = (layer.styleManager().currentStyle(), layer.renderer().type(), layer.subsetString())
    assert before == after and not project.isDirty(), "projet modifié par l'export"


def test_reference_styles() -> None:
    """Every reference style reads into a file the schemas accept."""
    from geoleaf_studio.profile.build import (  # noqa: PLC0415
        LayerSpec,
        ProfileSpec,
        StyleSpec,
        check,
        documents,
    )
    from geoleaf_studio.reader.style import read_style  # noqa: PLC0415

    seen = 0
    for path in sorted(ORACLE.glob("*/*.qml")):
        for kind in ("Point", "LineString", "Polygon"):
            layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", "x", "memory")
            if layer.loadNamedStyle(str(path))[1]:
                break
        else:
            raise AssertionError(f"style illisible : {path}")
        content, _ = read_style(layer)
        spec = LayerSpec("x", "x", "point", "x.geojson", (StyleSpec("s", "s", content),))
        refused = check(documents(ProfileSpec("p", "p", (0, 0, 1, 1), (spec,))))
        assert not refused, f"{path} : {refused}"
        seen += 1
    assert seen == 15


class FakeIface:
    """What the plugin asks of QGIS, on a bare window: counts what is added and removed."""

    def __init__(self) -> None:
        self.window = QMainWindow()
        self.actions: list[object] = []

    def mainWindow(self) -> QMainWindow:
        return self.window

    def addPluginToWebMenu(self, _: str, action: object) -> None:
        self.actions.append(action)

    def removePluginWebMenu(self, _: str, action: object) -> None:
        self.actions.remove(action)

    def addDockWidget(self, area: object, dock: object) -> None:
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock: object) -> None:
        self.window.removeDockWidget(dock)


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
        plugin.dock.export()
        assert plugin.dock.report.text() == "Choisir un dossier de destination."
        with tempfile.TemporaryDirectory() as folder:
            plugin.dock.folder.setFilePath(folder)
            plugin.dock.export()
        assert plugin.dock.report.text() == "Aucune couche cochée."
        plugin.unload()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not iface.actions and not iface.window.findChildren(StudioDock)
        assert not iface.window.findChildren(QAction), "action restée"
        said = QCoreApplication.translate("StudioDock", "Export the profile")
        assert said == "Export the profile", "traducteur resté"


def test_demo_project() -> None:
    """The demo project builds without network, and all its filled layers export together."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        project = build(Path(folder) / "projet", online=False, trees=50)
        vectors = [
            layer
            for layer in project.layerTreeRoot().layerOrder()
            if isinstance(layer, QgsVectorLayer) and layer.isSpatial()
        ]
        assert len(vectors) == 10 and all(layer.isValid() for layer in vectors)
        assert len(project.mapThemeCollection().mapThemes()) == 5
        _, spec = export_folder(
            Path(folder), lambda root: read_profile("Démo", vectors, project, root)
        )
        try:
            build(Path(folder) / "projet", online=False)
            raise AssertionError("un dossier occupé a été écrasé")
        except DemoError:
            pass
        project.clear()
    styles = {layer.id: layer.styles for layer in spec.layers}
    assert [len(styles[i]) for i in ("communes", "routes", "lieux_d_interet")] == [5, 3, 5]
    areas = {style.label: style.content["style"] for style in styles["communes"]}
    for name in ("Population", "Dégradé (non repris)"):
        assert areas[name]["fillOpacity"] == 0.1, f"{name} : le fond de carte est caché"
    assert areas["Limites"]["fillOpacity"] == 0, "un style repris ne change pas"
    lost = {loss.kind for layer in spec.layers for style in layer.styles for loss in style.lost}
    assert {"renderer", "extra-layers", "data-defined", "label-expression"} <= lost


if __name__ == "__main__":
    app = QgsApplication([], True)
    app.initQgis()
    try:
        for test in (test_export, test_reference_styles, test_life_cycle, test_demo_project):
            test()
            print("ok", test.__name__)
    except Exception as error:
        import traceback

        traceback.print_exc(file=sys.stdout)
        print("ÉCHEC", error)
        sys.exit(1)
