# SPDX-License-Identifier: GPL-2.0-or-later
"""What a data file holds: its count, its extent, its attributes. Bounded, whatever the file.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

from .json_text import Json, as_list, as_object
from .schema import same

MAX_FIELDS = 200
MAX_VALUES = 50
_BOX = 4
_MAX_CRS = 64
_LON_LAT = re.compile(r"(?:CRS84|EPSG:.*:?4326)\Z", re.IGNORECASE)
Extent = tuple[float, float, float, float]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _positions(coordinates: Any) -> Iterator[tuple[float, float]]:
    if not isinstance(coordinates, list):
        return
    if len(coordinates) > 1 and _is_number(coordinates[0]) and _is_number(coordinates[1]):
        yield coordinates[0], coordinates[1]
        return
    for child in coordinates:
        yield from _positions(child)


def _geometry_positions(geometry: Json) -> Iterator[tuple[float, float]]:
    parts = geometry.get("geometries")
    if isinstance(parts, list):
        for part in parts:
            yield from _geometry_positions(as_object(part))
    else:
        yield from _positions(geometry.get("coordinates"))


def _crs(collection: Json) -> str | None:
    name = as_object(as_object(collection.get("crs")).get("properties")).get("name")
    if not isinstance(name, str) or not name.strip() or _LON_LAT.search(name.strip()):
        return None
    return name.strip()[:_MAX_CRS]


def summarize(collection: Json) -> Json:
    """The summary of a GeoJSON collection, as plain JSON."""
    features = [f for f in as_list(collection.get("features")) if isinstance(f, dict)]
    west = south = math.inf
    east = north = -math.inf
    types: dict[str, int] = {}
    fields: dict[str, list[Any]] = {}
    omitted: set[str] = set()
    for feature in features:
        geometry = as_object(feature.get("geometry"))
        kind = geometry.get("type")
        kind = kind if isinstance(kind, str) else "null"
        types[kind] = types.get(kind, 0) + 1
        for x, y in _geometry_positions(geometry):
            west, east = min(west, x), max(east, x)
            south, north = min(south, y), max(north, y)
        _tally(as_object(feature.get("properties")), fields, omitted)
    crs = _crs(collection)
    return {
        "count": len(as_list(collection.get("features"))),
        "bbox": [west, south, east, north] if west <= east else None,
        **({"crs": crs} if crs else {}),
        "geometryTypes": types,
        "fields": [{"name": n, "values": v} for n, v in fields.items()],
        "fieldsOmitted": len(omitted),
    }


def _tally(properties: Json, fields: dict[str, list[Any]], omitted: set[str]) -> None:
    for name, value in properties.items():
        if name not in fields and len(fields) >= MAX_FIELDS:
            omitted.add(name)
            continue
        held = fields.setdefault(name, [])
        fresh = value is not None and not isinstance(value, dict | list)
        if fresh and len(held) < MAX_VALUES and not any(same(value, v) for v in held):
            held.append(value)


def extent_of(summary: Json | None) -> Extent | None:
    """The extent a summary gives: west, south, east, north."""
    box = as_object(summary).get("bbox")
    if not isinstance(box, list) or len(box) != _BOX or not all(map(_is_number, box)):
        return None
    return (box[0], box[1], box[2], box[3])


def is_off_globe(extent: Extent) -> bool:
    """Whether an extent cannot be degrees: the map converts nothing, and would draw nothing."""
    west, south, east, north = extent
    return south < -90 or north > 90 or west < -360 or east > 360  # noqa: PLR2004


def field_names(summary: Json | None) -> set[str] | None:
    """The attributes of a file, or `None` when its summary cannot tell them all."""
    held = as_object(summary)
    if not held.get("count") or held.get("fieldsOmitted") or "fields" not in held:
        return None
    return {f["name"] for f in as_list(held["fields"])}
