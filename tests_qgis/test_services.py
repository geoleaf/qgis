# SPDX-License-Identifier: GPL-2.0-or-later
"""Served layers: which address goes out, which one never does, what the services answer."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from qgis.core import (
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QPainter

from geoleaf_studio.profile.draft import content
from geoleaf_studio.profile.paths import BASEMAPS_FILE, THEMES_FILE, layer_config_path
from geoleaf_studio.profile.spec import BASEMAP, GEOJSON, IMAGE, SERVED
from geoleaf_studio.reader.net import ask
from geoleaf_studio.reader.services import RefusedError, picture_of, why_refused
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.studio import Studio
from tests_qgis.service import service
from tests_qgis.support import cities, export, studio_of

HOST = "https://cartes.example.org"
CREDIT = "© Essai"


def tiles(url: str, more: str = "", name: str = "Fond") -> QgsRasterLayer:
    uri = f"type=xyz&zmin=0&zmax=19&url={quote(url, safe='')}{more}"
    layer = QgsRasterLayer(uri, name, "wms")
    layer.serverProperties().setAttribution(CREDIT)
    return layer


def wms(root: str, name: str = "Sols", crs: str = "EPSG:3857") -> QgsRasterLayer:
    uri = f"crs={crs}&dpiMode=7&format=image/png&styles&layers=sols&url={root}/wms"
    layer = QgsRasterLayer(uri, name, "wms")
    layer.serverProperties().setAttribution(CREDIT)
    return layer


def wfs(root: str) -> QgsVectorLayer:
    uri = f"srsname='EPSG:4326' typename='t:villes' url='{root}/wfs' version='2.0.0'"
    layer = QgsVectorLayer(uri, "Villes servies", "WFS")
    layer.serverProperties().setAttribution(CREDIT)
    assert layer.isValid(), layer.error().message()
    return layer


def _added(*layers: Any) -> QgsProject:
    project = QgsProject()
    for layer in layers:
        project.addMapLayer(layer)
    return project


def _why(uri: str) -> str:
    """Why a source is refused, whether or not QGIS could open it."""
    layer = QgsRasterLayer(uri, "x", "wms")
    try:
        picture_of(layer)
    except RefusedError as refused:
        assert "secret" not in str(refused).lower()
        return refused.why
    return ""


def test_an_address_is_refused_for_what_it_carries() -> None:
    def xyz(url: str, more: str = "") -> str:
        return f"type=xyz&zmin=0&zmax=19&url={quote(url, safe='')}{more}"

    good = f"{HOST}/{{z}}/{{x}}/{{y}}.png"
    assert _why(xyz(good)) == ""
    assert _why(xyz(f"{good}?apikey=essai")) == "key"
    named = good.replace("https://", "https://moi:essai@")  # pragma: allowlist secret
    assert _why(xyz(named)) == "credentials"
    assert _why(xyz(good, "&username=moi&password=essai")) == "credentials"
    assert _why(xyz(good, "&authcfg=abc1234")) == "credentials"
    assert _why(xyz(good, "&http-header:Authorization=essai")) == "credentials"
    assert _why(xyz(good.replace("https", "http"))) == "http"
    assert _why(xyz(f"{HOST}/{{q}}.png")) == "grid"
    look = "format=image/png&layers=a&styles="
    grid = f"{look}&tileMatrixSet=LAMB93&crs=EPSG:2154&url={HOST}/wmts"
    assert _why(grid) == "grid"
    assert _why(f"{look}&crs=EPSG:3857&url={HOST}/wms?map%3D/a.map") == "query"
    assert _why(f"{look}&crs=EPSG:3857&url={HOST}/wms?map%3D/a.map%26token%3Dessai") == "key"


def test_the_source_of_each_kind_is_written_as_geoleaf_reads_it() -> None:
    south = picture_of(tiles(f"{HOST}/{{z}}/{{x}}/{{-y}}.png"))
    assert south.raster == {
        "kind": "xyz",
        "url": f"{HOST}/{{z}}/{{x}}/{{y}}.png",
        "scheme": "tms",
        "maxZoom": 19,
    }
    query = quote("?SERVICE=WMTS&REQUEST=GetCapabilities")
    uri = (
        "crs=EPSG:3857&format=image/jpeg&layers=photos&styles=nuit&tileMatrixSet=PM"
        f"&url={HOST}/wmts{query}"
    )
    found = picture_of(QgsRasterLayer(uri, "x", "wms"))
    assert found.raster == {
        "kind": "wmts",
        "getCapabilitiesUrl": f"{HOST}/wmts?SERVICE=WMTS&REQUEST=GetCapabilities",
        "layer": "photos",
        "tileMatrixSet": "PM",
        "format": "image/jpeg",
    }
    assert [(loss.kind, loss.detail) for loss in found.lost] == [("service-style", "nuit")]
    uri = f"crs=EPSG:4326&format=image/jpeg&layers=a&layers=b&styles=&styles=x&url={HOST}/wms"
    found = picture_of(QgsRasterLayer(uri, "x", "wms"))
    assert found.raster["layers"] == "a,b" and found.raster["styles"] == ",x"
    assert found.raster["transparent"] is False
    assert [loss.kind for loss in found.lost] == ["service-crs"]


def test_a_basemap_and_an_image_go_out_and_can_be_swapped() -> None:
    with service() as (root, _):
        base = tiles(f"{root}/open/{{z}}/{{x}}/{{y}}.png")
        soils = wms(f"{root}/open")
        soils.setOpacity(0.5)
        soils.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply)
        project = _added(base)
        points = cities(project)
        project.addMapLayer(soils)
        studio = studio_of(project, [base, soils, points], "Fonds")
        links = studio.draft.links
        assert (links["fond"].format, links["sols"].format) == (BASEMAP, IMAGE)
        held = content(studio.draft, BASEMAPS_FILE)["basemaps"]
        assert list(held) == ["fond"], "les fonds d'attente laissent la place"
        assert held["fond"]["defaultBasemap"] and held["fond"]["attribution"] == CREDIT
        raster = content(studio.draft, layer_config_path("sols"))["data"]["raster"]
        assert (raster["opacity"], raster["blend"], raster["legendUrl"]) == (
            0.5,
            "multiply",
            "auto",
        )
        theme = content(studio.draft, THEMES_FILE)["themes"][0]["layers"]
        assert {"id": "sols", "visible": True} in theme
        assert "fond" not in {entry["id"] for entry in theme}
        with tempfile.TemporaryDirectory() as folder:
            result, error = export(studio, Path(folder))
            assert error is None and not result.profile.validation.errors, error
        link = links["fond"]
        studio.relink(base.id(), type(link)(base.id(), (), format=IMAGE))
        assert layer_config_path("fond") in studio.draft.files
        assert "fond" not in content(studio.draft, BASEMAPS_FILE)["basemaps"]
        studio.relink(base.id(), link)
        assert layer_config_path("fond") not in studio.draft.files
        studio.tick([base.id()], False)
        assert "fond" not in content(studio.draft, BASEMAPS_FILE)["basemaps"]


def test_features_stay_at_their_service_when_it_serves_a_browser() -> None:
    with service() as (root, _):
        served, closed, partial = (wfs(f"{root}/{kind}") for kind in ("open", "closed", "partial"))
        swapped, vague = wfs(f"{root}/swapped"), wfs(f"{root}/vague")
        direct = QgsVectorLayer(f"{root}/open/v.geojson", "Directes", "ogr")
        filtered = wfs(f"{root}/open")
        filtered.setSubsetString("SELECT * FROM villes WHERE nom = 'Lyon'")
        project = _added(served, closed, partial, swapped, direct, filtered, vague)
        probe = Studio(project).probe
        assert probe.copied_because(served) == ""
        assert probe.copied_because(direct) == ""
        assert probe.copied_because(vague) == ""
        assert probe.copied_because(closed) == "cors"
        assert probe.copied_because(partial) == "partial"
        assert probe.copied_because(filtered) == "changed"
        assert probe.copied_because(swapped) == "misplaced"


def test_a_served_layer_is_written_by_its_address_and_a_closed_one_copied() -> None:
    with service() as (root, _), tempfile.TemporaryDirectory() as folder:
        served, closed = wfs(f"{root}/open"), wfs(f"{root}/closed")
        for layer in (served, closed):
            layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "star"}))
        project = _added(served, closed)
        studio = studio_of(project, [served, closed], "Servies")
        lost = [
            {k.kind for losses in studio.losses(la.id()).values() for k in losses}
            for la in (served, closed)
        ]
        assert "icons-served" in lost[0] and "icons-served" not in lost[1]
        forms = [link.format for link in studio.draft.links.values()]
        assert forms == [SERVED, GEOJSON]
        result, error = export(studio, Path(folder))
        assert error is None, error
        data = content(studio.draft, layer_config_path("villes_servies"))["data"]
        assert data["dataUrl"].startswith(f"{root}/open/wfs?SERVICE=WFS")
        assert "outputformat=application/json" in data["dataUrl"].lower()
        assert len([p for p in result.profile.assets if p.endswith(".geojson")]) == 1
        assert studio.copied_because(served.id()) == ""
        settings = QgsPalLayerSettings()
        settings.fieldName, settings.isExpression = "upper(nom)", True
        served.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        served.setLabelsEnabled(True)
        assert studio.copied_because(served.id()) == "style"
        result, error = export(studio, Path(folder))
        assert error is None, error
        assert len([p for p in result.profile.assets if p.endswith(".geojson")]) == 2


def test_a_service_closed_or_silent_is_told_once_per_layer() -> None:
    with service() as (root, seen):
        path = "{z}/{x}/{y}.png"
        layers = [tiles(f"{root}/{kind}/{path}", name=kind) for kind in ("open", "closed", "empty")]
        studio = studio_of(_added(*layers), layers, "Services")
        found = {i.detail: i.key for i in studio.check().warnings if i.key != "http"}
        assert found == {"closed": "cors", "empty": "service-silent"}
        asked = len(seen)
        studio.check()
        assert len(seen) == asked + 2, "ce qui répond bien n'est pas redemandé"


def test_a_slow_service_does_not_hold_the_window() -> None:
    assert not ask({"a": "http://192.0.2.1/x"}, patience=300)["a"].ok
    assert not ask({"a": "http://127.0.0.1:9/x"})["a"].ok


def test_a_password_of_any_name_keeps_a_layer_here() -> None:
    for name in ("pass", "mdp", "api-cle"):
        assert why_refused(tiles(f"{HOST}/{{z}}/{{x}}/{{y}}.png?{name}=FACTICE")) == "key"


def test_a_keyed_layer_shows_greyed_and_its_key_goes_nowhere() -> None:
    key = "CLE-FACTICE"
    keyed = tiles(f"{HOST}/{{z}}/{{x}}/{{y}}.png?apikey={key}", name="À clé")
    assert why_refused(keyed) == "key"
    project = _added(keyed)
    points = cities(project)
    dock = StudioDock(project)
    dock.show()
    found = dock.layers_tab.tree.findItems("À clé", Qt.MatchFlag.MatchRecursive)
    row = found[0]
    assert row.isDisabled() and key not in row.toolTip(0) and row.toolTip(0)
    dock.studio.tick([keyed.id(), points.id()], True)
    assert list(dock.studio.draft.links) == ["villes_a_voir"]
    with tempfile.TemporaryDirectory() as folder:
        result, error = export(dock.studio, Path(folder))
        assert error is None, error
        written = [p.read_bytes() for p in result.path.rglob("*") if p.is_file()]
    assert written and not any(key.encode() in data for data in written)
    saved = project.readEntry("GeoLeafStudio", "/draft")[0]
    assert saved and key not in saved
    dock.release()


def test_a_raster_file_is_refused_with_its_reason() -> None:
    assert "gdal" in QgsProviderRegistry.instance().providerList()
    layer = QgsRasterLayer("Z:/absent.tif", "Relief", "gdal")
    assert why_refused(layer) == "invalid"
