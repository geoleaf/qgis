# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads what the layers of a project are, and every named style they carry.

The project is never touched, nor its sources opened again: a style is read on an empty layer
that has the same attributes, so a style of a remote service costs no request.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsMapLayer,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtXml import QDomDocument

from ..profile.build import Bounds
from ..profile.json_text import Json
from ..profile.paths import identifier, layer_data_dir
from ..profile.spec import (
    FLATGEOBUF,
    GEOJSON,
    IMAGE,
    SERVED,
    LayerLink,
    LayerSpec,
    Loss,
    StyleLink,
    StyleSpec,
)
from .computed import Computed
from .dates import dates_of
from .form import attributes_of, credits_of
from .services import RefusedError, features_of, image_config, is_served_image
from .style import Reading, read_style

WGS84 = "EPSG:4326"
FGB_FEATURES = 100_000
"""What the plugin of GeoLeaf reads of a file that sets no limit: the rest would be dropped."""
_GEOMETRY = {
    Qgis.GeometryType.Point: "point",
    Qgis.GeometryType.Line: "polyline",
    Qgis.GeometryType.Polygon: "polygon",
}


class LayerMissingError(Exception):
    """A layer the profile takes from QGIS is not in the project, or cannot be read."""

    def __init__(self, layer: str) -> None:
        super().__init__(layer)
        self.layer = layer


def is_exportable(layer: QgsMapLayer | None) -> bool:
    """Whether a layer can go out: features to draw on a map, or an image a service gives."""
    return is_served_image(layer) or (
        isinstance(layer, QgsVectorLayer)
        and layer.isValid()
        and layer.geometryType() in _GEOMETRY
        and layer.crs().isValid()
    )


def style_names(layer: QgsVectorLayer) -> list[str]:
    """The named styles, the current one first. Names are read: QGIS translates its default."""
    manager = layer.styleManager()
    current = manager.currentStyle()
    return sorted(manager.styles(), key=lambda name: name != current)


def _style_document(layer: QgsVectorLayer, name: str) -> QDomDocument:
    manager = layer.styleManager()
    document = QDomDocument()
    if name == manager.currentStyle():
        layer.exportNamedStyle(document)
    else:
        document.setContent(manager.style(name).xmlData())
    return document


def stand_in(layer: QgsVectorLayer, name: str) -> QgsVectorLayer:
    """An empty layer with the attributes and one named style of a layer."""
    kind = QgsWkbTypes.displayString(layer.wkbType())
    kind = {"Unknown": "", "": ""}.get(kind, kind) or _GEOMETRY[layer.geometryType()]
    copy = QgsVectorLayer(kind.replace("polyline", "linestring"), layer.name(), "memory")
    copy.setCrs(layer.crs())
    copy.dataProvider().addAttributes(layer.fields().toList())
    copy.updateFields()
    copy.importNamedStyle(_style_document(layer, name))
    if name == layer.styleManager().currentStyle() and layer.renderer() is not None:
        copy.setRenderer(layer.renderer().clone())  # QGIS does not write one without any class
    return copy


def geometry_of(layer: QgsVectorLayer) -> str:
    """The geometry of a layer as GeoLeaf names it."""
    return _GEOMETRY.get(layer.geometryType(), "")


def style_links(names: Iterable[str], held: Sequence[StyleLink] = ()) -> tuple[StyleLink, ...]:
    """The styles by name, in order, each keeping the identifier it already has."""
    known = {s.name: s.id for s in held}
    out: list[StyleLink] = []
    for name in names:
        taken = [*known.values(), *(s.id for s in out)]
        out.append(StyleLink(name, known.get(name) or identifier(name, taken)))
    return tuple(out)


def styles_held(layer: QgsVectorLayer, links: Sequence[StyleLink]) -> list[StyleLink]:
    """The chosen styles that QGIS still has, or the current one in the place of the first."""
    names = layer.styleManager().styles()
    held = [link for link in links if link.name in names]
    return held or [StyleLink(layer.styleManager().currentStyle(), links[0].id)]


def styles_gone(layer: QgsVectorLayer, links: Sequence[StyleLink]) -> list[Loss]:
    """The chosen styles that QGIS no longer has."""
    names = layer.styleManager().styles()
    return [Loss("style-gone", link.name) for link in links if link.name not in names]


def read_styles(
    layer: QgsVectorLayer,
    links: Sequence[StyleLink],
    icons: bool = True,
    why: str = "icons-taxonomy",
) -> list[tuple[StyleLink, Reading]]:
    """The chosen styles; one that QGIS no longer has is left out, and the current one stands for
    them all when none is left. Icons go out for one style only: GeoLeaf ties them to the layer;
    `icons` is false for a profile that has a taxonomy of its own, or for the reason `why` names."""
    held = styles_held(layer, links)
    alone = len(held) == 1
    out = [
        (link, read_style(stand_in(layer, link.name), link.id, icons and alone)) for link in held
    ]
    for _, reading in out:
        if reading.has_icons and not (icons and alone):
            reason = Loss("icons-one-style") if icons else Loss(why)
            reading.lost = (*reading.lost, reason)
    return out


def read_link(
    layer: QgsVectorLayer, link: LayerLink, icons: bool
) -> tuple[LayerLink, list[tuple[StyleLink, Reading]]]:
    """How a layer goes out, and its styles. Features read at their service gain no attribute, so
    no icon; they are copied when a style cannot do without a computed one."""
    if link.format == SERVED:
        read = read_styles(layer, link.styles, icons=False, why="icons-served")
        if _address(layer) and not any(reading.computed for _, reading in read):
            return link, read
        link = replace(link, format=GEOJSON)
    return link, read_styles(layer, link.styles, icons)


def data_file(layer_id: str, link: LayerLink) -> str:
    """The path of the data of a layer in the profile."""
    suffix = "fgb" if link.format == FLATGEOBUF else "geojson"
    return f"{layer_data_dir(layer_id)}/{layer_id}.{suffix}"


@dataclass(frozen=True)
class Place:
    """Where a layer goes: its rank in the stack, whether the profile can take its icons, and its
    section in the list of layers."""

    rank: int = 1
    icons: bool = True
    section: str = ""


@dataclass(frozen=True)
class Described:
    """A layer as the profile will hold it, how it goes out, and the attributes its data has to
    add."""

    spec: LayerSpec
    link: LayerLink
    computed: tuple[Computed, ...] = ()


def _describe_image(
    layer: QgsRasterLayer, layer_id: str, link: LayerLink, place: Place
) -> Described:
    config, lost = image_config(layer)
    spec = LayerSpec(
        layer_id,
        layer.name(),
        "",
        (),
        config,
        place.rank,
        section=place.section,
        lost=lost,
    )
    return Described(spec, link)


def describe(layer: QgsMapLayer, layer_id: str, link: LayerLink, place: Place) -> Described:
    """The layer as the profile will hold it, its data left out."""
    if link.format == IMAGE:
        return _describe_image(layer, layer_id, link, place)
    link, read = read_link(layer, link, place.icons)
    computed = tuple(c for _, reading in read for c in reading.computed)
    attributes, lost = attributes_of(layer, link.fields)
    config = _data(layer, layer_id, link)
    if attributes:
        config["attributes"] = attributes
    dates, undated = dates_of(layer)
    if dates:
        config["time"] = dates
    icons = read[0][1].icons
    if icons:
        config["showIconsOnMap"] = True
    spec = LayerSpec(
        layer_id,
        layer.name(),
        _GEOMETRY[layer.geometryType()],
        tuple(StyleSpec(s.id, s.name, r.content, r.lost) for s, r in read),
        config,
        place.rank,
        icons,
        place.section,
        (*styles_gone(layer, link.styles), *lost, *undated),
    )
    return Described(spec, link, computed)


def _address(layer: QgsVectorLayer) -> Json | None:
    try:
        found = features_of(layer)
    except RefusedError:
        return None
    return dict(found.data) if found else None


def _data(layer: QgsVectorLayer, layer_id: str, link: LayerLink) -> Json:
    """Where GeoLeaf reads the features of a layer."""
    if link.format == SERVED:
        return {"data": _address(layer)}
    path = data_file(layer_id, link)
    if link.format == FLATGEOBUF:
        count = layer.featureCount()
        limit = {"limit": count} if count > FGB_FEATURES else {}
        config: Json = {"plugin": "flatgeobuf", "data": {"url": path, **limit}}
    else:
        config = {"data": {"directory": "data", "file": path.rsplit("/", 1)[-1]}}
    config["data"].update(credits_of(layer))
    return config


def to_wgs84(layer: QgsMapLayer, project: QgsProject) -> QgsCoordinateTransform:
    return QgsCoordinateTransform(layer.crs(), QgsCoordinateReferenceSystem(WGS84), project)


def extent_of(layers: Iterable[QgsMapLayer], project: QgsProject) -> Bounds | None:
    """The extent of these layers in degrees, `None` when none has any."""
    whole = QgsRectangle()
    for layer in layers:
        extent = layer.extent()
        if extent.isNull() or not extent.isFinite():
            continue
        try:
            box = to_wgs84(layer, project).transformBoundingBox(extent)
        except QgsCsException:
            continue
        if whole.isNull():
            whole = QgsRectangle(box)
        else:
            whole.combineExtentWith(box)
    return None if whole.isNull() else clamped(whole)


def clamped(box: QgsRectangle) -> Bounds:
    """An extent in degrees, kept to what a web map can show."""
    west, east = max(box.xMinimum(), -180.0), min(box.xMaximum(), 180.0)
    return west, max(box.yMinimum(), -85.0), east, min(box.yMaximum(), 85.0)
