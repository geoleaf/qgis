# SPDX-License-Identifier: GPL-2.0-or-later
"""Judges a profile as it will be written: schemas, module parameters, then the other checks."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .checks import (
    Assets,
    Files,
    check_addresses,
    check_extents,
    check_layer,
    check_layers,
    check_menu,
    check_names,
    check_start_view,
    check_weight,
)
from .clustering import check_clusters
from .descriptor import CONTRACT, Descriptor, Param
from .findings import Issue, Severity, error
from .json_text import Json
from .paths import CORE_DIR, LAYERS_DIR, PLUGINS_DIR, PROFILE_FILE, STYLES_DIR
from .pointer import MISSING, get_at, key_path, parse_pointer
from .schema import Checker, Finding, is_type, same

_CONFIG_DEPTH = 3
_STYLE_DEPTH = 4


@dataclass(frozen=True)
class Validation:
    """What was found: the errors block the output, the warnings do not."""

    issues: tuple[Issue, ...]

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]


def schema_of(path: str) -> str | None:
    """The schema that judges a file; `None` for one no schema describes."""
    if path == PROFILE_FILE:
        return "profile"
    parts = path.split("/")
    if "/".join(parts[:-1]) == CORE_DIR:
        return parts[-1].removesuffix(".json")
    if parts[0] != LAYERS_DIR:
        return None
    if len(parts) == _CONFIG_DEPTH:
        return "layer-config"
    return "style" if len(parts) == _STYLE_DEPTH and parts[2] == STYLES_DIR else None


@lru_cache(maxsize=16)
def checker(name: str) -> Checker | None:
    """The checker of a schema, compiled once."""
    path = CONTRACT / "schemas" / f"{name}.schema.json"
    return Checker(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None


def _issue(path: str, finding: Finding) -> Issue:
    keys = parse_pointer(finding.pointer)
    if finding.keyword == "required":
        keys = [*keys, finding.detail]
    return error(f"schema-{finding.keyword}", path, keys, finding.detail)


def check_schemas(files: Files) -> list[Issue]:
    """The refusals of the GeoLeaf schemas."""
    out: list[Issue] = []
    for path, document in files.items():
        name = schema_of(path)
        judge = checker(name) if name else None
        if judge is not None:
            out += [_issue(path, f) for f in judge.check(document)]
    return out


def _check_param(path: str, document: Json, param: Param) -> Issue | None:
    value: Any = get_at(document, key_path(param.pointer))
    if value is MISSING or value is None:
        return None
    keys = key_path(param.pointer)
    if not is_type(value, param.type):
        return error("type", path, keys, param.type)
    if param.enum and not any(same(value, v) for v in param.enum):
        return error("enum", path, keys, ", ".join(map(str, param.enum)))
    if is_type(value, "number"):
        if param.min is not None and value < param.min:
            return error("range", path, keys, param.min)
        if param.max is not None and value > param.max:
            return error("range", path, keys, param.max)
    return None


def check_modules(files: Files, descriptor: Descriptor) -> list[Issue]:
    """The parameters of each module, which no schema describes."""
    found = (
        _check_param(path, document, param)
        for path, document in files.items()
        if path.startswith(f"{PLUGINS_DIR}/")
        for param in descriptor.params(path)
        if not param.in_collection
    )
    return [issue for issue in found if issue is not None]


def validate(
    layers: list[str], files: Mapping[str, Json], assets: Assets, descriptor: Descriptor
) -> Validation:
    """Every finding on a profile, from its documents as written and its data files."""
    return Validation(
        (
            *check_schemas(files),
            *check_modules(files, descriptor),
            *check_names(files),
            *check_layers(files),
            *check_menu(files),
            *(i for layer in layers for i in check_layer(layer, files, assets)),
            *check_clusters(layers, files),
            *check_extents(layers, files, assets),
            *check_addresses(files),
            *check_weight(assets),
            *check_start_view(files, assets),
        )
    )
