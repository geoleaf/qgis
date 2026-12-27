# SPDX-License-Identifier: GPL-2.0-or-later
"""The styles of the demo project: each function dresses a layer in one named style.

Together they hold what the roadmap must convert (sprint 3), and on purpose what GeoLeaf cannot
draw, so that the list of losses has something to say.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsClassificationRange,
    QgsFillSymbol,
    QgsGeometryGeneratorSymbolLayer,
    QgsGradientColorRamp,
    QgsGradientFillSymbolLayer,
    QgsGraduatedSymbolRenderer,
    QgsHeatmapRenderer,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsPointClusterRenderer,
    QgsProperty,
    QgsRendererCategory,
    QgsRendererRange,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsSvgMarkerSymbolLayer,
    QgsSymbol,
    QgsSymbolLayer,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

Style = Callable[[QgsVectorLayer], None]

EPCI = {
    "249730045": ("Centre Littoral", "#4c78a8"),
    "249730037": ("Ouest Guyanais", "#f58518"),
    "249730052": ("Est Guyanais", "#54a24b"),
    "200027548": ("Savanes", "#e45756"),
}
KINDS = {
    "Science et enseignement": ("circle", "#4c78a8", "Enseignement"),
    "Administratif ou militaire": ("square", "#7f7f7f", "Administration"),
    "Culture et loisirs": ("diamond", "#b279a2", "Culture et loisirs"),
    "Industriel et commercial": ("pentagon", "#9d755d", "Industrie et commerce"),
    "Sport": ("triangle", "#54a24b", "Sport"),
    "Santé": ("cross_fill", "#e45756", "Santé"),
}
ICONS = {
    "Science et enseignement": "amenity/amenity_library.svg",
    "Sport": "sport/sport_soccer.svg",
    "Religieux": "religion/place_of_worship_christian3.svg",
    "Santé": "health/health_hospital.svg",
}


def dress(layer: QgsVectorLayer, styles: Mapping[str, Style]) -> None:
    """Gives the layer its named styles; the first one stays current."""
    manager = layer.styleManager()
    first, *others = styles
    manager.renameStyle(manager.currentStyle(), first)
    styles[first](layer)
    for name in others:
        manager.addStyleFromLayer(name)
        manager.setCurrentStyle(name)
        layer.setLabelsEnabled(False)
        styles[name](layer)
    manager.setCurrentStyle(first)


def between(layer: QgsVectorLayer, widest: float, closest: float = 0) -> None:
    """Shows the layer between two scales, named by their denominators; zero means no limit."""
    layer.setScaleBasedVisibility(True)
    layer.setMinimumScale(widest)
    layer.setMaximumScale(closest)


def text(size: float, color: str = "#222222", halo: str = "#ffffff") -> QgsTextFormat:
    out = QgsTextFormat()
    out.setSize(size)
    out.setColor(QColor(color))
    buffer = out.buffer()
    buffer.setEnabled(bool(halo))
    buffer.setSize(0.8)
    if halo:
        buffer.setColor(QColor(halo))
    out.setBuffer(buffer)
    return out


def label(
    layer: QgsVectorLayer, field: str, look: QgsTextFormat, scales: tuple[float, float] = (0, 0)
) -> QgsPalLayerSettings:
    """Labels the layer with a field, or an expression when `field` is not the name of one."""
    settings = QgsPalLayerSettings()
    settings.fieldName = field
    settings.isExpression = layer.fields().indexOf(field) < 0
    settings.setFormat(look)
    if any(scales):
        settings.scaleVisibility = True
        settings.minimumScale, settings.maximumScale = scales
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    return settings


def fill(color: str, outline: str = "#ffffff", width: float = 0.3, **more: str) -> QgsFillSymbol:
    look = {"color": color, "outline_color": outline, "outline_width": str(width), **more}
    return QgsFillSymbol.createSimple(look)


def line(color: str, width: float, **more: str) -> QgsLineSymbol:
    look = {"line_color": color, "line_width": str(width), "capstyle": "round", **more}
    return QgsLineSymbol.createSimple(look)


def marker(name: str, color: str, size: float, **more: str) -> QgsMarkerSymbol:
    look = {"name": name, "color": color, "size": str(size), "outline_color": "#ffffff", **more}
    return QgsMarkerSymbol.createSimple(look)


def graduated(
    field: str, steps: list[float], colors: list[str], unit: str
) -> QgsGraduatedSymbolRenderer:
    ranges = [
        QgsRendererRange(
            QgsClassificationRange(f"{low:g} à {high:g} {unit}", low, high), fill(color)
        )
        for low, high, color in zip(steps[:-1], steps[1:], colors, strict=True)
    ]
    return QgsGraduatedSymbolRenderer(field, ranges)


# --- Municipalities (surfaces)


def population(layer: QgsVectorLayer) -> None:
    colors = ["#fee5d9", "#fcae91", "#fb6a4a", "#de2d26", "#a50f15"]
    steps = [0, 2000, 5000, 20000, 40000, 70000]
    layer.setRenderer(graduated("population", steps, colors, "hab."))
    layer.setOpacity(0.75)
    label(layer, "nom", text(10), (4_000_000, 50_000))


def density(layer: QgsVectorLayer) -> None:
    colors = ["#edf8e9", "#bae4b3", "#74c476", "#238b45"]
    field = '"population" / ("surface_ha" / 100)'
    layer.setRenderer(graduated(field, [0, 1, 10, 100, 5000], colors, "hab./km²"))
    label(layer, "\"nom\" || '\\n' || format_number(\"population\", 0) || ' hab.'", text(9))


def grouping(layer: QgsVectorLayer) -> None:
    categories = [
        QgsRendererCategory(code, fill(color), name) for code, (name, color) in EPCI.items()
    ]
    categories.append(QgsRendererCategory("", fill("#cccccc"), "Autres"))
    layer.setRenderer(QgsCategorizedSymbolRenderer("epci", categories))
    layer.setOpacity(0.7)
    label(layer, "nom", text(9, "#ffffff", "#333333"))


def outline(layer: QgsVectorLayer) -> None:
    look = fill("0,0,0,0", "#6a3d9a", 0.6, outline_style="dash", style="no")
    layer.setRenderer(QgsSingleSymbolRenderer(look))
    layer.setOpacity(1)
    label(layer, 'upper("nom")', text(11, "#6a3d9a"))


def shaded(layer: QgsVectorLayer) -> None:
    look = QgsFillSymbol()
    look.changeSymbolLayer(0, QgsGradientFillSymbolLayer(QColor("#a6cee3"), QColor("#1f78b4")))
    layer.setRenderer(QgsSingleSymbolRenderer(look))


# --- Rivers and roads (lines)


def rivers(layer: QgsVectorLayer) -> None:
    widths = {"1": 1.2, "2": 0.7, "3": 0.3}
    names = {"1": "Fleuve", "2": "Rivière", "3": "Crique"}
    categories = [
        QgsRendererCategory(rank, line("#3182bd", width), names[rank])
        for rank, width in widths.items()
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("importance", categories))
    between(layer, 5_000_000)
    settings = label(layer, "nom", text(8, "#08519c"), (1_000_000, 0))
    settings.placement = QgsPalLayerSettings.Placement.Curved
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))


def rivers_by_width(layer: QgsVectorLayer) -> None:
    look = line("#6baed6", 0.5)
    width = QgsProperty.fromExpression('1.6 - 0.4 * to_int("importance")')
    look.symbolLayer(0).setDataDefinedProperty(QgsSymbolLayer.Property.StrokeWidth, width)
    layer.setRenderer(QgsSingleSymbolRenderer(look))


def roads(layer: QgsVectorLayer) -> None:
    categories = [
        QgsRendererCategory("2", line("#d7301f", 0.8), "Route nationale"),
        QgsRendererCategory("3", line("#fdae61", 0.5), "Route départementale"),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("importance", categories))
    between(layer, 2_000_000)
    settings = label(layer, "numero", text(8, "#7f0000", "#fff7bc"), (250_000, 5_000))
    settings.placement = QgsPalLayerSettings.Placement.Line
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))


def cased_roads(layer: QgsVectorLayer) -> None:
    look = line("#7f0000", 1.6)
    inside = QgsSimpleLineSymbolLayer(QColor("#fee08b"), 1.0)
    look.appendSymbolLayer(inside)
    layer.setRenderer(QgsSingleSymbolRenderer(look))


def rule(symbol: QgsSymbol, name: str, where: str, scales: tuple[int, int] = (0, 0)) -> object:
    """A drawing rule; `scales` goes from the widest to the closest."""
    widest, closest = scales
    return QgsRuleBasedRenderer.Rule(symbol, closest, widest, where, name)


def ruled_roads(layer: QgsVectorLayer) -> None:
    root = QgsRuleBasedRenderer.Rule(None)
    main = QgsRuleBasedRenderer.Rule(None, 0, 0, "\"importance\" = '2'", "Nationales")
    main.appendChild(rule(line("#d7301f", 0.6), "Vue large", "", (10_000_000, 200_000)))
    main.appendChild(rule(line("#d7301f", 1.4), "Vue proche", "", (200_000, 0)))
    root.appendChild(main)
    where = '"importance" = \'3\' AND to_real("largeur") >= 5'
    root.appendChild(rule(line("#fd8d3c", 0.6), "Départementale large", where, (500_000, 0)))
    root.appendChild(rule(line("#969696", 0.3, line_style="dot"), "Autre", "ELSE", (250_000, 0)))
    layer.setRenderer(QgsRuleBasedRenderer(root))


# --- Airfields (surfaces, seen close)


def airfields(layer: QgsVectorLayer) -> None:
    hatched = fill("#ffffff", "#e31a1c", 0.4)
    pattern = QgsLinePatternFillSymbolLayer()
    pattern.setLineAngle(45)
    pattern.setDistance(2)
    pattern.setSubSymbol(line("#e31a1c", 0.4))
    hatched.appendSymbolLayer(pattern)
    crossed = fill("#ff7f00", "#ff7f00", 0.4, style="cross")
    categories = [
        QgsRendererCategory("Civil", fill("#a6cee3", "#1f78b4", 0.4), "Civil"),
        QgsRendererCategory("Militaire", hatched, "Militaire"),
        QgsRendererCategory("Civil et militaire", crossed, "Mixte"),
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer("usage", categories))
    label(layer, "nom", text(9), (100_000, 0))


def airfield_points(layer: QgsVectorLayer) -> None:
    look = QgsFillSymbol()
    generator = QgsGeometryGeneratorSymbolLayer.create({"geometryModifier": "centroid($geometry)"})
    generator.setSymbolType(QgsSymbol.SymbolType.Marker)
    generator.setSubSymbol(marker("star", "#1f78b4", 5))
    look.changeSymbolLayer(0, generator)
    layer.setRenderer(QgsSingleSymbolRenderer(look))


# --- Places (points)


def places(layer: QgsVectorLayer) -> None:
    categories = [
        QgsRendererCategory(kind, marker(shape, color, 3), name)
        for kind, (shape, color, name) in KINDS.items()
    ]
    both = marker("circle", "#17becf", 2.4)
    # One class for two values, as QGIS allows; then a class switched off.
    categories.append(QgsRendererCategory(["Gestion des eaux", "Religieux"], both, "Eau, culte"))
    categories.append(QgsRendererCategory("", marker("circle", "#bbbbbb", 2), "Autres", False))
    layer.setRenderer(QgsCategorizedSymbolRenderer("categorie", categories))
    between(layer, 300_000)
    label(layer, "nom", text(8), (15_000, 0))


def place_icons(layer: QgsVectorLayer) -> None:
    categories = []
    for kind, path in ICONS.items():
        look = QgsMarkerSymbol()
        icon = QgsSvgMarkerSymbolLayer(path, 5)
        icon.setFillColor(QColor(KINDS.get(kind, ("", "#ff7f0e"))[1]))
        look.changeSymbolLayer(0, icon)
        categories.append(QgsRendererCategory(kind, look, kind))
    categories.append(QgsRendererCategory("", marker("circle", "#bbbbbb", 1.5), "Autres"))
    layer.setRenderer(QgsCategorizedSymbolRenderer("categorie", categories))


def ruled_places(layer: QgsVectorLayer) -> None:
    root = QgsRuleBasedRenderer.Rule(None)
    school = "\"nature\" ILIKE '%enseignement%' OR \"nature\" IN ('Lycée', 'Collège')"
    root.appendChild(rule(marker("circle", "#4c78a8", 3), "Écoles", school, (200_000, 0)))
    long_name = 'length("nom") > 30'
    root.appendChild(rule(marker("square", "#f58518", 2.6), "Nom long", long_name))
    root.appendChild(rule(marker("circle", "#cccccc", 1.6), "Autres", "ELSE", (50_000, 0)))
    layer.setRenderer(QgsRuleBasedRenderer(root))
    base = QgsRuleBasedLabeling.Rule(None)
    for where, look in ((school, text(9, "#1f3d63")), (long_name, text(7, "#8a4500"))):
        settings = QgsPalLayerSettings()
        settings.fieldName = "nom"
        settings.setFormat(look)
        base.appendChild(QgsRuleBasedLabeling.Rule(settings, 0, 25_000, where, where[:20]))
    layer.setLabeling(QgsRuleBasedLabeling(base))
    layer.setLabelsEnabled(True)


def clusters(layer: QgsVectorLayer) -> None:
    look = QgsPointClusterRenderer()
    look.setEmbeddedRenderer(QgsSingleSymbolRenderer(marker("circle", "#4c78a8", 3)))
    look.setTolerance(8)
    layer.setRenderer(look)


def heat(layer: QgsVectorLayer) -> None:
    look = QgsHeatmapRenderer()
    look.setRadius(6)
    look.setColorRamp(QgsGradientColorRamp(QColor(255, 255, 255, 0), QColor("#d7301f")))
    layer.setRenderer(look)


# --- Stations (invented points, one field of each type)


def stations(layer: QgsVectorLayer) -> None:
    look = marker("circle", "#2ca25f", 4, outline_color="#00441b", outline_width="0.4")
    layer.setRenderer(QgsSingleSymbolRenderer(look))
    label(layer, "nom", text(9, "#00441b"), (3_000_000, 0))


def stations_by_size(layer: QgsVectorLayer) -> None:
    look = marker("circle", "#43a2ca", 3)
    size = QgsProperty.fromExpression('scale_linear("pluie_mm", 1500, 4000, 2, 9)')
    look.setDataDefinedSize(size)
    layer.setRenderer(QgsSingleSymbolRenderer(look))


def stations_ringed(layer: QgsVectorLayer) -> None:
    look = marker("circle", "255,255,255,160", 7, outline_color="#2ca25f", outline_width="0.6")
    inside = {"name": "triangle", "color": "#2ca25f", "size": "3", "outline_style": "no"}
    look.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create(inside))
    layer.setRenderer(QgsSingleSymbolRenderer(look))


def trees(layer: QgsVectorLayer) -> None:
    layer.setRenderer(QgsSingleSymbolRenderer(marker("circle", "#31a354", 1.2, outline_style="no")))
    between(layer, 25_000)


def rescue_points(layer: QgsVectorLayer) -> None:
    look = marker("cross_fill", "#e31a1c", 4, outline_width="0.3")
    layer.setRenderer(QgsSingleSymbolRenderer(look))
    label(layer, "loff_prs", text(8, "#99000d"), (150_000, 0))


def town_halls(layer: QgsVectorLayer) -> None:
    layer.setRenderer(QgsSingleSymbolRenderer(marker("square", "#756bb1", 3.4)))
    label(layer, "nom", text(9, "#3f007d"), (2_000_000, 0))
