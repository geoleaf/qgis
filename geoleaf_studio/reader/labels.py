# SPDX-License-Identifier: GPL-2.0-or-later
"""The labels of a layer: GeoLeaf draws one attribute, in one look, at one place."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import partial

from qgis.core import (
    Qgis,
    QgsFields,
    QgsPalLayerSettings,
    QgsRuleBasedLabeling,
    QgsStringUtils,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QMetaType
from qgis.PyQt.QtGui import QPainter

from ..profile.json_text import Json
from ..profile.spec import Loss
from .classes import Scales, narrowed, plain_field
from .computed import Computed, LabelText, Slot, follows_the_map, label_expression, single_rule
from .units import pixels_of, tidy

_PT_PER_PX = 72 / 96
_MAX_PT = 72
_Type = QMetaType.Type
_AS_IS = {_Type.QString, _Type.Int, _Type.UInt, _Type.LongLong, _Type.ULongLong}
_AROUND = {"AroundPoint", "OrderedPositionsAroundPoint"}
# Where QGIS sets no label at all on a line, though a style may ask for it.
_NOT_ON_LINES = {*_AROUND, "OverPoint", "Free", "OutsidePolygons"}
_QUADRANT = {
    "AboveLeft": "top-left",
    "Above": "top",
    "AboveRight": "top-right",
    "Left": "left",
    "Right": "right",
    "BelowLeft": "bottom-left",
    "Below": "bottom",
    "BelowRight": "bottom-right",
}


@dataclass
class Labels:
    """The `label` and `labelScale` of a style, and the attribute to work out for them."""

    content: Json = field(default_factory=dict)
    computed: Computed | None = None
    lost: list[Loss] = field(default_factory=list)


def scales_json(scales: Scales) -> Json:
    """QGIS and GeoLeaf both name a scale by its denominator; zero means no limit."""
    widest, closest = scales
    return {"minScale": tidy(widest) or None, "maxScale": tidy(closest) or None}


def common(ranges: list[Scales]) -> Scales:
    """The scales at which at least one of these is seen."""
    widest = 0 if any(not s[0] for s in ranges) else max(s[0] for s in ranges)
    return widest, min(s[1] for s in ranges)


def _rules(
    rule: QgsRuleBasedLabeling.Rule, scales: Scales = (0, 0)
) -> Iterator[tuple[QgsRuleBasedLabeling.Rule, Scales]]:
    for child in rule.children():
        if child.active():
            limits = narrowed(scales, (child.minimumScale(), child.maximumScale()))
            yield child, limits
            yield from _rules(child, limits)


def labels_of(layer: QgsVectorLayer, slot: Slot, radius: float) -> Labels:
    """The labels a layer shows. `slot` takes a text QGIS works out,
    `radius` is that of its discs."""
    labeling, out = layer.labeling(), Labels()
    if not layer.labelsEnabled() or labeling is None:
        return out
    if isinstance(labeling, QgsVectorLayerSimpleLabeling):
        settings = labeling.settings()
        if not _is_drawn(layer.geometryType(), settings):
            return out
        root, scales = single_rule(settings), _own_scales(settings)
    elif isinstance(labeling, QgsRuleBasedLabeling):
        root = labeling.rootRule()
        shown = [(r, s) for r, s in _rules(root) if _is_drawn(layer.geometryType(), r.settings())]
        if not shown:
            return out
        settings = shown[0][0].settings()
        ranges = [narrowed(s, _own_scales(r.settings())) for r, s in shown]
        scales = common(ranges)
        _compare(shown, ranges, out.lost)
    else:
        out.lost.append(Loss("labeling", labeling.type()))
        return out
    out.lost.extend(_beyond(settings))
    texts = [r.filterExpression() for r, _ in _rules(root)]
    texts += [label_expression(r.settings()) for r, _ in _rules(root) if r.settings()]
    out.lost.extend(follows_the_map(texts))
    simple = isinstance(labeling, QgsVectorLayerSimpleLabeling)
    attribute = _attribute(settings, layer.fields()) if simple else ""
    if attribute:
        out.lost.append(Loss("label-wrap"))
    else:
        out.computed = LabelText(slot, root, partial(_is_drawn, layer.geometryType()))
    out.content["label"] = _look(settings, attribute or slot.name, out.lost)
    _place(layer, settings, radius, out)
    if any(scales):
        out.content["labelScale"] = scales_json(scales)
    return out


def _is_drawn(kind: Qgis.GeometryType, settings: QgsPalLayerSettings | None) -> bool:
    if settings is None or not settings.drawLabels:
        return False
    return not (kind == Qgis.GeometryType.Line and settings.placement.name in _NOT_ON_LINES)


def _own_scales(settings: QgsPalLayerSettings) -> Scales:
    if not settings.scaleVisibility:
        return 0, 0
    return settings.minimumScale, settings.maximumScale


def _compare(
    shown: list[tuple[QgsRuleBasedLabeling.Rule, Scales]], ranges: list[Scales], lost: list[Loss]
) -> None:
    """The look and the scales of the first rule stand for all."""
    first = _look(shown[0][0].settings(), "", [])
    for rule, _ in shown[1:]:
        if _look(rule.settings(), "", []) != first:
            lost.append(Loss("label-rule-look", rule.description() or rule.filterExpression()))
    if len(set(ranges)) > 1:
        lost.append(Loss("label-rule-scale"))


def _attribute(settings: QgsPalLayerSettings, fields: QgsFields) -> str:
    """The attribute that already holds the text of the labels, if there is one."""
    kind = plain_field(settings.fieldName, fields) if settings.isExpression else None
    if not settings.isExpression and fields.indexOf(settings.fieldName) >= 0:
        kind = fields.at(fields.indexOf(settings.fieldName))
    reworked = (
        settings.useSubstitutions
        or settings.formatNumbers
        or settings.wrapChar
        or settings.autoWrapLength > 0
        or settings.format().capitalization() != QgsStringUtils.Capitalization.MixedCase
    )
    if kind is None or reworked:
        return ""
    if kind.type() not in _AS_IS:  # QGIS has its own way to write a decimal number or a date
        return ""
    return str(kind.name())


def _look(settings: QgsPalLayerSettings, attribute: str, lost: list[Loss]) -> Json:
    text = settings.format()
    out: Json = {"enabled": True, "visibleByDefault": True, "field": attribute}
    size = pixels_of(text.size(), text.sizeUnit(), lost)
    if size is not None:
        points = tidy(size * _PT_PER_PX)
        out["font"] = {"sizePt": min(_MAX_PT, max(1, points))}
        if points > _MAX_PT:
            lost.append(Loss("label-size", f"{points:g} pt"))
    out["color"] = text.color().name()
    out["opacity"] = tidy(text.color().alphaF() * text.opacity())
    halo = text.buffer()
    if halo.enabled():
        out["buffer"] = {"enabled": True, "color": halo.color().name()}
        width = pixels_of(halo.size(), halo.sizeUnit(), lost)
        if width is not None:
            out["buffer"]["sizePx"] = tidy(width)
    return out


def _beyond(settings: QgsPalLayerSettings) -> list[Loss]:
    """What the labels of GeoLeaf do not have."""
    text = settings.format()
    font = text.font()
    styles = [
        word
        for word, on in (
            (text.namedStyle(), text.namedStyle() not in ("", "Regular", "Normal", "Book")),
            ("underline", font.underline()),
            ("strikeout", font.strikeOut()),
        )
        if on
    ]
    halo, place = text.buffer(), settings.placementSettings()
    limited = settings.limitNumLabels or settings.fitInPolygonOnly or settings.fontLimitPixelSize
    checks = {
        "label-data-defined": settings.dataDefinedProperties().hasActiveProperties()
        or text.dataDefinedProperties().hasActiveProperties(),
        "label-background": text.background().enabled(),
        "label-shadow": text.shadow().enabled(),
        "label-callout": settings.callout() is not None and settings.callout().enabled(),
        "label-html": text.allowHtmlFormatting(),
        "label-geometry": settings.geometryGeneratorEnabled,
        "label-limits": limited or settings.thinningSettings().minimumFeatureSize() > 0,
        "label-rotation": bool(settings.angleOffset),
        "label-halo-opacity": halo.enabled() and halo.opacity() * halo.color().alphaF() < 1,
        "label-spacing": bool(font.letterSpacing() or font.wordSpacing()),
        "label-vertical": text.orientation() != Qgis.TextOrientation.Horizontal,
        "label-mask": text.mask().enabled(),
        "label-blend": text.blendMode() != QPainter.CompositionMode.CompositionMode_SourceOver,
        "label-overlap": place.overlapHandling() != Qgis.LabelOverlapHandling.PreventOverlap,
    }
    named = Loss("label-font", " ".join([font.family(), *styles]).strip())
    return [named, *(Loss(kind) for kind, on in checks.items() if on)]


def _place(
    layer: QgsVectorLayer, settings: QgsPalLayerSettings, radius: float, out: Labels
) -> None:
    """Where the label goes: GeoLeaf sets it at one side of a point, and flat on the rest."""
    kind, placement = layer.geometryType(), settings.placement.name
    if kind == Qgis.GeometryType.Line:
        out.lost.append(Loss("label-line", placement))
        return
    if kind == Qgis.GeometryType.Polygon:
        if QgsWkbTypes.isMultiType(layer.wkbType()) and not settings.labelPerPart:
            out.lost.append(Loss("label-parts"))
        if placement in ("Line", "PerimeterCurved", "OutsidePolygons"):
            out.lost.append(Loss("label-placement", placement))
        return
    side = ""
    if placement in _AROUND:
        side, distance = "right", pixels_of(settings.dist, settings.distUnits, out.lost) or 0
        from_symbol = settings.offsetType
        distance += radius if from_symbol == Qgis.LabelOffsetType.FromSymbolBounds else 0
        out.lost.append(Loss("label-placement", placement))
    elif placement == "OverPoint":
        side = _QUADRANT.get(settings.quadOffset.name, "")
        moved = (settings.xOffset, settings.yOffset)
        distance = max(abs(pixels_of(v, settings.offsetUnits, out.lost) or 0) for v in moved)
        if any(moved) and not side:
            out.lost.append(Loss("label-placement", "offset"))
    if side:
        out.content["label"]["offset"] = {"placement": side, "distancePx": max(1, tidy(distance))}
