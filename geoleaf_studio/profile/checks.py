# SPDX-License-Identifier: GPL-2.0-or-later
"""The checks no schema can make: references between files, identifiers, addresses, weight.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier); `make parity` compares the two.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

from .draft import DataAsset
from .findings import Issue, error, warning
from .inspect_data import extent_of, field_names, is_off_globe, summarize
from .json_text import UNSAFE_KEYS, Json, as_list, as_object, ordered
from .paths import (
    LAYERS_DIR,
    LAYERS_FILE,
    MENU_FILE,
    PROFILE_FILE,
    is_identifier,
    layer_config_path,
    layer_data_dir,
    layer_data_path,
    module_path,
)
from .pointer import get_at
from .source import flatgeobuf_path, is_address, plugins_required, source_families
from .url_policy import carries_key, has_user_info, mask_url

Files = Mapping[str, Json]
Assets = Mapping[str, DataAsset]
Keys = tuple[str | int, ...]
HEAVY_FILE = 10 * 1024 * 1024
HEAVY_PROFILE = 50 * 1024 * 1024
_ACTIVE = re.compile(r"(?:javascript|vbscript|data|file):", re.IGNORECASE)
_KEYED = re.compile(r"(?:https|wss)://", re.IGNORECASE)
_LEADING = "".join(map(chr, range(0x21)))


def _strings(value: Any, keys: Keys = ()) -> Iterator[tuple[str, Keys]]:
    if isinstance(value, str):
        yield value, keys
    elif isinstance(value, list):
        for rank, item in enumerate(value):
            yield from _strings(item, (*keys, rank))
    elif isinstance(value, dict):
        for key in ordered(value):
            yield from _strings(value[key], (*keys, key))


def check_addresses(files: Files) -> list[Issue]:
    """An active scheme, a user or a password is an error; `http:` and an access key are warnings.
    What is shown is masked."""
    out: list[Issue] = []
    for path, document in files.items():
        for raw, keys in _strings(document):
            # As a browser reads it: these characters are dropped from an address.
            text = re.sub(r"[\t\n\r]", "", raw).lstrip(_LEADING)
            if _ACTIVE.match(text):
                out.append(error("scheme", path, keys))
            elif has_user_info(text):
                out.append(error("credentials", path, keys, mask_url(text.strip())))
            elif text[:7].lower() == "http://":
                out.append(warning("http", path, keys, mask_url(text.strip())))
            elif _KEYED.match(text) and carries_key(text.strip()):
                out.append(warning("key", path, keys, mask_url(text.strip())))
    return out


def check_names(files: Files) -> list[Issue]:
    """A file named after a JavaScript prototype is left out of the bundle: never in silence."""
    names = ((path, path.rpartition("/")[2].removesuffix(".json")) for path in files)
    return [
        error("unsafe-id", path, (), name.removesuffix("_config"))
        for path, name in names
        if name.removesuffix("_config") in UNSAFE_KEYS
    ]


def _declared(layers_file: Json) -> Iterator[tuple[Any, Keys]]:
    for i, layer in enumerate(as_list(layers_file.get("layers"))):
        yield as_object(layer).get("id"), ("layers", i, "id")
    for t, template in enumerate(as_list(layers_file.get("layerTemplates"))):
        for i, instance in enumerate(as_list(as_object(template).get("instances"))):
            yield as_object(instance).get("id"), ("layerTemplates", t, "instances", i, "id")


def check_layers(files: Files) -> list[Issue]:
    """Each declared layer has a valid, unique identifier and its configuration file."""
    registry = as_object(files.get(LAYERS_FILE))
    out: list[Issue] = []
    seen: set[str] = set()
    for layer, keys in _declared(registry):
        if not is_identifier(layer):
            out.append(
                error("invalid-id", LAYERS_FILE, keys, layer if isinstance(layer, str) else "")
            )
        elif layer in seen:
            out.append(error("duplicate-id", LAYERS_FILE, keys, layer))
        else:
            seen.add(layer)
    for i, layer in enumerate(as_list(registry.get("layers"))):
        file = as_object(layer).get("configFile")
        if isinstance(file, str) and file not in files:
            out.append(error("missing", LAYERS_FILE, ("layers", i, "configFile"), file))
    return out


def _repeats(items: Any, keys: Keys, seen: set[str]) -> list[Issue]:
    """The functions a menu list gives a second place to. `seen` holds those already placed."""
    out: list[Issue] = []
    for i, item in enumerate(as_list(items)):
        name = as_object(item).get("function")
        if not isinstance(name, str):
            continue
        if name in seen:
            out.append(warning("menu-duplicate", MENU_FILE, (*keys, i, "function"), name))
        seen.add(name)
    return out


def check_menu(files: Files) -> list[Issue]:
    """What the schema of the menu cannot tell. The map drops the second place and goes on."""
    menu = files.get(MENU_FILE)
    if not menu:
        return []
    out: list[Issue] = []
    tabs: set[str] = set()
    placed: set[str] = set()
    for i, tab in enumerate(map(as_object, as_list(menu.get("tabs")))):
        name = tab.get("id")
        if isinstance(name, str):
            if name in tabs:
                out.append(warning("duplicate-id", MENU_FILE, ("tabs", i, "id"), name))
                continue
            tabs.add(name)
        out += _repeats(tab.get("items"), ("tabs", i, "items"), placed)
    out += _repeats(menu.get("main"), ("main",), placed)
    start = menu.get("defaultTab")
    if isinstance(start, str) and start not in tabs:
        out.append(warning("menu-default", MENU_FILE, ("defaultTab",), start))
    for area in ("bottom", "settings"):
        out += _repeats(menu.get(area), (area,), set())
    return out


def _file_of(layer: str, folder: Any, name: str) -> str | None:
    if is_address(name):
        return None
    directory = f"{folder}/" if isinstance(folder, str) and folder else ""
    return f"{LAYERS_DIR}/{layer}/{directory}{name}"


def _data_path(layer: str, config: Json) -> str | None:
    data = as_object(config.get("data"))
    name = data.get("file")
    if not isinstance(name, str) or not name or is_address(name):
        return None
    return layer_data_path(layer, data.get("directory", "data"), name)


def check_layer(layer: str, files: Files, assets: Assets) -> list[Issue]:
    """One source, its files present, its plugins named, its styles on attributes it has."""
    path = layer_config_path(layer)
    config = files.get(path)
    if config is None:
        return []
    out = [error("two-sources", path, ("data",))] if source_families(config) > 1 else []
    name = as_object(config.get("data")).get("file")
    if isinstance(name, str) and name.startswith("/"):
        out.append(warning("root-path", path, ("data", "file"), name))
    fgb, data = flatgeobuf_path(config), _data_path(layer, config)
    if fgb and fgb not in assets:
        out.append(error("missing", path, ("data", "url"), fgb))
    if data and data not in assets:
        out.append(error("missing", path, ("data", "file"), data))
    out += [warning("plugin", path, (), plugin) for plugin in plugins_required(config)]
    out += _check_title(path, config)
    return out + _check_styles(layer, config, files, _known_fields(layer, files, assets, data))


def _known_fields(layer: str, files: Files, assets: Assets, data: str | None) -> set[str] | None:
    summary = assets[data].summary if data and data in assets else None
    names = field_names(summary)
    if names is None:
        return None
    config = as_object(files.get(layer_config_path(layer)))
    joined = as_object(as_object(config.get("join")).get("fields"))
    # The value of the date on show goes by a name of its own, which no feature carries at first.
    dated = as_object(config.get("time")).get("as")
    return names | set(joined) | set(_counted(layer, files)) | {str(dated or "")}


def _counted(layer: str, files: Files) -> Iterator[str]:
    """The fields the spatial-join plugin writes on a layer once the map runs."""
    block = as_object(files.get(module_path("spatial-join")))
    if block.get("enabled") is False:
        return
    for join in map(as_object, as_list(block.get("joins"))):
        if join.get("contours") == layer:
            for spec in as_list(join.get("aggregates")):
                name = as_object(spec).get("as")
                if isinstance(name, str) and name:
                    yield name


def _bare(field: str) -> str:
    return field.removeprefix("properties.")


def _check_title(path: str, config: Json) -> list[Issue]:
    attributes = as_object(config.get("attributes"))
    title = attributes.get("titleField")
    if not isinstance(title, str) or not title:
        return []
    names = [as_object(f).get("field") for f in as_list(attributes.get("fields"))]
    if _bare(title) in {_bare(n) for n in names if isinstance(n, str)}:
        return []
    return [warning("title-field", path, ("attributes", "titleField"), title)]


def _check_styles(layer: str, config: Json, files: Files, known: set[str] | None) -> list[Issue]:
    path, styles = layer_config_path(layer), as_object(config.get("styles"))
    out: list[Issue] = []
    for i, entry in enumerate(as_list(styles.get("available"))):
        name = as_object(entry).get("file")
        target = (
            _file_of(layer, styles.get("directory", "styles"), name)
            if isinstance(name, str)
            else None
        )
        if target is None:
            continue
        if target not in files:
            out.append(error("missing", path, ("styles", "available", i, "file"), target))
        elif known is not None:
            out += _check_style_fields(target, files[target], known)
    first = styles.get("default")
    if isinstance(first, str) and first:
        target = _file_of(layer, styles.get("directory", "styles"), first)
        if target is not None and target not in files:
            out.append(warning("default-style", path, ("styles", "default"), target))
    return out


def style_fields(style: Json) -> Iterator[tuple[str, Keys]]:
    """The attributes a style reads, and where it names them."""
    named: list[tuple[Any, Keys]] = [
        (as_object(style.get("label")).get("field"), ("label", "field")),
        (as_object(style.get("classes")).get("field"), ("classes", "field")),
    ]
    for i, rule in enumerate(as_list(style.get("styleRules"))):
        when = as_object(as_object(rule).get("when"))
        named.append((when.get("field"), ("styleRules", i, "when", "field")))
    yield from ((_bare(field), keys) for field, keys in named if isinstance(field, str))


def _check_style_fields(path: str, style: Json, known: set[str]) -> list[Issue]:
    return [
        error("field", path, keys, get_at(style, [str(k) for k in keys]))
        for field, keys in style_fields(style)
        if field not in known
    ]


def check_extents(layers: list[str], files: Files, assets: Assets) -> list[Issue]:
    """The map converts no coordinates: data that is not in degrees is refused."""
    out: list[Issue] = []
    for layer in layers:
        path = layer_config_path(layer)
        config = files.get(path)
        if config is None:
            continue
        folder = f"{layer_data_dir(layer)}/"
        read: list[tuple[Keys, Json | None]] = [
            (("data", "file"), a.summary) for p, a in assets.items() if p.startswith(folder)
        ]
        if isinstance(config.get("inlineData"), dict):
            read.append((("inlineData",), summarize(config["inlineData"])))
        for keys, summary in read:
            box = extent_of(summary)
            if box and is_off_globe(box):
                corner = f"{round(box[0])}, {round(box[1])}"
                out.append(error("projected", path, keys, as_object(summary).get("crs") or corner))
    return out


def check_weight(assets: Assets) -> list[Issue]:
    """Weight never blocks: a heavy file and a heavy total are warnings."""
    out = [
        warning("heavy-file", a.path, (), a.size) for a in assets.values() if a.size > HEAVY_FILE
    ]
    total = sum(a.size for a in assets.values())
    if total > HEAVY_PROFILE:
        out.append(warning("heavy-profile", PROFILE_FILE, (), total))
    return out


def _start_extent(profile: Json) -> list[float] | None:
    bounds: Any = as_object(profile.get("map")).get("bounds")
    try:
        (south, west), (north, east) = bounds
    except (TypeError, ValueError):
        return None
    box = [west, south, east, north]
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in box)
    return box if numbers else None


def check_start_view(files: Files, assets: Assets) -> list[Issue]:
    """Warns when the map starts where none of the data is."""
    start = _start_extent(as_object(files.get(PROFILE_FILE)))
    boxes = [
        box
        for a in assets.values()
        if as_object(a.summary).get("count") != 0
        and (box := extent_of(a.summary))
        and not is_off_globe(box)
    ]
    if start is None or not boxes:
        return []
    west, south, east, north = start
    seen = any(west <= b[2] and b[0] <= east and south <= b[3] and b[1] <= north for b in boxes)
    return [] if seen else [warning("start-view", PROFILE_FILE, ("map", "bounds"))]
