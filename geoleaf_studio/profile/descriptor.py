# SPDX-License-Identifier: GPL-2.0-or-later
"""The settings descriptor: every parameter a profile file can hold, as GeoLeaf-JS generates it.

Forms and defaults come from it, so a key added there shows up here without a line of code.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from .draft import DefaultLookup
from .paths import CORE_DIR, LAYERS_DIR, PLUGINS_DIR, PROFILE_FILE, STYLES_DIR
from .pointer import MISSING, format_pointer

CONTRACT = Path(__file__).resolve().parent.parent / "contract"
FORMAT = 1
_CONFIG_DEPTH = 3
_STYLE_DEPTH = 4


class DescriptorError(ValueError):
    """The descriptor has a format this version does not read."""


@dataclass(frozen=True)
class Param:
    """One parameter. `key` is dotted, `[]` standing for each element of a collection."""

    key: str
    type: str
    widget: str
    help: str
    status: str
    default: Any = MISSING
    enum: tuple[Any, ...] = ()
    choices: tuple[Any, ...] = ()
    min: float | None = None
    max: float | None = None
    collection: str | None = None
    when: Mapping[str, list[Any]] = field(default_factory=dict)
    live: bool = False
    advanced: bool = False

    @property
    def pointer(self) -> str:
        """The JSON pointer of a key outside any collection."""
        return format_pointer(self.key.split("."))

    @property
    def in_collection(self) -> bool:
        return "[]" in self.key


@dataclass(frozen=True)
class Module:
    """A module: a capability of the core, or a plugin to install."""

    id: str
    origin: str
    params: tuple[Param, ...]


@dataclass(frozen=True)
class Descriptor:
    """The parameters of each file, and of each module."""

    files: Mapping[str, tuple[Param, ...]]
    modules: Mapping[str, Module]

    def params(self, path: str) -> tuple[Param, ...]:
        """The parameters of a file of a profile; none for a file it does not describe."""
        parts = path.split("/")
        folder = "/".join(parts[:-1])
        if folder == PLUGINS_DIR:
            module = self.modules.get(parts[-1].removesuffix(".json"))
            return module.params if module else ()
        name = path if path == PROFILE_FILE or folder == CORE_DIR else ""
        if parts[0] == LAYERS_DIR and len(parts) == _CONFIG_DEPTH:
            name = "layers/<id>/<id>_config.json"
        if parts[0] == LAYERS_DIR and len(parts) == _STYLE_DEPTH and parts[2] == STYLES_DIR:
            name = "layers/<id>/styles/<style>.json"
        return self.files.get(name, ())

    def defaults(self, path: str) -> DefaultLookup:
        """The defaults of a file, by pointer. A collection is written whole: it has none."""
        known = {
            p.pointer: p.default
            for p in self.params(path)
            if p.default is not MISSING and not p.in_collection
        }
        return lambda pointer: known.get(pointer, MISSING)


def _param(raw: Mapping[str, Any]) -> Param:
    renamed = {**raw, "enum": tuple(raw.get("enum", ())), "choices": tuple(raw.get("choices", ()))}
    return Param(**{k: v for k, v in renamed.items() if k in Param.__dataclass_fields__})


def _params(raw: Iterable[Mapping[str, Any]]) -> tuple[Param, ...]:
    """The parameters. An object or a list given as plain JSON while the keys of its elements are
    described is a collection like the others."""
    held = [_param(p) for p in raw]
    described = {p.key[: p.key.rindex("[]")] for p in held if p.in_collection}
    return tuple(
        replace(p, widget="collection", collection="map" if p.type == "object" else "list")
        if p.key in described and p.widget != "collection"
        else p
        for p in held
    )


def read_descriptor(raw: Mapping[str, Any]) -> Descriptor:
    """The descriptor from its JSON."""
    if raw.get("format") != FORMAT:
        raise DescriptorError(str(raw.get("format")))
    files = {name: _params(params) for name, params in raw["files"].items()}
    modules = {
        name: Module(name, m["origin"], _params(m["params"])) for name, m in raw["modules"].items()
    }
    return Descriptor(files, modules)


@lru_cache(maxsize=1)
def load_descriptor() -> Descriptor:
    """The descriptor embedded with the plugin, read once."""
    return read_descriptor(json.loads((CONTRACT / "descriptor.json").read_text(encoding="utf-8")))


def when_holds(param: Param, params: tuple[Param, ...], read: Callable[[str], Any]) -> bool:
    """Whether the schema accepts the key, given the discriminant nearest to it in the file."""
    keys, known = param.key.split("."), {p.key for p in params}
    for name, values in param.when.items():
        above = (".".join([*keys[:i], name]) for i in range(len(keys) - 1, 0, -1))
        nearest = next((key for key in above if key in known), None)
        if nearest is None or read(format_pointer(nearest.split("."))) not in values:
            return False
    return True
