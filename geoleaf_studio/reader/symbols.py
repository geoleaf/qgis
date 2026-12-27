# SPDX-License-Identifier: GPL-2.0-or-later
"""One QGIS symbol as one flat style of GeoLeaf.

Tables after the QGIS import of the studio of GeoLeaf-JS (MIT, © 2026 Mattieu Pottier), read here
on the live objects. Whatever GeoLeaf cannot draw is reported as a `Loss`, never guessed.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from qgis.core import QgsSymbol, QgsSymbolLayer

from ..profile.json_text import Json
from ..profile.spec import Loss
from .units import color_of, pixels, pixels_of, property_pixels, tidy

_DASH = {"dash": "4 2", "dot": "1 2", "dash dot": "4 2 1 2", "dash dot dot": "4 2 1 2 1 2"}
_JOIN = {"bevel": "bevel", "miter": "miter", "round": "round"}
_CAP = {"flat": "butt", "square": "square", "round": "round"}
_OUTLINE = ("color", "opacity", "weight", "dashArray", "lineJoin")
# Qt draws its brushes in a tile of 8 pixels; `f_diagonal` goes down to the right.
_BRUSH: dict[str, tuple[str, int, int | None]] = {
    "horizontal": ("horizontal", 8, None),
    "vertical": ("vertical", 8, None),
    "cross": ("cross", 8, None),
    "b_diagonal": ("diagonal", 8, 45),
    "f_diagonal": ("diagonal", 8, 135),
    "diagonal_x": ("x", 8, None),
}
# The share of an area each scatter of dots covers: too fine for GeoLeaf, it becomes an even fill.
_DENSE = {f"dense{i + 1}": n / 16 for i, n in enumerate((15, 14, 10, 8, 6, 2, 1))}
# What GeoLeaf does otherwise with a kind of hatch: on the map, or in the legend.
_HATCH_LOSS = {
    "diagonal": Loss("hatch-diagonal"),
    "horizontal": Loss("hatch-legend"),
    "vertical": Loss("hatch-legend"),
}
_DEFAULT_RADIUS = 4
_NOISE = 1e-6  # QGIS writes rounding noise where no offset was ever set
_TWO = 2
# An area whose symbol is not carried over: GeoLeaf would fill an empty style with opaque grey.
_FALLBACK_AREA: Json = {
    "color": "#555555",
    "opacity": 1,
    "weight": 1,
    "fillColor": "#555555",
    "fillOpacity": 0.1,
}


@dataclass(frozen=True)
class Look:
    """How a class is drawn. `icon` is the symbol itself where a disc does not do it justice;
    `spared` are the losses that go when the icon is carried over."""

    style: Json
    lost: tuple[Loss, ...] = ()
    icon: QgsSymbol | None = None
    spared: tuple[Loss, ...] = ()


def fallback(kind: QgsSymbol.SymbolType) -> Json:
    """What stands for a symbol that is not carried over: an area must not hide the basemap."""
    if kind == QgsSymbol.SymbolType.Fill:
        return dict(_FALLBACK_AREA)
    return {"radius": _DEFAULT_RADIUS} if kind == QgsSymbol.SymbolType.Marker else {}


def hidden(kind: QgsSymbol.SymbolType | None) -> Json:
    """What QGIS does not draw."""
    if kind == QgsSymbol.SymbolType.Marker:
        return {"fillOpacity": 0, "opacity": 0, "radius": 0, "weight": 0}
    return {"fillOpacity": 0, "opacity": 0}


def look_of(symbol: QgsSymbol, opacity: float) -> Look:
    """How GeoLeaf draws a symbol, on a layer of this opacity."""
    lost: list[Loss] = []
    layers = [la for la in symbol.symbolLayers() if la.enabled()]
    alpha = symbol.opacity() * opacity
    if symbol.dataDefinedProperties().hasActiveProperties():
        lost.append(Loss("data-defined", "opacity"))
    for layer in layers:
        lost.extend(_beyond(layer))
    if not layers:  # all unticked: QGIS draws nothing
        return Look(hidden(symbol.type()), tuple(lost))
    if symbol.type() == QgsSymbol.SymbolType.Marker:
        return _marker(symbol, layers, alpha, lost)
    read = _area if symbol.type() == QgsSymbol.SymbolType.Fill else _line
    return Look(read(layers, alpha, lost) or fallback(symbol.type()), tuple(lost))


def _beyond(layer: QgsSymbolLayer) -> list[Loss]:
    """What no layer of a GeoLeaf style can say."""
    out = []
    if layer.dataDefinedProperties().hasActiveProperties():
        out.append(Loss("data-defined", layer.layerType()))
    effect = layer.paintEffect()
    if effect is not None and effect.enabled() and effect.type() != "effectStack":
        out.append(Loss("effect", effect.type()))
    elif effect is not None and effect.enabled():
        drawn = [e.type() for e in effect.effectList() if e.enabled() and e.type() != "drawSource"]
        out.extend(Loss("effect", name) for name in drawn)
    return out


def _split(
    layers: Sequence[QgsSymbolLayer], known: Sequence[str], lost: list[Loss]
) -> dict[str, list[QgsSymbolLayer]]:
    out: dict[str, list[QgsSymbolLayer]] = {name: [] for name in known}
    for layer in layers:
        if layer.layerType() in out:
            out[layer.layerType()].append(layer)
        else:
            lost.append(Loss("symbol-layer", layer.layerType()))
    return out


# --- Lines


def _stroke(props: dict[str, str], prefix: str, alpha: float, lost: list[Loss]) -> Json:
    out: Json = {}
    drawn = props.get(f"{prefix}_style", "solid")
    color = color_of(props.get(f"{prefix}_color", ""), alpha)
    if color:
        out["color"], out["opacity"] = color[0], 0 if drawn == "no" else color[1]
    width = property_pixels(props, f"{prefix}_width", lost)
    # QGIS draws zero as its thinnest line; so is a width that follows the map.
    out["weight"] = (tidy(width) if width else 0) or 1
    if drawn in _DASH:
        out["dashArray"] = _DASH[drawn]
    elif drawn not in ("solid", "no"):
        lost.append(Loss("line-style", drawn))
    if props.get("joinstyle") in _JOIN:
        out["lineJoin"] = _JOIN[props["joinstyle"]]
    return out


def _offset(props: dict[str, str]) -> bool:
    return any(abs(float(v or 0)) > _NOISE for v in props.get("offset", "0").split(","))


def _is_set(props: dict[str, str], key: str) -> bool:
    return abs(float(props.get(key) or 0)) > _NOISE


# What makes QGIS draw only a part of a line.
_CUT = {
    Loss("line-trim"): ("trim_distance_start", "trim_distance_end"),
    Loss("line-inside"): ("draw_inside_polygon",),
    Loss("line-rings"): ("ring_filter",),
}


def _single_line(layer: QgsSymbolLayer, alpha: float, lost: list[Loss]) -> Json:
    props = layer.properties()
    out = _stroke(props, "line", alpha, lost)
    if _offset(props):
        lost.append(Loss("offset", layer.layerType()))
    lost.extend(loss for loss, keys in _CUT.items() if any(_is_set(props, k) for k in keys))
    if props.get("use_custom_dash") == "1":
        factor = pixels(1, props.get("customdash_unit", "MM"), lost) or 1
        steps = [float(v or 0) * factor / out["weight"] for v in props["customdash"].split(";")]
        out["dashArray"] = " ".join(f"{tidy(step):g}" for step in steps)
    if props.get("capstyle") in _CAP:
        out["lineCap"] = _CAP[props["capstyle"]]
    return out


def _line(layers: Sequence[QgsSymbolLayer], alpha: float, lost: list[Loss]) -> Json:
    """The line on top; the one under it is its casing."""
    lines = _split(layers, ["SimpleLine"], lost)["SimpleLine"]
    if not lines:
        return {}
    out = _single_line(lines[-1], alpha, lost)
    if len(lines) == _TWO:
        under = _single_line(lines[0], alpha, lost)
        out["casing"] = {
            "enabled": True,
            "color": under.get("color", "#000000"),
            "opacity": under.get("opacity", 1),
            "widthPx": tidy(max(0, (under["weight"] - out["weight"]) / 2)),
        }
        if "dashArray" in under:
            out["casing"]["dashArray"] = under["dashArray"]
    elif len(lines) > _TWO:
        lost.append(Loss("extra-layers", str(len(lines) - 1)))
    return out


# --- Areas


_Stroke = tuple[str, float, float]
"""A colour, an opacity, a width."""


def _hatch(kind: str, spacing: float, angle: float | None, stroke: _Stroke) -> Json:
    color, opacity, width = stroke
    return {
        "enabled": True,
        "type": kind,
        "angleDeg": angle,
        "spacingPx": spacing,
        "stroke": {"color": color, "opacity": opacity, "widthPx": width},
        "renderMode": "pattern_only",
    }


def _simple_fill(layer: QgsSymbolLayer, alpha: float, lost: list[Loss]) -> Json:
    props = layer.properties()
    out = _stroke(props, "outline", alpha, lost)
    fill, brush = color_of(props.get("color", ""), alpha), props.get("style", "solid")
    if _offset(props):
        lost.append(Loss("offset", layer.layerType()))
    if not fill:
        return out
    out["fillColor"], out["fillOpacity"] = fill[0], 0 if brush == "no" else fill[1]
    if brush in _DENSE:
        out["fillOpacity"] = tidy(fill[1] * _DENSE[brush], 3)
        lost.append(Loss("brush-dense", brush))
    if out.get("opacity") == 0:
        out["color"] = fill[0]  # GeoLeaf edges a fill with this colour, whatever its opacity
    if brush in _BRUSH:
        kind, spacing, angle = _BRUSH[brush]
        out["hatch"] = _hatch(kind, spacing, angle, (*fill, 1))
        if kind in _HATCH_LOSS:
            lost.append(_HATCH_LOSS[kind])
    elif brush not in ("solid", "no", *_DENSE):
        lost.append(Loss("brush", brush))
    return out


def _inner(layer: QgsSymbolLayer, sub: QgsSymbol, lost: list[Loss]) -> list[QgsSymbolLayer]:
    """The layers a pattern repeats; what they lose is lost for the pattern."""
    if sub.dataDefinedProperties().hasActiveProperties():
        lost.append(Loss("data-defined", layer.layerType()))
    found = [la for la in sub.symbolLayers() if la.enabled()]
    for inner in found:
        lost.extend(_beyond(inner))
    return found


def _line_pattern(layer: QgsSymbolLayer, alpha: float, lost: list[Loss]) -> Json | None:
    """A line pattern: QGIS turns its lines from the horizontal, GeoLeaf from the vertical."""
    spacing = pixels_of(layer.distance(), layer.distanceUnit(), lost)
    sub = layer.subSymbol()
    if spacing is None or sub is None:
        return None
    lines = _line(_inner(layer, sub, lost), alpha * sub.opacity(), lost)
    if not lines:
        return None
    if "casing" in lines:
        lost.append(Loss("extra-layers", "1"))
    if "dashArray" in lines:
        lost.append(Loss("hatch-dash"))
    if abs(layer.offset()) > _NOISE:
        lost.append(Loss("offset", layer.layerType()))
    angle = layer.lineAngle() % 180
    stroke = (lines.get("color", "#000000"), lines.get("opacity", 1), lines["weight"])
    if angle in (0, 90):
        lost.append(_HATCH_LOSS["vertical"])
        return _hatch("vertical" if angle else "horizontal", tidy(spacing), None, stroke)
    lost.append(_HATCH_LOSS["diagonal"])
    return _hatch("diagonal", tidy(spacing), tidy(90 - angle), stroke)


def _point_pattern(layer: QgsSymbolLayer, alpha: float, lost: list[Loss]) -> Json | None:
    spacing = pixels_of(layer.distanceX(), layer.distanceXUnit(), lost)
    sub = layer.subSymbol()
    if spacing is None or sub is None:
        return None
    if not _inner(layer, sub, lost):
        return None
    color = sub.color()
    lost.append(Loss("hatch-dots"))
    opacity = tidy(color.alphaF() * sub.opacity() * alpha, 3)
    return _hatch("dot", tidy(spacing), None, (color.name(), opacity, 1))


_Pattern = Callable[[QgsSymbolLayer, float, list[Loss]], Json | None]
_PATTERNS: dict[str, _Pattern] = {
    "LinePatternFill": _line_pattern,
    "PointPatternFill": _point_pattern,
}


def _area(layers: Sequence[QgsSymbolLayer], alpha: float, lost: list[Loss]) -> Json:
    """A fill, its hatch and its outline; a simple line stands for the outline of the fill."""
    parts = _split(layers, ["SimpleFill", "SimpleLine", *_PATTERNS], lost)
    fills, lines = parts["SimpleFill"], parts["SimpleLine"]
    patterns = [la for name in _PATTERNS for la in parts[name]]
    if not (fills or lines or patterns):
        return {}
    extra = sum(max(0, len(found) - 1) for found in (fills, lines, patterns))
    if extra:
        lost.append(Loss("extra-layers", str(extra)))
    nothing: Json = {"fillOpacity": 0, "opacity": 0}
    out = _simple_fill(fills[0], alpha, lost) if fills else nothing
    hatch = _PATTERNS[patterns[0].layerType()](patterns[0], alpha, lost) if patterns else None
    if hatch:
        if out["fillOpacity"]:
            lost.append(Loss("hatch-background", str(out.get("fillColor", ""))))
        out["hatch"] = hatch
    if lines:
        kept = {k: v for k, v in out.items() if k not in _OUTLINE}
        out = {**kept, **_single_line(lines[0], alpha, lost)}
    return out


# --- Points


def _marker(
    symbol: QgsSymbol, layers: Sequence[QgsSymbolLayer], alpha: float, lost: list[Loss]
) -> Look:
    """A disc. Any other shape goes out as an icon where it can, else as a disc of its size."""
    spared: list[Loss] = []
    simple = _split(layers, ["SimpleMarker"], spared)["SimpleMarker"]
    if len(simple) > 1:
        spared.append(Loss("extra-layers", str(len(simple) - 1)))
    if not simple:
        size = symbol.size() * (pixels_of(1, symbol.sizeUnit(), []) or 1)
        color = symbol.color().name()
        style = {"radius": tidy(size / 2) or _DEFAULT_RADIUS, "fillColor": color, "weight": 0}
        style["fillOpacity"] = tidy(alpha, 3)
        if symbol.usesMapUnits():
            lost.append(Loss("unit", symbol.sizeUnit().name))
    else:
        style = _disc(simple[0], alpha, lost, spared)
    fixed = not any(loss.kind in ("data-defined", "effect", "unit") for loss in lost)
    fixed = fixed and not symbol.usesMapUnits()
    icon = symbol.clone() if spared and fixed else None
    return Look(style, (*lost, *spared), icon, tuple(spared))


def _disc(layer: QgsSymbolLayer, alpha: float, lost: list[Loss], spared: list[Loss]) -> Json:
    props = layer.properties()
    out = _stroke(props, "outline", alpha, lost)
    if out.get("opacity") == 0:
        out["weight"] = 0  # the opacity of a style does not reach the edge of a disc
    if "dashArray" in out:
        del out["dashArray"]
        spared.append(Loss("line-style", props["outline_style"]))
    out.pop("lineJoin", None)
    fill = color_of(props.get("color", ""), alpha)
    if fill:
        out["fillColor"], out["fillOpacity"] = fill
    size = property_pixels(props, "size", lost)
    out["radius"] = _DEFAULT_RADIUS if size is None else tidy(size / 2)
    if props.get("name", "circle") != "circle":
        spared.append(Loss("marker-shape", props["name"]))
    anchors = {props.get(f"{way}_anchor_point", "1") for way in ("horizontal", "vertical")}
    if _offset(props) or anchors != {"1"}:
        spared.append(Loss("offset", layer.layerType()))
    return out
