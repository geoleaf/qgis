# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads the style a QGIS layer currently draws, as a GeoLeaf style file.

First table, for the end-to-end trial: single and categorized symbols, one simple symbol layer,
simple labels, scale thresholds. Whatever it does not hold is reported as a `Loss`, never guessed.
"""

from __future__ import annotations

import math
import re
from typing import Any

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsPalLayerSettings,
    QgsSingleSymbolRenderer,
    QgsSymbol,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)

from ..profile.json_text import Json
from ..profile.spec import Loss

# Screen pixels per unit, at the 96 dpi CSS assumes; the names are those of the QGIS files.
_PX = {"MM": 96 / 25.4, "Point": 96 / 72, "Pixel": 1.0}
_PT_PER_MM = 72 / 25.4
_DASH = {"dash": "4 2", "dot": "1 2", "dash dot": "4 2 1 2", "dash dot dot": "4 2 1 2 1 2"}
_SIMPLE = {"SimpleFill", "SimpleLine", "SimpleMarker"}
_PLAIN_FIELD = re.compile(r"[\w.-]+")
_MAX_LABEL_PT = 72
# An area whose symbol is not carried over: GeoLeaf would fill an empty style with opaque grey.
_FALLBACK_AREA: Json = {
    "color": "#555555",
    "opacity": 1,
    "weight": 1,
    "fillColor": "#555555",
    "fillOpacity": 0.1,
}


def tidy(value: float, digits: int = 2) -> float:
    """Rounds half up as JavaScript does, and writes a whole number as one."""
    scale = 10**digits
    rounded = math.floor(value * scale + 0.5) / scale
    return int(rounded) if rounded == int(rounded) else rounded


def _color(value: str, alpha: float) -> tuple[str, float] | None:
    parts = value.split(",")[:4]
    if len(parts) < 3 or not all(p.strip().isdigit() for p in parts):  # noqa: PLR2004
        return None
    red, green, blue, *rest = (int(p) for p in parts)
    own = rest[0] / 255 if rest else 1.0
    return f"#{red:02x}{green:02x}{blue:02x}", tidy(own * alpha, 3)


def _pixels(props: dict[str, str], key: str, lost: list[Loss]) -> float | None:
    if key not in props:
        return None
    unit = props.get("size_unit" if key == "size" else f"{key}_unit", "MM")
    if unit not in _PX:
        lost.append(Loss("unit", unit))
        return None
    return float(props[key]) * _PX[unit]


def _stroke(props: dict[str, str], prefix: str, alpha: float, lost: list[Loss]) -> Json:
    out: Json = {}
    drawn = props.get(f"{prefix}_style", "solid")
    color = _color(props.get(f"{prefix}_color", ""), alpha)
    if color:
        out["color"], out["opacity"] = color[0], 0 if drawn == "no" else color[1]
    width = _pixels(props, f"{prefix}_width", lost)
    if width is not None:
        out["weight"] = tidy(width) if width else 1  # QGIS draws zero as its thinnest line
    if drawn in _DASH:
        out["dashArray"] = _DASH[drawn]
    elif drawn not in ("solid", "no"):
        lost.append(Loss("line-style", drawn))
    return out


def _fallback(area: bool) -> Json:
    """What stands for a symbol that is not carried over: an area must not hide the basemap."""
    return dict(_FALLBACK_AREA) if area else {}


def symbol_style(symbol: QgsSymbol, opacity: float, lost: list[Loss]) -> Json:
    """The flat style of a symbol: its first simple layer."""
    layers = [la for la in symbol.symbolLayers() if la.enabled()]
    lost.extend(
        Loss("symbol-layer", la.layerType()) for la in layers if la.layerType() not in _SIMPLE
    )
    simple = [la for la in layers if la.layerType() in _SIMPLE]
    if not simple:
        return _fallback(symbol.type() == QgsSymbol.SymbolType.Fill)
    if len(simple) > 1:
        lost.append(Loss("extra-layers", str(len(simple) - 1)))
    layer, alpha = simple[0], symbol.opacity() * opacity
    if layer.dataDefinedProperties().hasActiveProperties():
        lost.append(Loss("data-defined", layer.layerType()))
    props = layer.properties()
    if layer.layerType() == "SimpleLine":
        if props.get("use_custom_dash") == "1":
            lost.append(Loss("custom-dash"))
        return _stroke(props, "line", alpha, lost)
    out = _filled(props, alpha, lost)
    if layer.layerType() == "SimpleMarker":
        out.update(_marker(props, lost))
    return out


def _filled(props: dict[str, str], alpha: float, lost: list[Loss]) -> Json:
    out = _stroke(props, "outline", alpha, lost)
    fill, brush = _color(props.get("color", ""), alpha), props.get("style", "solid")
    if fill:
        out["fillColor"], out["fillOpacity"] = fill[0], 0 if brush == "no" else fill[1]
    if brush not in ("solid", "no"):
        lost.append(Loss("brush", brush))
    return out


def _marker(props: dict[str, str], lost: list[Loss]) -> Json:
    if props.get("name", "circle") != "circle":
        lost.append(Loss("marker-shape", props["name"]))
    size = _pixels(props, "size", lost)
    return {} if size is None else {"radius": tidy(size / 2)}


def _hidden(symbol: QgsSymbol | None) -> Json:
    out: Json = {"fillOpacity": 0, "opacity": 0}
    if symbol is not None and symbol.type() == QgsSymbol.SymbolType.Marker:
        out["radius"] = 0
    return out


def _categorized(renderer: QgsCategorizedSymbolRenderer, opacity: float, lost: list[Loss]) -> Json:
    name = renderer.classAttribute().strip('"')
    if not _PLAIN_FIELD.fullmatch(name):
        lost.append(Loss("expression", name))
        return {"style": symbol_style(renderer.sourceSymbol(), opacity, lost)}
    categories = renderer.categories()
    others = next((c for c in categories if c.value() == ""), None)
    hidden = _hidden(categories[0].symbol() if categories else None)
    draws_others = others is not None and others.renderState()
    rules: list[Json] = []
    for category in categories:
        if category is others:
            continue
        values = category.value()
        for value in values if isinstance(values, list) else [values]:
            when = {"field": name, "operator": "==", "value": value}
            if category.renderState():
                style = symbol_style(category.symbol(), opacity, lost)
                rules.append({"when": when, "style": style, "legend": {"label": category.label()}})
            elif draws_others:
                rules.append({"when": when, "style": hidden})
    base = symbol_style(others.symbol(), opacity, lost) if others and draws_others else hidden
    return {"style": base, "styleRules": rules}


def _labels(layer: QgsVectorLayer, lost: list[Loss]) -> Json:
    labeling = layer.labeling()
    if not layer.labelsEnabled() or labeling is None:
        return {}
    if not isinstance(labeling, QgsVectorLayerSimpleLabeling):
        lost.append(Loss("labeling", labeling.type()))
        return {}
    settings: QgsPalLayerSettings = labeling.settings()
    if settings.isExpression or not _PLAIN_FIELD.fullmatch(settings.fieldName):
        lost.append(Loss("label-expression", settings.fieldName))
        return {}
    text = settings.format()
    unit = {"Points": 1.0, "Millimeters": _PT_PER_MM}.get(text.sizeUnit().name)
    label: Json = {"enabled": True, "visibleByDefault": True, "field": settings.fieldName}
    if unit is None:
        lost.append(Loss("unit", text.sizeUnit().name))
    else:
        label["font"] = {"sizePt": min(_MAX_LABEL_PT, max(1, tidy(text.size() * unit)))}
    label["color"] = text.color().name()
    label["opacity"] = tidy(text.color().alphaF() * text.opacity())
    if text.buffer().enabled():
        label["buffer"] = {"enabled": True, "color": text.buffer().color().name()}
        factor = {"Millimeters": _PX["MM"], "Points": _PX["Point"], "Pixels": 1.0}.get(
            text.buffer().sizeUnit().name
        )
        if factor is not None:
            label["buffer"]["sizePx"] = tidy(text.buffer().size() * factor)
    out: Json = {"label": label}
    if settings.scaleVisibility:
        out["labelScale"] = _scales(settings.minimumScale, settings.maximumScale)
    return out


def _scales(widest: float, closest: float) -> Json:
    """QGIS and GeoLeaf both name a scale by its denominator; zero means no limit."""
    return {"minScale": tidy(widest) or None, "maxScale": tidy(closest) or None}


def read_style(layer: QgsVectorLayer) -> tuple[Json, tuple[Loss, ...]]:
    """The content of the style file of what `layer` draws now, and what it lost."""
    lost: list[Loss] = []
    renderer: Any = layer.renderer()
    opacity = layer.opacity()
    if isinstance(renderer, QgsSingleSymbolRenderer):
        out: Json = {"style": symbol_style(renderer.symbol(), opacity, lost)}
    elif isinstance(renderer, QgsCategorizedSymbolRenderer):
        out = _categorized(renderer, opacity, lost)
    else:
        lost.append(Loss("renderer", renderer.type() if renderer else ""))
        out = {"style": _fallback(layer.geometryType() == Qgis.GeometryType.Polygon)}
    if layer.hasScaleBasedVisibility():
        out["scaleConfig"] = _scales(layer.minimumScale(), layer.maximumScale())
    out.update(_labels(layer, lost))
    return out, tuple(dict.fromkeys(lost))
