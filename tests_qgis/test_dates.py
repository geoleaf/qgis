# SPDX-License-Identifier: GPL-2.0-or-later
"""The temporal settings of QGIS as the dates of a layer; what has no like is told."""

from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from qgis.core import (
    Qgis,
    QgsDateTimeRange,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime

from geoleaf_studio.profile.draft import content
from geoleaf_studio.profile.paths import layer_config_path
from geoleaf_studio.profile.spec import FLATGEOBUF
from geoleaf_studio.reader.dates import dates_of, dates_of_image
from geoleaf_studio.reader.services import basemap_entry, image_config
from tests_qgis.support import export, studio_of

MODE = Qgis.VectorTemporalMode
LIMIT = Qgis.VectorTemporalLimitMode
ROWS = [
    (QDate(2020, 1, 2), QDateTime(QDate(2020, 1, 2), QTime(3, 4, 5)), QDate(2020, 3, 1), "02/01"),
    (QDate(2021, 5, 6), QDateTime(QDate(2021, 5, 6), QTime(0, 0)), None, "06/05"),
]


def _works(undated: bool = False) -> QgsVectorLayer:
    uri = "Point?crs=EPSG:4326&field=le:date&field=a:datetime&field=fin:date&field=texte:string"
    layer = QgsVectorLayer(uri, "Chantiers", "memory")
    for rank, row in enumerate([*ROWS, *([(None, None, None, "")] if undated else [])]):
        feature = QgsFeature(layer.fields())
        feature.setAttributes(list(row))
        feature.setGeometry(QgsGeometry.fromWkt(f"POINT({rank} 45)"))
        layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    return layer


def _dated(mode: Any, start: str = "", end: str = "", undated: bool = False) -> QgsVectorLayer:
    layer = _works(undated)
    given = layer.temporalProperties()
    given.setIsActive(True)
    given.setMode(mode)
    given.setStartField(start)
    given.setEndField(end)
    return layer


def _said(layer: QgsVectorLayer) -> tuple[Any, list[tuple[str, str]]]:
    dates, lost = dates_of(layer)
    return dates, [(x.kind, x.detail) for x in lost]


def _day(text: str, hour: int = 0) -> QDateTime:
    return QDateTime(QDate.fromString(text, "yyyy-MM-dd"), QTime(hour, 0))


def test_a_date_per_feature_is_taken_with_its_accumulation() -> None:
    assert _said(_works()) == (None, []), "sans dates dans QGIS, rien"
    layer = _dated(MODE.FeatureDateTimeInstantFromField, "le")
    assert _said(layer) == ({"field": "le"}, [])
    layer.temporalProperties().setFixedDuration(3)
    assert _said(layer) == ({"field": "le"}, [("dates-duration", "")])
    layer.temporalProperties().setAccumulateFeatures(True)
    assert _said(layer) == ({"field": "le", "cumulative": True}, []), "la durée ne joue plus"


def test_a_start_and_an_end_are_taken() -> None:
    layer = _dated(MODE.FeatureDateTimeStartAndEndFromFields, "le", "fin")
    layer.temporalProperties().setAccumulateFeatures(True)  # QGIS does not read it here
    assert _said(layer) == ({"start": "le", "end": "fin"}, [("dates-last-day", "fin")])
    layer.temporalProperties().setLimitMode(LIMIT.IncludeBeginIncludeEnd)
    assert _said(layer) == ({"start": "le", "end": "fin"}, [])
    layer.temporalProperties().setEndField("")
    assert _said(layer) == ({"field": "le", "cumulative": True}, []), "sans fin, elle reste"


def test_what_has_no_like_is_told() -> None:
    for mode in (
        MODE.FeatureDateTimeStartAndDurationFromFields,
        MODE.FeatureDateTimeStartAndEndFromExpressions,
        MODE.RedrawLayerOnly,
    ):
        assert _said(_dated(mode, "le")) == (None, [("dates-mode", "")])
    instant, span = MODE.FeatureDateTimeInstantFromField, MODE.FeatureDateTimeStartAndEndFromFields
    assert _said(_dated(instant, "texte")) == (None, [("dates-field", "texte")])
    assert _said(_dated(instant, "parti")) == (None, [("dates-field", "parti")])
    assert _said(_dated(span, "", "fin")) == (None, [("dates-field", "")])
    undated = _said(_dated(instant, "le", undated=True))
    assert undated == ({"field": "le"}, [("dates-missing", "le")])


def test_a_period_is_that_of_the_whole_layer() -> None:
    layer = _dated(MODE.FixedTemporalRange)

    def said(*bounds: Any) -> Any:
        layer.temporalProperties().setFixedTemporalRange(QgsDateTimeRange(*bounds))
        return _said(layer)

    first, last = _day("2020-01-01"), _day("2021-01-01")
    assert said(first, last) == ({"from": "2020-01-01", "to": "2021-01-01"}, [])
    assert said(first, last, True, False) == ({"from": "2020-01-01", "to": "2020-12-31"}, [])
    hours = {"from": "2020-01-01T06:00:00", "to": "2020-01-01T09:00:00"}
    assert said(_day("2020-01-01", 6), _day("2020-01-01", 9)) == (hours, [])
    assert said(first, QDateTime()) == ({"from": "2020-01-01", "cumulative": True}, [])
    assert said(QDateTime(), last) == (None, [("dates-period", "")])
    assert said(QDateTime(), QDateTime()) == (None, []), "sans borne, toujours visible"


def test_an_image_takes_a_period_and_a_basemap_none() -> None:
    uri = "type=xyz&zmin=0&zmax=19&url=https://cartes.example.org/{z}/{x}/{y}.png"
    layer = QgsRasterLayer(uri, "Ortho", "wms")
    given = layer.temporalProperties()
    given.setIsActive(True)
    given.setMode(Qgis.RasterTemporalMode.FixedTemporalRange)
    given.setFixedTemporalRange(QgsDateTimeRange(_day("1950-01-01"), _day("1965-12-31")))
    assert image_config(layer)[0]["time"] == {"from": "1950-01-01", "to": "1965-12-31"}
    assert "basemap-dates" in [x.kind for x in basemap_entry("ortho", layer)[1]]
    given.setMode(Qgis.RasterTemporalMode.TemporalRangeFromDataProvider)
    assert [x.kind for x in dates_of_image(layer)[1]] == ["dates-image"]
    given.setIsActive(False)
    assert "time" not in image_config(layer)[0]


def test_a_dated_layer_goes_out_valid_with_its_dates_whatever_is_ticked() -> None:
    project = QgsProject()
    layer = _dated(MODE.FeatureDateTimeInstantFromField, "le")
    project.addMapLayer(layer)
    studio = studio_of(project, [layer], "Dates")
    name, link = studio.linked(layer.id())
    studio.relink(layer.id(), replace(link, fields=("texte",)))
    assert content(studio.draft, layer_config_path(name))["time"] == {"field": "le"}
    with tempfile.TemporaryDirectory() as folder:
        result, failed = export(studio, Path(folder))
        assert failed is None and result is not None, failed
        root = Path(folder) / "dates"
        data = json.loads((root / f"layers/{name}/data/{name}.geojson").read_text("utf-8"))
        assert [f["properties"]["le"] for f in data["features"]] == ["2020-01-02", "2021-05-06"]
        assert "a" not in data["features"][0]["properties"], "les autres restent décochés"
        assert "timeline" in (root / "README.md").read_text("utf-8")
        studio.relink(layer.id(), replace(link, format=FLATGEOBUF))
        export(studio, Path(folder))
        written = (root / f"layers/{name}/data/{name}.fgb").read_bytes()
        assert b"2020-01-02" in written and b"2020-01-02T00:00:00" not in written
    layer.temporalProperties().setIsActive(False)
    studio.relink(layer.id(), link)
    assert "time" not in content(studio.draft, layer_config_path(name)), "QGIS n'en a plus"
