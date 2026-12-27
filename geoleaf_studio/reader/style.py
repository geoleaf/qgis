# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads the style a QGIS layer currently draws, as a GeoLeaf style file.

The classes come from `classes`, their looks from `symbols`, the labels from `labels`. Here they
are put together, with what GeoLeaf takes once for the whole layer. Whatever does not go through
is reported as a `Loss`, never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from qgis.core import (
    Qgis,
    QgsFeatureRenderer,
    QgsNullSymbolRenderer,
    QgsPointDistanceRenderer,
    QgsSingleSymbolRenderer,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QPainter

from ..profile.json_text import Json
from ..profile.spec import Drawing, Icon, IconSet, Loss
from .classes import Classes, Drawn, classes_of, narrowed
from .computed import Computed, Constant, Slot
from .icons import drawing_of
from .labels import common, labels_of, scales_json
from .symbols import Look, fallback, hidden, look_of

_KIND = {
    Qgis.GeometryType.Point: QgsSymbol.SymbolType.Marker,
    Qgis.GeometryType.Line: QgsSymbol.SymbolType.Line,
    Qgis.GeometryType.Polygon: QgsSymbol.SymbolType.Fill,
}
_ONCE = ("lineCap", "lineJoin")
_EDGE = "circle-stroke-opacity"


@dataclass
class Reading:
    """A style as GeoLeaf takes it, the attributes to work out for it, and its icons."""

    content: Json
    lost: tuple[Loss, ...] = ()
    computed: tuple[Computed, ...] = ()
    icons: IconSet | None = None
    has_icons: bool = False
    """Whether some of its symbols could go out as icons, asked or not."""


@dataclass
class _Work:
    layer: QgsVectorLayer
    style: str
    icons: bool
    lost: list[Loss] = field(default_factory=list)
    computed: list[Computed] = field(default_factory=list)

    def slot(self, role: str) -> Slot:
        """A free name for an attribute worked out for this style."""
        name = f"gl_{role}_{self.style}"
        while self.layer.fields().indexOf(name) >= 0:
            name += "_"
        return Slot(name, self.style)


def read_style(layer: QgsVectorLayer, style: str, icons: bool = False) -> Reading:
    """What `layer` draws now. `style` is the identifier it gets in the profile; `icons` asks for
    the markers that are not discs to go out as icons, which GeoLeaf ties to a whole layer."""
    work = _Work(layer, style, icons)
    renderer: Any = layer.renderer()
    out, drawings, radius, scales, found = _drawn(renderer, work)
    if layer.hasScaleBasedVisibility():
        scales = narrowed(scales, (layer.minimumScale(), layer.maximumScale()))
    if any(scales):
        out["scaleConfig"] = scales_json(scales)
    labels = labels_of(layer, work.slot("label"), radius)
    out.update(labels.content)
    if labels.computed:
        work.computed.append(labels.computed)
    work.lost.extend([*labels.lost, *_beyond(layer)])
    return Reading(out, tuple(dict.fromkeys(work.lost)), tuple(work.computed), drawings, found)


# The disc under an icon: not seen, yet clicked, and without which the legend has no entry.
_UNDER = {"fillOpacity": 0.01, "weight": 0}
_Drawing = tuple[Json, IconSet | None, float, tuple[float, float], bool]


def _drawn(renderer: QgsFeatureRenderer | None, work: _Work) -> _Drawing:
    """The style, its icons, the radius of its discs, its scales, whether it has icons."""
    kind = _KIND[work.layer.geometryType()]
    if isinstance(renderer, QgsPointDistanceRenderer):
        work.lost.append(Loss("renderer", renderer.type()))
        renderer = renderer.embeddedRenderer()
    if isinstance(renderer, QgsNullSymbolRenderer):
        return {"style": hidden(kind)}, None, 0, (0, 0), False
    classes = _classes(renderer, work)
    if classes is None:
        work.lost.append(Loss("renderer", renderer.type() if renderer else ""))
        return {"style": fallback(kind)}, None, 0, (0, 0), False
    work.lost.extend(classes.lost)
    if not classes.drawn:
        return {"style": hidden(kind)}, None, 0, (0, 0), False
    looks = _looks(classes, work)
    found = any(look.icon is not None for look in looks)
    icons = None
    if work.icons and found:
        classes, icons = _with_icons(classes, renderer, work)
        looks = _looks(classes, work)
    for rank, look in enumerate(looks, 1):
        taken = icons is not None and any(i.value == str(rank) for i in icons.icons)
        work.lost.extend(x for x in look.lost if not (taken and x in look.spared))
        if taken:
            look.style.update(_UNDER)
    if classes.computed:
        work.computed.append(classes.computed)
    scales = _scales(classes.drawn, work.lost)
    out = _styled(classes, looks, kind, work)
    return out, icons, max(look.style.get("radius", 0) for look in looks), scales, found


def _classes(renderer: QgsFeatureRenderer | None, work: _Work) -> Classes | None:
    if isinstance(renderer, QgsSingleSymbolRenderer):
        return Classes([Drawn(work.layer.name(), renderer.symbol())], whole=True)
    if renderer is None:
        return None
    return classes_of(renderer, work.layer.fields(), work.slot("class"))


def _looks(classes: Classes, work: _Work) -> list[Look]:
    return [look_of(d.symbol, work.layer.opacity()) for d in classes.drawn]


def _with_icons(
    plain: Classes, renderer: QgsFeatureRenderer, work: _Work
) -> tuple[Classes, IconSet | None]:
    """The icons of the classes, which GeoLeaf finds by an attribute that names the class: a class
    told by a plain attribute gets a rank, and there may be fewer of them."""
    slot, classes = work.slot("class"), plain
    if plain.whole and len(plain.drawn) == 1:
        classes = replace(plain, computed=Constant(slot))
    elif plain.computed is None:
        classes = classes_of(renderer, work.layer.fields(), slot, True) or plain
    drawings: dict[int, Drawing] = {}
    for rank, look in enumerate(_looks(classes, work), 1):
        drawing = drawing_of(look.icon, work.layer.opacity()) if look.icon else None
        if drawing:
            drawings[rank] = drawing
            if drawing.blends:
                work.lost.append(Loss("icon-overlap", classes.drawn[rank - 1].label))
    if not drawings:
        return plain, None
    icons = tuple(Icon(str(r), classes.drawn[r - 1].label, d) for r, d in drawings.items())
    return classes, IconSet(slot.name, icons)


def _scales(drawn: list[Drawn], lost: list[Loss]) -> tuple[float, float]:
    """A rule of GeoLeaf has no scale of its own: the layer gets the ones they share."""
    ranges = [d.scales for d in drawn]
    whole = common(ranges)
    if len(set(ranges)) > 1:
        lost.extend(Loss("rule-scale", d.label) for d in drawn if d.scales != whole)
    return whole


def _styled(classes: Classes, looks: list[Look], kind: QgsSymbol.SymbolType, work: _Work) -> Json:
    styles = [dict(look.style) for look in looks]
    _shared(styles)
    if len(styles) == 1 and classes.whole:
        return {"style": styles[0], "legend": {"label": classes.drawn[0].label}}
    base = hidden(kind)
    _once(base, styles, classes.whole, work.lost)
    rules: list[Json] = [{"when": when, "style": hidden(kind)} for when in classes.guards]
    for rank, (drawn, style) in enumerate(zip(classes.drawn, styles, strict=True), 1):
        by_rank = {"field": work.slot("class").name, "operator": "==", "value": rank}
        rule: Json = {"when": drawn.when or by_rank, "style": style}
        if drawn.label:
            rule["legend"] = {"label": drawn.label}
        rules.append(rule)
    return {"style": base, "styleRules": rules}


def _shared(styles: list[Json]) -> None:
    """What GeoLeaf draws for all classes as soon as one has it: a hatch, the edge of a disc."""
    if any("hatch" in s for s in styles):
        for style in styles:
            if style.get("fillOpacity"):
                style.setdefault("hatch", _full(style))
    see_through = [s for s in styles if "radius" in s and s.get("weight") and s["opacity"] < 1]
    if see_through:
        for style in styles:
            style["paint"] = {_EDGE: style.get("opacity", 1)}


def _full(style: Json) -> Json:
    """A plain fill as a hatch without gaps: beside a hatched class, a fill is not drawn.

    Upright lines as wide as their spacing: they meet without overlapping, and the legend, which
    knows neither the angle nor the horizontal lines, fills its box with them too."""
    return {
        "enabled": True,
        "type": "diagonal",
        "angleDeg": 0,
        "spacingPx": 2,
        "stroke": {
            "color": style.get("fillColor", "#000000"),
            "opacity": style.get("fillOpacity", 0),
            "widthPx": 2,
        },
        "renderMode": "pattern_only",
    }


def _once(base: Json, styles: list[Json], whole: bool, lost: list[Loss]) -> None:
    """What GeoLeaf takes from the default style only: the ends of the lines, the casing."""
    for key in _ONCE:
        found = {s.get(key) for s in styles}
        if len(found) == 1 and None not in found:
            base[key] = styles[0][key]
        elif len(found) > 1:
            lost.append(Loss("line-ends"))
    casings = [(s.get("casing"), s.get("weight")) for s in styles]
    if not any(casing for casing, _ in casings):
        return
    if whole and all(c == casings[0] for c in casings):
        base["casing"], base["weight"] = casings[0]
        return
    lost.append(Loss("casing-by-class"))
    for style in styles:
        style.pop("casing", None)


def _beyond(layer: QgsVectorLayer) -> list[Loss]:
    """What belongs to the layer in QGIS and has no place in a GeoLeaf style."""
    renderer = layer.renderer()
    plain = QPainter.CompositionMode.CompositionMode_SourceOver
    checks = {
        "blend-mode": layer.blendMode() != plain or layer.featureBlendMode() != plain,
        "diagrams": layer.diagramsEnabled(),
        "draw-order": bool(renderer and renderer.orderByEnabled()),
        "reference-scale": bool(renderer and renderer.referenceScale() > 0),
    }
    out = [Loss(kind) for kind, on in checks.items() if on]
    effect = renderer.paintEffect() if renderer else None
    if effect is not None and effect.enabled():
        effects = effect.effectList() if effect.type() == "effectStack" else [effect]
        names = [e.type() for e in effects if e.enabled() and e.type() != "drawSource"]
        out.extend(Loss("effect", name) for name in names)
    return out
