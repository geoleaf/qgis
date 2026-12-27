# SPDX-License-Identifier: GPL-2.0-or-later
"""Styles: every feature gets the class QGIS draws and the text QGIS writes, and what does not go
through is listed."""

from __future__ import annotations

import json
import tempfile
from functools import cache
from pathlib import Path
from typing import Any

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsClassificationRange,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsFeatureRenderer,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsMapRendererSequentialJob,
    QgsMapSettings,
    QgsMapToPixel,
    QgsPalLabeling,
    QgsPalLayerSettings,
    QgsProject,
    QgsRenderContext,
    QgsRendererCategory,
    QgsRendererRange,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QPainter

from demo.build import build
from geoleaf_studio.profile.spec import LayerLink
from geoleaf_studio.reader.data import Going, prepare, write
from geoleaf_studio.reader.layers import read_styles, stand_in, style_links, style_names
from geoleaf_studio.reader.symbols import look_of
from tests_qgis.support import disc, image

SHOWN = ("fillColor", "fillOpacity", "color", "opacity", "weight", "radius", "dashArray")
KEEP: list[Any] = []  # folders and projects that must outlive the tests that read them


@cache
def demo() -> list[QgsVectorLayer]:
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    project = build(Path(folder.name) / "projet", online=False, trees=50)
    KEEP.extend([folder, project])
    return [
        layer
        for layer in project.layerTreeRoot().layerOrder()
        if isinstance(layer, QgsVectorLayer) and layer.isSpatial()
    ]


def points(rows: list[list[Any]], fields: str) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Point?crs=EPSG:4326&{fields}", "Essai", "memory")
    for i, row in enumerate(rows):
        feature = QgsFeature(layer.fields())
        feature.setAttributes(row)
        feature.setGeometry(QgsGeometry.fromWkt(f"POINT({i} {i % 7})"))
        assert layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    return layer


def matches(when: dict[str, Any], values: dict[str, Any]) -> bool:
    """A condition as GeoLeaf hands it to MapLibre: strict on types, a null compares to nothing."""
    held, value = values.get(when["field"]), when["value"]

    def equal(a: Any, b: Any) -> bool:
        return a == b and isinstance(a, bool) == isinstance(b, bool) and (a is None) == (b is None)

    match when["operator"]:
        case "==":
            return equal(held, value)
        case "!=":
            return not equal(held, value)
        case "in":
            return any(equal(held, v) for v in value)
        case "notIn":
            return not any(equal(held, v) for v in value)
        case "between":
            assert isinstance(held, int | float), "MapLibre peindrait l'entité en noir"
            return value[0] <= held <= value[1]
    raise AssertionError(when)


def drawn(style: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """The flat style GeoLeaf gives a feature: the first rule that matches, over the default."""
    for rule in style.get("styleRules", []):
        if matches(rule["when"], values):
            return {**style["style"], **rule["style"]}
    return dict(style["style"])


def written(layer: QgsVectorLayer, link: LayerLink) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory() as folder:
        read = read_styles(layer, link.styles)
        computed = tuple(c for _, reading in read for c in reading.computed)
        job = prepare(layer, Going("essai", link, computed), QgsProject())
        asset = write(job, Path(folder), lambda _done: True)
        found = json.loads((Path(folder) / asset.path).read_text("utf-8"))["features"]
    return [f["properties"] for f in found]


def world(layer: QgsVectorLayer) -> QgsRenderContext:
    context = QgsRenderContext()
    scopes = QgsExpressionContextUtils.globalProjectLayerScopes(layer)
    context.expressionContext().appendScopes(scopes)
    context.expressionContext().setFields(layer.fields())
    return context


def painted(layer: QgsVectorLayer, content: Any, renderer: Any, rows: Any) -> int:
    """Rules: QGIS paints each feature alone, and the colour on top is that of its class."""
    context = world(layer)
    for feature, values in zip(layer.getFeatures(), rows, strict=True):
        seen = image(40)
        painter = QPainter(seen)
        box = feature.geometry().boundingBox()
        box.grow(max(box.width(), box.height(), 0.01) / 4)
        context.setPainter(painter)
        context.setScaleFactor(96 / 25.4)
        context.setMapToPixel(
            QgsMapToPixel(
                max(box.width(), box.height()) / 40, box.center().x(), box.center().y(), 40, 40, 0
            )
        )
        context.expressionContext().setFeature(feature)
        renderer.startRender(context, layer.fields())
        renderer.renderFeature(feature, context)
        renderer.stopRender(context)
        painter.end()
        colors = {seen.pixelColor(x, y).name() for x in range(40) for y in range(40)}
        got = drawn(content, values)
        place = f"{layer.name()} / {feature.attributes()} : {got} {colors}"
        if len(colors) == 1:
            assert got["fillOpacity"] == got["opacity"] == 0, place
        elif "radius" in got:
            assert seen.pixelColor(20, 20).name() == got["fillColor"], place
        else:
            assert got["color"] in colors, place
    return len(rows)


def compare(layer: QgsVectorLayer) -> int:
    """Checks each feature of each style against the symbol QGIS picks; returns their number."""
    link = LayerLink(layer.id(), style_links(style_names(layer)))
    rows, count = written(layer, link), 0
    for held, reading in read_styles(layer, link.styles):
        if any(loss.kind == "renderer" for loss in reading.lost):
            continue
        source = stand_in(layer, held.name)
        lines = source.geometryType() == Qgis.GeometryType.Line
        shown = [k for k in SHOWN if not (lines and k == "fillOpacity")]
        renderer, context = source.renderer().clone(), world(layer)
        if renderer.type() == "RuleRenderer":
            count += painted(layer, reading.content, renderer, rows)
            continue
        renderer.startRender(context, layer.fields())
        for feature, values in zip(layer.getFeatures(), rows, strict=True):
            context.expressionContext().setFeature(feature)
            symbols = renderer.originalSymbolsForFeature(feature, context)
            got = drawn(reading.content, values)
            place = f"{layer.name()} / {held.name} / {feature.attributes()}"
            if not symbols:
                assert got["fillOpacity"] == got["opacity"] == 0, f"{place} : non dessiné par QGIS"
                assert not got.get("radius"), place
            else:
                want = look_of(symbols[-1], source.opacity()).style
                got, want = ({"opacity": 0, **s} if not s.get("weight") else s for s in (got, want))
                pair = [{k: found.get(k) for k in shown} for found in (got, want)]
                assert pair[0] == pair[1], f"{place} : {pair}"
            count += 1
        renderer.stopRender(context)
    return count


def test_every_feature_of_the_demo_is_drawn_as_qgis_draws_it() -> None:
    assert sum(map(compare, demo())) > 1000


def _ranges(field: str, bounds: list[tuple[float, float, str, bool]]) -> QgsGraduatedSymbolRenderer:
    return QgsGraduatedSymbolRenderer(
        field,
        [
            QgsRendererRange(QgsClassificationRange(f"{a}", a, b), disc(c), on)
            for a, b, c, on in bounds
        ],
    )


def _awkward() -> list[QgsFeatureRenderer]:
    red, green, blue, grey = "#ff0000", "#00ff00", "#0000ff", "#888888"
    category = QgsRendererCategory
    cases = [
        [category("A", disc(red), "A"), category("", disc(blue), "autres")],
        [category("A", disc(red), "A"), category(None, disc(blue), "nul")],
        [
            category("A", disc(red), "1"),
            category("A", disc(green), "2"),
            category("B", disc(grey), "B", False),
            category("", disc(blue), "autres"),
        ],
        [category(["A", "B"], disc(red), "AB")],
        [category(["A", ""], disc(red), "A et autres"), category("B", disc(green), "B")],
        [category("", disc(blue), "autres")],
        [category("A", disc(red), "A"), category("", disc(blue), "autres", False)],
    ]
    renderers = [QgsCategorizedSymbolRenderer("nom", c) for c in cases]
    renderers += [QgsCategorizedSymbolRenderer('lower("nom")', c) for c in cases]
    numbers = [category("1", disc(red), "un"), category(2, disc(green), "deux")]
    halves = [category(1.5, disc(red), "a"), category("6", disc(green), "b")]
    renderers += [
        QgsCategorizedSymbolRenderer("rang", numbers),
        QgsCategorizedSymbolRenderer('"rang"', [*numbers, category("x", disc(grey), "x")]),
        QgsCategorizedSymbolRenderer("part", halves),
        _ranges("part", [(3, 6, red, True), (0, 3, green, True), (6, 9, blue, True)]),
        _ranges("part", [(0, 3, green, True), (3, 6, red, False), (6, 9, blue, True)]),
        _ranges('"part" * 2', [(0, 6, green, True), (6, 20, blue, True)]),
        _ranges("nom", [(0, 6, green, True)]),
        _ranges("part", [(float("-inf"), 3, green, True), (3, float("inf"), red, True)]),
    ]
    return [*renderers, _nested(), *_others()]


def _others() -> list[QgsRuleBasedRenderer]:
    """Rules switched off, alone or above others, beside one or two ELSE."""
    make, out = QgsRuleBasedRenderer.Rule, []
    for elses, child in ((1, False), (2, False), (2, True), (0, True)):
        root = make(None)
        off = make(disc("#00ff00"), 0, 0, '"rang" < 3', "Éteinte")
        if child:
            off.appendChild(make(disc("#ff0000"), 0, 0, '"rang" = 0', "Dessous"))
        off.setActive(False)
        root.appendChild(off)
        for color in ("#0000ff", "#888888")[:elses]:
            root.appendChild(make(disc(color), 0, 0, "ELSE", color))
        root.appendChild(make(disc("#123456"), 0, 0, 'to_string("rang" - 4)', "Texte « 0 »"))
        out.append(QgsRuleBasedRenderer(root))
    return out


def _nested() -> QgsRuleBasedRenderer:
    red, green, blue, grey = "#ff0000", "#00ff00", "#0000ff", "#888888"
    root = QgsRuleBasedRenderer.Rule(None)
    parent = QgsRuleBasedRenderer.Rule(disc(grey), 0, 0, '"rang" > 1', "Parent")
    parent.appendChild(QgsRuleBasedRenderer.Rule(disc(red), 0, 0, '"rang" > 3', "Enfant"))
    root.appendChild(parent)
    off = QgsRuleBasedRenderer.Rule(disc(green), 0, 0, '"rang" = 0', "Éteinte")
    off.setActive(False)
    root.appendChild(off)
    root.appendChild(QgsRuleBasedRenderer.Rule(disc(blue), 0, 0, "ELSE", "Sinon"))
    return QgsRuleBasedRenderer(root)


def test_corner_cases_of_the_classes() -> None:
    """Nulls, doubled values, lists, classes switched off, bounds shared, texts and numbers."""
    names = ["A", "B", None, "", "a", "C", "5"]
    layer = points(
        [[n, i, i * 1.5 if i % 3 else None] for i, n in enumerate(names)],
        "field=nom:string&field=rang:int&field=part:double",
    )
    for i, renderer in enumerate(_awkward()):
        layer.setRenderer(renderer)
        try:
            assert compare(layer) == len(names)
        except AssertionError as error:
            raise AssertionError(f"cas {i} : {error}") from error


def labelled(layer: QgsVectorLayer) -> dict[int, str]:
    """The texts QGIS writes on the map, by feature."""
    settings = QgsMapSettings()
    settings.setLayers([layer])
    settings.setOutputSize(QSize(3000, 3000))
    settings.setDestinationCrs(layer.crs())
    settings.setExtent(layer.extent().buffered(2))
    context = settings.expressionContext()
    context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    settings.setExpressionContext(context)
    job = QgsMapRendererSequentialJob(settings)
    job.start()
    job.waitForFinished()
    return {p.featureId: p.labelText for p in job.takeLabelingResults().allLabels()}


def _labelings() -> list[Any]:
    """Simple labels, then rules: one that is off, one that writes nothing, and the ELSE."""

    def settings(field: str, **more: Any) -> QgsPalLayerSettings:
        out = QgsPalLayerSettings()
        out.fieldName, out.isExpression = field, field not in ("nom", "part", "jour")
        for key, value in more.items():
            setattr(out, key, value)
        return out

    cases: list[Any] = [
        settings("nom"),
        settings("part"),
        settings("jour"),
        settings('"part" * 2'),
        settings('"nom" || \' — \' || "part"'),
        settings("part", formatNumbers=True, decimals=1, plusSign=True),
        settings("nom", wrapChar=";"),
        settings("nom", autoWrapLength=12),
        settings("array(1, 2)"),
        settings("concat(\"nom\", '\\n', $id)"),
        settings("format_date(\"jour\", 'dd/MM')"),
    ]
    root = QgsRuleBasedLabeling.Rule(None)
    root.appendChild(QgsRuleBasedLabeling.Rule(settings('upper("nom")'), 0, 0, '"part" > 100'))
    root.appendChild(QgsRuleBasedLabeling.Rule(settings("nom"), 0, 0, "ELSE"))
    off = QgsRuleBasedLabeling.Rule(None)
    for case, on in ((settings("nom"), False), (settings("jour", drawLabels=False), True)):
        rule = QgsRuleBasedLabeling.Rule(case, 0, 0, f'"part" {"<" if on else ">"} 100')
        rule.setActive(on)
        off.appendChild(rule)
    off.appendChild(QgsRuleBasedLabeling.Rule(settings("'sinon'"), 0, 0, "ELSE"))
    return [*cases, root, off]


def test_labels_read_as_in_qgis() -> None:
    rows = [
        ["mont saint michel", 1234.5, "2024-02-01"],
        ["l'île d'Yeu; la côte", 3.0, None],
        [None, None, "2023-12-31"],
        ["Très longue étiquette à couper en deux", 7e6, None],
    ]
    layer = points(rows, "field=nom:string&field=part:double&field=jour:date")

    for i, case in enumerate(_labelings()):
        simple = isinstance(case, QgsPalLayerSettings)
        build_one = QgsVectorLayerSimpleLabeling if simple else QgsRuleBasedLabeling
        layer.setLabeling(build_one(case))
        layer.setLabelsEnabled(True)
        link = LayerLink("x", style_links(style_names(layer)))
        name = read_styles(layer, link.styles)[0][1].content["label"]["field"]
        ids = [f.id() for f in layer.getFeatures()]
        want = labelled(layer)
        cut = (case.wrapChar, case.autoWrapLength, True) if simple else ("", 0, True)
        for feature, values in zip(ids, written(layer, link), strict=True):
            held = values[name]
            got = "" if held is None else str(held).replace("\u00a0", " ")
            text = want.get(feature, "")
            lines = QgsPalLabeling.splitToLines(text, *cut) if text else [""]
            assert got.split("\n") == lines, f"cas {i} {got!r} {lines}"


def test_a_label_qgis_never_sets_on_a_line_stays_out() -> None:
    layer = QgsVectorLayer("LineString?crs=EPSG:3857&field=nom:string", "Lignes", "memory")
    feature = QgsFeature(layer.fields())
    feature.setAttributes(["Oyapock"])
    feature.setGeometry(QgsGeometry.fromWkt("LINESTRING(0 0, 30 5, 60 0)"))
    layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    layer.setLabelsEnabled(True)
    for placement in Qgis.LabelPlacement:
        settings = QgsPalLayerSettings()
        settings.fieldName, settings.placement = "nom", placement
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        reading = read_styles(layer, style_links(style_names(layer)))[0][1]
        assert ("label" in reading.content) == bool(labelled(layer)), placement.name


RICH: dict[str, set[str]] = {
    "Lieux d'intérêt / Catégories": {"icons-one-style", "label-placement", "marker-shape"},
    "Lieux d'intérêt / Carte de chaleur": {"renderer"},
    "Lieux d'intérêt / Grappes": {"renderer"},
    "Lieux d'intérêt / Pictogrammes SVG": {"icons-one-style", "symbol-layer"},
    "Lieux d'intérêt / Règles": {
        "icons-one-style",
        "label-placement",
        "label-rule-look",
        "marker-shape",
        "rule-scale",
    },
    "Stations météo (fictif) / Simple": {"label-placement"},
    "Stations météo (fictif) / Symbole double": {"extra-layers", "icons-one-style"},
    "Stations météo (fictif) / Taille par donnée": {"data-defined"},
    "Aérodromes / Usage": {"hatch-background", "hatch-diagonal", "label-parts"},
    "Aérodromes / Centroïdes (non repris)": {"symbol-layer"},
    "Routes / Classes": {"label-line"},
    "Routes / Règles et échelles": {"rule-scale"},
    "Cours d'eau / Importance": {"label-line"},
    "Cours d'eau / Largeur par donnée": {"data-defined"},
    "Communes / Dégradé (non repris)": {"symbol-layer"},
    **{
        name: {"label-parts"}
        for name in (
            "Communes / Population",
            "Communes / Densité (expression)",
            "Communes / Intercommunalité",
            "Communes / Limites",
            "Couche vide / défaut d'essai",
            "Parties multiples & géométrie nulle / défaut d'essai",
            "Communes / défaut d'essai",
        )
    },
}


def test_a_style_too_rich_lists_all_it_loses() -> None:
    """The kinds of loss of each style of the demo that has some, labels and font aside."""
    common = {"label-font", "label-wrap"}
    found = {}
    for layer in demo():
        for held, reading in read_styles(layer, style_links(style_names(layer))):
            kinds = {loss.kind for loss in reading.lost} - common
            if kinds:
                found[f"{layer.name()} / {held.name}"] = kinds
    assert found == RICH, found
