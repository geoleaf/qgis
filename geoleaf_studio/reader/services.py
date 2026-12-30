# SPDX-License-Identifier: GPL-2.0-or-later
"""The layers QGIS reads from a service, as the address GeoLeaf will read.

An address is published with the profile: one that carries a password or an access key never goes
out, and no message repeats it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from qgis.core import (
    Qgis,
    QgsDataSourceUri,
    QgsMapLayer,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QPainter

from ..profile.json_text import Json
from ..profile.spec import BASEMAP, IMAGE, Loss
from ..profile.url_policy import check_url, secret_names
from .dates import dates_of_image
from .form import credits_of
from .units import tidy

MERCATOR = frozenset({"EPSG:3857", "EPSG:900913", "EPSG:102100", "EPSG:102113"})
MAX_FEATURES = 10_000
"""What GeoLeaf reads of a feature service that sets no limit."""
_LOOPBACK = re.compile(r"http://(?:127\.0\.0\.1|localhost)(?=[:/])", re.IGNORECASE)
_PLACES = re.compile(r"\{([^}]*)\}")
_XYZ = {"x", "y", "z"}
_OGC = frozenset({"service", "request", "version"})
_WHOLE_WORLD = 295_829_355.45  # the scale of zoom 0, at the 96 dpi CSS assumes
_LAST_ZOOM = 22
_Mode = QPainter.CompositionMode
_BLENDS = {
    _Mode.CompositionMode_Multiply: "multiply",
    _Mode.CompositionMode_Screen: "screen",
    _Mode.CompositionMode_Overlay: "overlay",
    _Mode.CompositionMode_Darken: "darken",
    _Mode.CompositionMode_Lighten: "lighten",
    _Mode.CompositionMode_ColorDodge: "color-dodge",
    _Mode.CompositionMode_ColorBurn: "color-burn",
    _Mode.CompositionMode_HardLight: "hard-light",
    _Mode.CompositionMode_SoftLight: "soft-light",
    _Mode.CompositionMode_Difference: "difference",
    _Mode.CompositionMode_Exclusion: "exclusion",
    _Mode.CompositionMode_Plus: "plus-lighter",
}


class RefusedError(Exception):
    """GeoLeaf cannot read this source, or its address must not be published; `why` is a code."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Picture:
    """A served image: its `data.raster` block, and what GeoLeaf does not take of it."""

    raster: Json
    lost: tuple[Loss, ...] = ()


@dataclass(frozen=True)
class Features:
    """A feature service: the `data` of its layer, and the address that shows what it answers."""

    data: Json
    probe: str
    names: tuple[str, ...] = field(default=())


def _guard(url: str, given: Mapping[str, Any]) -> str:
    """The address, when it may be published."""
    if any(given.get(key) for key in ("username", "password", "authcfg")):
        raise RefusedError("credentials")
    if any(key.lower().endswith("authorization") for key in given):
        raise RefusedError("credentials")
    found = check_url(_LOOPBACK.sub("https://localhost", url))
    if found.refusal:
        raise RefusedError(
            {"scheme": "http", "credentials": "credentials"}.get(found.refusal, "address")
        )
    if found.key_names or secret_names(url):
        raise RefusedError("key")
    return url.strip()


def _joined(value: Any) -> str:
    return ",".join(value) if isinstance(value, list) else str(value or "")


def _without_ogc(url: str) -> tuple[str, list[tuple[str, str]]]:
    """A service address without its query, and what the query holds beyond the protocol."""
    head, _, query = url.partition("?")
    pairs = parse_qsl(query, keep_blank_values=True)
    return head, [(k, v) for k, v in pairs if k.lower() not in _OGC]


# Images


def _xyz(given: Mapping[str, Any]) -> Picture:
    url = str(given.get("url") or "")
    places = set(_PLACES.findall(url))
    upward = "-y" in places
    if places - {"-y"} | ({"y"} if upward else set()) != _XYZ:
        raise RefusedError("grid")
    raster: Json = {"kind": "xyz", "url": _guard(url.replace("{-y}", "{y}"), given)}
    if upward:
        raster["scheme"] = "tms"
    low, high = int(given.get("zmin") or 0), int(given.get("zmax") or _LAST_ZOOM)
    if low > 0:
        raster["minZoom"] = low
    if high < _LAST_ZOOM:
        raster["maxZoom"] = high
    return Picture(raster)


def _wmts(given: Mapping[str, Any]) -> Picture:
    if str(given.get("crs")).upper() not in MERCATOR:
        raise RefusedError("grid")
    raster: Json = {
        "kind": "wmts",
        "getCapabilitiesUrl": _guard(str(given.get("url") or ""), given),
        "layer": _joined(given.get("layers")),
        "tileMatrixSet": str(given["tileMatrixSet"]),
        "format": str(given.get("format") or "image/png"),
    }
    style = _joined(given.get("styles"))
    known = style in ("", "default", "normal")
    return Picture(raster, () if known else (Loss("service-style", style),))


def _wms(given: Mapping[str, Any]) -> Picture:
    url, more = _without_ogc(str(given.get("url") or ""))
    _guard(str(given.get("url") or ""), given)
    if more:  # GeoLeaf writes its own query after the address
        raise RefusedError("query")
    crs = str(given.get("crs") or "").upper()
    raster: Json = {
        "kind": "wms",
        "url": url,
        "layers": _joined(given.get("layers")),
        "format": str(given.get("format") or "image/png"),
        "legendUrl": "auto",
    }
    if raster["format"] == "image/jpeg":
        raster["transparent"] = False
    styles = _joined(given.get("styles"))
    if styles.strip(","):
        raster["styles"] = styles
    return Picture(raster, () if crs in MERCATOR else (Loss("service-crs", crs),))


def picture_of(layer: QgsRasterLayer) -> Picture:
    """The source of a served image; raises `RefusedError` for one GeoLeaf cannot read."""
    if layer.providerType() != "wms":
        raise RefusedError("local" if layer.providerType() == "gdal" else "provider")
    given = QgsProviderRegistry.instance().decodeUri("wms", layer.source())
    if given.get("type") == "xyz":
        found = _xyz(given)
    elif given.get("tileMatrixSet"):
        found = _wmts(given)
    else:
        found = _wms(given)
    if any(key.startswith("http-header:") for key in given):
        return Picture(found.raster, (*found.lost, Loss("service-headers")))
    return found


def why_refused(layer: QgsMapLayer | None) -> str | None:
    """Why a raster layer cannot go out, `""` when it can; `None` for a layer of another kind."""
    if not isinstance(layer, QgsRasterLayer):
        return None
    if not layer.isValid():
        return "invalid"
    try:
        picture_of(layer)
    except RefusedError as refused:
        return refused.why
    return ""


def is_served_image(layer: QgsMapLayer | None) -> bool:
    return why_refused(layer) == ""


def role_of_image(layer: QgsRasterLayer) -> str:
    """How an image goes out unless the user says otherwise: opaque tiles are a basemap."""
    raster = picture_of(layer).raster
    plain = layer.opacity() >= 1 and layer.blendMode() == _Mode.CompositionMode_SourceOver
    tiled = raster["kind"] in ("xyz", "wmts") and raster.get("scheme") != "tms"
    return BASEMAP if tiled and plain else IMAGE


def _look(layer: QgsRasterLayer) -> list[Loss]:
    """The corrections of colour QGIS makes to an image: GeoLeaf shows it as served."""
    light, hue = layer.brightnessFilter(), layer.hueSaturationFilter()
    changed = (
        (light.brightness(), light.contrast(), hue.saturation()) != (0, 0, 0)
        or light.gamma() != 1
        or hue.colorizeOn()
        or hue.invertColors()
        or hue.grayscaleMode().value != 0
    )
    return [Loss("image-colours")] if changed else []


def _zoom(scale: float) -> float:
    return tidy(min(max(math.log2(_WHOLE_WORLD / scale), 0), 24))


def image_config(layer: QgsRasterLayer) -> tuple[Json, tuple[Loss, ...]]:
    """The configuration of an image ranked among the layers."""
    found = picture_of(layer)
    raster, lost = dict(found.raster), [*found.lost, *_look(layer)]
    if layer.opacity() < 1:
        raster["opacity"] = tidy(layer.opacity(), 3)
    mode = layer.blendMode()
    if mode in _BLENDS:
        raster["blend"] = _BLENDS[mode]
    elif mode != _Mode.CompositionMode_SourceOver:
        lost.append(Loss("blend-mode"))
    if "maxZoom" in raster:
        lost.append(Loss("image-last-zoom", str(raster["maxZoom"])))
        raster["maxZoom"] += 1  # the last level still shows until the next one
    if layer.hasScaleBasedVisibility():
        if layer.minimumScale() > 0:
            raster["minZoom"] = max(raster.get("minZoom", 0), _zoom(layer.minimumScale()))
        if layer.maximumScale() > 0:
            raster["maxZoom"] = min(raster.get("maxZoom", 24), _zoom(layer.maximumScale()))
    dates, undated = dates_of_image(layer)
    config: Json = {"data": {"raster": raster, **credits_of(layer)}}
    return {**config, **({"time": dates} if dates else {})}, (*lost, *undated)


def basemap_entry(basemap: str, layer: QgsRasterLayer) -> tuple[Json, tuple[Loss, ...]]:
    """The entry of `basemaps.json` for an image."""
    found = picture_of(layer)
    raster, lost = dict(found.raster), [*found.lost, *_look(layer)]
    kind, credit = raster.pop("kind"), credits_of(layer)
    entry: Json = {"id": basemap, "label": layer.name()}
    if kind == "xyz":
        entry |= {"type": "tile", **{k: v for k, v in raster.items() if k != "scheme"}}
        if "scheme" in raster:
            lost.append(Loss("basemap-grid"))
    else:
        raster.pop("legendUrl", None)
        entry |= {"type": kind, kind: {"crs": "EPSG:3857", **raster} if kind == "wms" else raster}
    plain = layer.blendMode() == _Mode.CompositionMode_SourceOver
    lost += [Loss("basemap-opacity")] if layer.opacity() < 1 or not plain else []
    lost += [Loss("basemap-scale")] if layer.hasScaleBasedVisibility() else []
    lost += [Loss("basemap-dates")] if layer.temporalProperties().isActive() else []
    said = " — ".join(credit.values())
    return {**entry, **({"attribution": said} if said else {})}, tuple(lost)


# Features


def _plain(layer: QgsVectorLayer) -> bool:
    """Whether the layer shows what its source gives: no filter, join, computed or edited value."""
    origins = {layer.fields().fieldOrigin(i) for i in range(layer.fields().count())}
    return (
        origins <= {Qgis.FieldOrigin.Provider}
        and not layer.subsetString()
        and not layer.isEditable()
        and layer.geometryType() != Qgis.GeometryType.Null
    )


def _wfs(uri: QgsDataSourceUri) -> Features:
    head, more = _without_ogc(uri.param("url"))
    if uri.sql() or uri.param("sql") or uri.param("filter"):
        raise RefusedError("changed")
    asked = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": uri.param("typename"),
        "SRSNAME": "EPSG:4326",
        "OUTPUTFORMAT": "application/json",
    }
    url = f"{head}?{urlencode([*more, *asked.items()], quote_via=quote, safe=':/,')}"
    return Features({"dataUrl": url}, url)


def _ogc_api(uri: QgsDataSourceUri) -> Features:
    head, more = _without_ogc(uri.param("url"))
    if more or uri.param("filter"):
        raise RefusedError("query" if more else "changed")
    base, name = head.rstrip("/"), uri.param("typename")
    items = f"{base}/collections/{quote(name)}/items?limit={MAX_FEATURES}"
    return Features({"ogcApi": {"url": base, "collectionId": name}}, items)


def features_of(layer: QgsVectorLayer) -> Features | None:
    """The address of a feature service, `None` for a layer that has none; raises `RefusedError`
    when GeoLeaf cannot be given it."""
    kind = layer.providerType()
    uri = QgsDataSourceUri(layer.source())
    path = str(QgsProviderRegistry.instance().decodeUri("ogr", layer.source()).get("path") or "")
    if kind not in ("WFS", "OAPIF") and not (
        kind == "ogr" and urlsplit(path).scheme in ("http", "https")
    ):
        return None
    given = {"username": uri.username(), "password": uri.password(), "authcfg": uri.authConfigId()}
    _guard(path if kind == "ogr" else uri.param("url"), given)
    if not _plain(layer):
        raise RefusedError("changed")
    if kind == "ogr":
        found = Features({"dataUrl": path}, path)
    else:
        found = _wfs(uri) if kind == "WFS" else _ogc_api(uri)
    names = tuple(f.name() for f in layer.fields())
    return Features({**found.data, **credits_of(layer)}, found.probe, names)
