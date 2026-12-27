# SPDX-License-Identifier: GPL-2.0-or-later
"""Whether GeoLeaf will read a service, judged on what the service answers and not on what it says.

Features go out by address only when the answer is GeoJSON, whole, in degrees, with the attributes
of the layer, and open to other sites. In doubt they are copied. An image has no such way out: what
its service refuses is told.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import urlencode

from qgis.core import QgsMapLayer, QgsProject, QgsRasterLayer, QgsVectorLayer

from ..profile.findings import Issue, warning
from ..profile.json_text import Json, as_list, as_object
from ..profile.paths import BASEMAPS_FILE, layer_config_path
from ..profile.spec import BASEMAP, PICTURES, LayerLink
from .layers import extent_of
from .net import Answer, ask
from .services import Features, RefusedError, features_of, picture_of

_HALF = 20_037_508.342789
_MARGIN = 1.0  # degree
_CLOSE_ZOOM = 5
_POINT = 2


# Features


def _corners(value: Any) -> Iterator[tuple[float, float]]:
    if isinstance(value, list):
        if len(value) >= _POINT and all(isinstance(v, int | float) for v in value[:_POINT]):
            yield value[0], value[1]
            return
        for held in value:
            yield from _corners(held)


def _placed(features: list[Json], layer: QgsVectorLayer, project: QgsProject) -> bool:
    """Whether the features fall where QGIS draws the layer: some services swap the axes."""
    bounds = extent_of([layer], project)
    first = as_object(next((f.get("geometry") for f in features if f.get("geometry")), None))
    found = next(_corners(first.get("coordinates")), None)
    if bounds is None or found is None:
        return found is not None
    west, south, east, north = bounds
    across = west - _MARGIN <= found[0] <= east + _MARGIN
    return across and south - _MARGIN <= found[1] <= north + _MARGIN


def _judge(answer: Answer, layer: QgsVectorLayer, wanted: Features, project: QgsProject) -> str:
    """Why these features must be copied, `""` when their address will do."""
    if not answer.ok:
        return "silent"
    try:
        document = json.loads(answer.body)
    except (ValueError, RecursionError):
        return "not-json"
    held = [f for f in as_list(as_object(document).get("features")) if isinstance(f, dict)]
    if as_object(document).get("type") != "FeatureCollection" or not held:
        return "not-json"
    told = document.get("numberMatched")
    whole = max(layer.featureCount(), told if isinstance(told, int) else 0)
    reasons = {
        # A service may say that it does not know how many there are: then QGIS must.
        "partial": len(held) < whole or whole <= 0,
        "fields": not set(wanted.names) <= as_object(held[0].get("properties")).keys(),
        "misplaced": not _placed(held, layer, project),
        "cors": not answer.shared,
    }
    return next((why for why, true in reasons.items() if true), "")


# Images


def _tile(longitude: float, latitude: float, zoom: int) -> tuple[int, int]:
    lat = math.radians(max(min(latitude, 85), -85))
    side = 1 << zoom
    x = int((longitude + 180) / 360 * side)
    y = int((1 - math.asinh(math.tan(lat)) / math.pi) / 2 * side)
    return min(x, side - 1), min(y, side - 1)


def sample(raster: Json, longitude: float, latitude: float) -> str:
    """The address of one image of a source, around a place."""
    zoom = max(int(raster.get("minZoom", 0)), min(int(raster.get("maxZoom", 99)), _CLOSE_ZOOM))
    x, y = _tile(longitude, latitude, zoom)
    if raster["kind"] == "xyz":
        row = (1 << zoom) - 1 - y if raster.get("scheme") == "tms" else y
        places = {"{z}": zoom, "{x}": x, "{y}": row}
        url = str(raster["url"])
        for place, value in places.items():
            url = url.replace(place, str(value))
        return url
    if raster["kind"] == "wmts":
        return str(raster["getCapabilitiesUrl"])
    side = 2 * _HALF / (1 << zoom)
    west, north = x * side - _HALF, _HALF - y * side
    asked = {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": raster["layers"],
        "CRS": "EPSG:3857",
        "BBOX": f"{west},{north - side},{west + side},{north}",
        "WIDTH": 256,
        "HEIGHT": 256,
        "FORMAT": raster["format"],
        "TRANSPARENT": "TRUE",
        "STYLES": raster.get("styles", ""),
    }
    return f"{raster['url']}?{urlencode(asked)}"


def _trouble(answer: Answer, kind: str) -> str:
    if not answer.ok:
        return "service-silent"
    if kind != "wmts" and not answer.kind.startswith("image/"):
        return "service-answer"
    return "" if answer.shared else "cors"


class Probe:
    """Asks each service once, and remembers what it answered."""

    def __init__(self, project: QgsProject) -> None:
        self._project = project
        self._features: dict[tuple[str, str, str], str] = {}
        self._images: dict[str, str] = {}

    def forget(self) -> None:
        """Asks again from now on."""
        self._features.clear()
        self._images.clear()

    def copied_because(self, layer: QgsVectorLayer) -> str | None:
        """Why the features of a layer must be copied: `""` when their address will do, `None`
        when they come from no service."""
        try:
            wanted = features_of(layer)
        except RefusedError as refused:
            return refused.why
        if wanted is None:
            return None
        key = (layer.id(), wanted.probe, "\n".join(wanted.names))
        if key not in self._features:
            answer = ask({"": wanted.probe})[""]
            self._features[key] = _judge(answer, layer, wanted, self._project)
        return self._features[key]

    def look(self, links: Mapping[str, LayerLink], place: tuple[float, float]) -> list[Issue]:
        """What is wrong with the services of the images that go out, asked all together."""
        found: dict[str, tuple[LayerLink, QgsMapLayer, str, str]] = {}
        for i, link in links.items():
            layer = self._project.mapLayer(link.source)
            if link.format in PICTURES and isinstance(layer, QgsRasterLayer):
                raster = picture_of(layer).raster
                found[i] = (link, layer, sample(raster, *place), raster["kind"])
        # A service that failed may have come back since: it is asked again.
        asked = {i: url for i, (_, _, url, _) in found.items() if self._images.get(url) != ""}
        for i, answer in ask(asked).items():
            self._images[asked[i]] = _trouble(answer, found[i][3])
        out = []
        for i, (link, layer, url, _) in found.items():
            if self._images[url]:
                path = BASEMAPS_FILE if link.format == BASEMAP else layer_config_path(i)
                keys = ("basemaps", i) if link.format == BASEMAP else ("data", "raster")
                out.append(warning(self._images[url], path, keys, layer.name()))
        return out
