# SPDX-License-Identifier: GPL-2.0-or-later
"""The bundle of a profile: one document, so the application loads it in one request.

The key order is part of the output. After `profile-bundle` in GeoLeaf-JS (MIT, © 2026 Mattieu
Pottier): the same sources give the same bytes, which `make parity` checks.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .json_text import UNSAFE_KEYS, Json, as_list, as_object, ordered

VERSION = "1.0"
_SECTIONS = ("themes", "basemaps", "ui", "menu", "features", "mapping")
_MODULAR_SINCE = (1, 2)


def is_modular(profile: Json) -> bool:
    """Whether a profile spreads over files, by its manifest or its version."""
    if isinstance(profile.get("Files"), dict | list):
        return True
    version = profile.get("version")
    found = re.match(r"(\d+)\.(\d+)", str(version), re.ASCII) if version else None
    return found is not None and (int(found[1]), int(found[2])) >= _MODULAR_SINCE


def _sorted(bag: Mapping[str, Any]) -> Json:
    # JavaScript compares UTF-16 units, not code points.
    keys = sorted(bag, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
    return {k: bag[k] for k in keys if k not in UNSAFE_KEYS}


def _is_name(value: Any) -> bool:
    return isinstance(value, str) and value not in UNSAFE_KEYS


def _read(files: Mapping[str, Json], name: Any) -> Any:
    return files.get(name) if isinstance(name, str) and name else None


def _wanted_styles(styles: Json) -> dict[str, str]:
    wanted: dict[str, str] = {}
    for entry in map(as_object, as_list(styles.get("available"))):
        file, style = entry.get("file"), entry.get("id")
        if isinstance(file, str):
            wanted[style if isinstance(style, str) else file.removesuffix(".json")] = file
    default = styles.get("default")
    if isinstance(default, str) and default not in wanted.values():
        wanted[default.removesuffix(".json")] = default
    return wanted


def _layer_styles(layer: Any, styles: Any, files: Mapping[str, Json]) -> Json:
    if not isinstance(layer, str) or not layer or not isinstance(styles, dict):
        return {}
    folder = styles.get("directory")
    folder = folder if isinstance(folder, str) else "styles"
    found = {
        style: files.get(f"layers/{layer}/{folder}/{name}")
        for style, name in _wanted_styles(styles).items()
    }
    return _sorted({k: v for k, v in found.items() if v is not None})


def _templated(layers_file: Json) -> Iterable[tuple[Any, Any]]:
    for template in map(as_object, as_list(layers_file.get("layerTemplates"))):
        styles = as_object(template.get("template")).get("styles")
        for instance in as_list(template.get("instances")):
            yield as_object(instance).get("id"), styles


def assemble(profile: Json, profile_id: str, files: Mapping[str, Json]) -> Json | None:
    """The bundle of a modular profile, `None` for any other. A file missing is left out."""
    if not is_modular(profile):
        return None
    manifest = as_object(profile.get("Files"))
    out: Json = {"_bundleVersion": VERSION, "_profileId": profile_id}
    for section in _SECTIONS:
        document = _read(files, manifest.get(f"{section}File"))
        if document is not None:
            out[section] = document
    declared = as_object(manifest.get("modules"))
    modules = {m: _read(files, declared[m]) for m in ordered(declared)}
    modules = {m: c for m, c in modules.items() if c is not None}
    if modules:
        out["modules"] = modules
    layers_file = _read(files, manifest.get("layersFile"))
    if layers_file is None:
        return out
    out["layersFile"] = layers_file
    static = [
        la
        for la in map(as_object, as_list(layers_file.get("layers")))
        if isinstance(la.get("configFile"), str) and _is_name(la.get("id"))
    ]
    configs = {la["id"]: files.get(la["configFile"]) for la in static}
    configs = {i: c for i, c in configs.items() if c is not None}
    if configs:
        out["layerConfigs"] = configs
    wanted = [(la["id"], as_object(configs.get(la["id"])).get("styles")) for la in static]
    documents: Json = {}
    for layer, styles in (*wanted, *_templated(layers_file)):
        found = _layer_styles(layer, styles, files)
        if found:
            documents[layer] = found
    if documents:
        out["layerStyleDocuments"] = _sorted(documents)
    return out
