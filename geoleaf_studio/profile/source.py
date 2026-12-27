# SPDX-License-Identifier: GPL-2.0-or-later
"""Where a layer's data comes from, as the map picks it: the first family found wins.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import re

from .json_text import Json, as_object

_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
REALTIME_PLUGIN = "realtime-layer"
_TIMELINE_PLUGIN = "timeline"

SOURCE_POINTERS = (
    "/plugin",
    "/url",
    "/dataFile",
    "/data/directory",
    "/data/file",
    "/data/dataUrl",
    "/data/url",
    "/data/ogcApi",
    "/data/vectorTiles",
    "/data/raster",
    "/data/mapping",
    "/data/itemsPath",
    "/data/realtime",
    "/inlineData",
)


def is_address(name: str) -> bool:
    """Whether a file name is in fact an address, or rooted at the server."""
    return bool(_SCHEME.match(name)) or name.startswith("/")


def flatgeobuf_path(config: Json) -> str | None:
    """The profile file a FlatGeobuf layer reads, relative to the profile."""
    url = as_object(config.get("data")).get("url")
    if config.get("plugin") != "flatgeobuf" or not isinstance(url, str) or not url:
        return None
    return None if is_address(url) else url


def armed_tiles(data: Json) -> bool:
    """Whether vector tiles are declared and on; off, the layer loads its file."""
    return as_object(data.get("vectorTiles")).get("enabled") is True


def source_families(config: Json) -> int:
    """How many sources a layer declares; tiles and a file are one, the file standing in."""
    data = as_object(config.get("data"))
    return sum(
        (
            _named(config.get("plugin")),
            armed_tiles(data) or _named(data.get("file")),
            isinstance(data.get("ogcApi"), dict),
            isinstance(data.get("raster"), dict),
            _named(data.get("dataUrl")),
            isinstance(config.get("inlineData"), dict),
        )
    )


def plugins_required(config: Json) -> list[str]:
    """The GeoLeaf plugins a layer needs."""
    out = [config["plugin"]] if _named(config.get("plugin")) else []
    realtime = as_object(config.get("data")).get("realtime")
    if isinstance(realtime, dict) and realtime.get("enabled") is not False:
        out.append(REALTIME_PLUGIN)
    if isinstance(config.get("time"), dict):
        out.append(_TIMELINE_PLUGIN)
    return list(dict.fromkeys(out))


def plugins_of_basemaps(file: Json | None) -> list[str]:
    """The GeoLeaf plugins the basemaps need: the timeline, when one of them is dated."""
    entries = as_object(as_object(file).get("basemaps")).values()
    dated = any(isinstance(as_object(entry).get("time"), dict) for entry in entries)
    return [_TIMELINE_PLUGIN] if dated else []


def _named(value: object) -> bool:
    return isinstance(value, str) and value != ""
