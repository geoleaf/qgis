# SPDX-License-Identifier: GPL-2.0-or-later
"""What goes out: data, styles, and the project left as it was."""

from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path

from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

from demo.build import DemoError, build
from geoleaf_studio.profile.spec import FLATGEOBUF
from geoleaf_studio.profile.validate import checker
from geoleaf_studio.reader.data import CancelledError
from geoleaf_studio.reader.layers import read_styles, style_links, style_names
from tests_qgis.support import cities, export, studio_of, wait

ORACLE = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "qml-oracle"
HEAVY = 120_000


def test_export() -> None:
    project = QgsProject()
    layer = cities(project)
    studio = studio_of(project, [layer], "Ma carte")
    project.setDirty(False)
    before = (layer.styleManager().currentStyle(), layer.renderer().type(), layer.subsetString())
    with tempfile.TemporaryDirectory() as folder:
        done, error = export(studio, Path(folder))
        assert error is None, getattr(error, "validation", error)
        target, layers = done.path, studio.specs
        data = json.loads(
            (target / "layers/villes_a_voir/data/villes_a_voir.geojson").read_text("utf-8")
        )
        folder_styles = target / "layers/villes_a_voir/styles"
        style = json.loads((folder_styles / f"{layers[0].styles[0].id}.json").read_text("utf-8"))
        assert target.name == "ma_carte" and [p.name for p in Path(folder).iterdir()] == [
            "ma_carte"
        ]
    assert [f["properties"]["nom"] for f in data["features"]] == ["Paris", "Lyon"], "filtre QGIS"
    assert done.profile.assets["layers/villes_a_voir/data/villes_a_voir.geojson"].summary == {
        "count": 2,
        "bbox": done.profile.assets["layers/villes_a_voir/data/villes_a_voir.geojson"].summary[
            "bbox"
        ],
        "geometryTypes": {"Point": 2},
        "fields": [
            {"name": "nom", "values": []},
            {"name": "rang", "values": []},
            {"name": "note", "values": []},
        ],
        "fieldsOmitted": 0,
        "dropped": 0,
    }
    lon, lat = data["features"][0]["geometry"]["coordinates"]
    assert abs(lon - 2.3458) < 1e-3 and abs(lat - 48.8562) < 1e-3, "reprojection"
    assert [r["when"]["value"] for r in style["styleRules"]] == [1, 2]
    assert style["styleRules"][0]["style"]["fillColor"] == "#c80000"
    assert style["styleRules"][0]["legend"]["label"] == "Rang 1"
    assert style["scaleConfig"] == {"minScale": 20000000, "maxScale": 1000}
    assert style["labelScale"] == {"minScale": 9000000, "maxScale": None}
    assert style["label"]["field"] == "nom" and style["label"]["font"]["sizePt"] == 11
    assert len(layers[0].styles) == 2
    assert "star" in {loss.detail for loss in layers[0].styles[1].lost}, "perte listée"
    after = (layer.styleManager().currentStyle(), layer.renderer().type(), layer.subsetString())
    assert before == after and not project.isDirty(), "projet modifié par l'export"


def test_reference_styles() -> None:
    """Every reference style reads into a file the schemas accept."""
    judge = checker("style")
    seen = 0
    for path in sorted(ORACLE.glob("*/*.qml")):
        for kind in ("Point", "LineString", "Polygon"):
            layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326", "x", "memory")
            if layer.loadNamedStyle(str(path))[1]:
                break
        else:
            raise AssertionError(f"style illisible : {path}")
        style = read_styles(layer, style_links(style_names(layer)))[0]
        refused = judge.check({"id": style.id, **style.content})
        assert not refused, f"{path} : {refused}"
        seen += 1
    assert seen == 15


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
        studio = studio_of(project, vectors, "Démo")
        _, error = export(studio, Path(folder))
        assert error is None, getattr(error, "validation", error)
        layers = studio.specs
        try:
            build(Path(folder) / "projet", online=False)
            raise AssertionError("un dossier occupé a été écrasé")
        except DemoError:
            pass
        project.clear()
    styles = {layer.id: layer.styles for layer in layers}
    assert [len(styles[i]) for i in ("communes", "routes", "lieux_d_interet")] == [5, 3, 5]
    areas = {style.label: style.content["style"] for style in styles["communes"]}
    for name in ("Population", "Dégradé (non repris)"):
        assert areas[name]["fillOpacity"] == 0.1, f"{name} : le fond de carte est caché"
    assert areas["Limites"]["fillOpacity"] == 0, "un style repris ne change pas"
    lost = {loss.kind for layer in layers for style in layer.styles for loss in style.lost}
    assert {"renderer", "extra-layers", "data-defined", "label-expression"} <= lost


def test_attributes_precision_and_flatgeobuf() -> None:
    project = QgsProject()
    layer = cities(project)
    studio = studio_of(project, [layer], "Carte")
    held = studio.linked(layer.id())[1]
    studio.relink(layer.id(), replace(held, fields=(), precision=2))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        done, error = export(studio, Path(folder))
        assert error is None, getattr(error, "validation", error)
        path = done.path / "layers/villes_a_voir/data/villes_a_voir.geojson"
        paris = json.loads(path.read_text("utf-8"))["features"][0]
        assert paris["properties"] == {"nom": "Paris", "rang": 1}, "attributs du style gardés"
        assert paris["geometry"]["coordinates"] == [2.35, 48.86], "précision"
        assert abs(studio.weight(layer.id()) - path.stat().st_size) < 300, "poids annoncé"
        studio.set_label("Tuiles")
        studio.relink(layer.id(), replace(held, format=FLATGEOBUF))
        done, error = export(studio, Path(folder))
        assert error is None, getattr(error, "validation", error)
        path = done.path / "layers/villes_a_voir/data/villes_a_voir.fgb"
        read = QgsVectorLayer(str(path), "relu", "ogr")
        assert read.featureCount() == 2 and read.crs().authid() == "EPSG:4326"
        config = done.profile.documents["layers/villes_a_voir/villes_a_voir_config.json"]
        assert config["plugin"] == "flatgeobuf", "greffon requis déclaré"
        del read


def _trees(project: QgsProject) -> QgsVectorLayer:
    layer = QgsVectorLayer("Point?crs=EPSG:2154&field=n:int&field=nom:string", "Arbres", "memory")
    rows = []
    for i in range(HEAVY):
        feature = QgsFeature(layer.fields())
        feature.setAttributes([i, f"arbre {i}"])
        feature.setGeometry(QgsGeometry.fromWkt(f"POINT({600000 + i % 400} {6800000 + i // 400})"))
        rows.append(feature)
    layer.dataProvider().addFeatures(rows)
    layer.updateExtents()
    project.addMapLayer(layer)
    return layer


def test_a_heavy_export_is_cancelled_without_a_trace_then_done() -> None:
    """M-5: nothing partial after a cancel, at whatever moment it comes."""
    project = QgsProject()
    studio = studio_of(project, [_trees(project)], "Lourd")
    with tempfile.TemporaryDirectory() as folder:
        for share in (0, 20, 60):
            out: list[object] = []
            task = studio.export(Path(folder), "essai", lambda *found, o=out: o.extend(found))
            wait(lambda t=task, s=share: t.progress() >= s)
            assert not out, "fini avant d'être annulé"
            studio.cancel()
            wait(lambda o=out: bool(o))
            assert out[0] is None and isinstance(out[1], CancelledError | None), out
            assert not list(Path(folder).iterdir()), "reste d'un export annulé"
        held = next(iter(studio.draft.links.values()))
        studio.relink(held.source, replace(held, format=FLATGEOBUF))
        config = "layers/arbres/arbres_config.json"
        assert studio.draft.files[config].base["data"]["limit"] == HEAVY, "GeoLeaf en couperait"
        studio.undo()
        done, error = export(studio, Path(folder))
        assert error is None and next(iter(done.profile.assets.values())).summary["count"] == HEAVY
        assert [p.name for p in Path(folder).iterdir()] == ["lourd"]
