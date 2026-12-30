# SPDX-License-Identifier: GPL-2.0-or-later
"""The form of a profile file, from the settings descriptor: which keys, with which field, and why
a key has none. No key is named here but those the plugin itself answers for.

After the studio of GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from .descriptor import Param, when_holds
from .draft import DraftFile, key_state
from .json_text import Json
from .paths import LAYERS_DIR, PROFILE_FILE
from .pointer import MISSING

_CONFIG_DEPTH = 3
_STYLE_DEPTH = 4
_DEPRECATED = frozenset({"legacy", "dead", "alias", "orphan", "broken"})
_STUDIO_KEYS = re.compile(r"Files\.|bundleFile\Z")
_NAME_KEYS = frozenset({"id", "label"})
_LAYER_KEYS = re.compile(r"id\Z|styles(\.|\Z)")
_SOURCE_KEYS = re.compile(r"data\.|inlineData\.|plugin\Z")
_CREDIT_KEYS = frozenset({"data.attribution", "data.licence"})
_ROOTED = frozenset(
    {
        "attributes.titleField",
        "attributes.fields[].field",
        "table.columns[].field",
        "table.searchFields",
        "table.defaultSort.field",
    }
)
"""Keys GeoLeaf reads from the root of a feature: `properties.<name>`."""
_BARE = frozenset(
    {
        "searchable.fields",
        "label.field",
        "classes.field",
        "proportional.field",
        "time.field",
        "time.start",
        "time.end",
        "styleRules[].when.field",
        "styleRules[].when.all[].field",
    }
)
"""Keys GeoLeaf reads among the attributes: the bare name."""


_ENTRY = "tabs[].items[]."


class Role(StrEnum):
    """What a form does with a key."""

    EDIT = "edit"
    NAMED = "named"  # the Project tab names the profile
    WRITTEN = "written"  # the plugin writes it: file lists, identifiers
    SOURCE = "source"  # the QGIS layer gives the data
    BARRED = "barred"  # another key of the file excludes it
    UNFIT = "unfit"  # does not apply to this kind of source


HIDDEN = frozenset({Role.SOURCE, Role.UNFIT})


@dataclass(frozen=True)
class Filter:
    """What the user asked to see."""

    query: str = ""
    modified: bool = False
    advanced: bool = False
    deprecated: bool = False


def is_deprecated(param: Param) -> bool:
    """Whether GeoLeaf no longer reads the key, or reads it under another name."""
    return param.status in _DEPRECATED


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


def matches(param: Param, touched: bool, wanted: Filter) -> bool:
    """Whether a key shows under a filter; every word of the search must be found."""
    if wanted.modified and not touched:
        return False
    if (param.advanced and not wanted.advanced) or (is_deprecated(param) and not wanted.deprecated):
        return touched
    held = _fold(f"{param.key} {param.help}")
    return all(word in held for word in _fold(wanted.query).split())


def _leaves(params: Iterable[Param]) -> list[Param]:
    """The keys to draw: one whose own keys are listed too is drawn by them."""
    held = list(params)
    keys = [p.key for p in held]
    return [
        p
        for p in held
        if p.widget == "collection" or not any(k.startswith(f"{p.key}.") for k in keys)
    ]


def with_blocks(params: tuple[Param, ...]) -> tuple[Param, ...]:
    """The keys of a file, a block of an element that the file describes at its root spelled out:
    the `style` of a rule has the fields of `style`. A key left out there has no default, it takes
    the value of the root."""
    out: list[Param] = []
    for param in params:
        out.append(param)
        name = param.key.rpartition("[].")[2]
        if param.in_collection and param.type == "object" and param.widget == "json":
            out += [
                replace(p, key=f"{param.key}{p.key[len(name) :]}", default=MISSING)
                for p in params
                if p.key.startswith(f"{name}.")
            ]
    return tuple(out) + _menu_entries(params)


def _menu_entries(params: tuple[Param, ...]) -> tuple[Param, ...]:
    """The entries of the bottom panel and of the settings menu: those of a tab, which the
    descriptor alone describes."""
    keys = {p.key for p in params}
    areas = [a for a in ("bottom", "settings") if a in keys and f"{a}[].function" not in keys]
    entry = [p for p in params if p.key.startswith(_ENTRY)]
    return tuple(replace(p, key=f"{a}[].{p.key[len(_ENTRY) :]}") for a in areas for p in entry)


def names_function(param: Param) -> bool:
    """Whether a key names a function of the menu."""
    return param.key.endswith("[].function")


def first_element(collection: Param, params: Iterable[Param]) -> Json:
    """What a new element of a list holds: the keys the menu cannot do without."""
    keys = {inner_key(collection, p) for p in elements(collection, params)}
    return {k: v for k, v in (("function", ""), ("items", [])) if k in keys}


def top_level(params: Iterable[Param]) -> list[Param]:
    """The keys of a file outside any collection."""
    return _leaves(p for p in params if not p.in_collection)


def elements(collection: Param, params: Iterable[Param]) -> list[Param]:
    """The keys of one element of a collection, written from the file as the descriptor does."""
    prefix = f"{collection.key}[]."
    inside = (p for p in params if p.key.startswith(prefix))
    return _leaves(p for p in inside if "[]" not in p.key[len(prefix) :])


def inner_key(collection: Param, param: Param) -> str:
    """The key of a parameter inside one element of its collection."""
    return param.key[len(f"{collection.key}[].") :]


def _bars(file: DraftFile) -> list[str]:
    """What the content of a style excludes: a `label` that is a name bars the label block, and
    `classes` bars `styleRules`, or the reverse."""
    out = ["label"] if isinstance(key_state(file, "/label").value, str) else []
    if key_state(file, "/classes").on:
        out.append("styleRules")
    elif key_state(file, "/styleRules").on:
        out.append("classes")
    return out


def role_of(param: Param, file: DraftFile, params: tuple[Param, ...]) -> Role:
    """What the form of a file does with one of its top-level keys."""
    depth = file.path.count("/") + 1 if file.path.startswith(f"{LAYERS_DIR}/") else 0
    if file.path == PROFILE_FILE:
        if param.key in _NAME_KEYS:
            return Role.NAMED
        return Role.WRITTEN if _STUDIO_KEYS.match(param.key) else Role.EDIT
    if depth == _STYLE_DEPTH:
        barred = any(param.key == b or param.key.startswith(f"{b}.") for b in _bars(file))
        return Role.WRITTEN if param.key == "id" else Role.BARRED if barred else Role.EDIT
    return _role_in_layer(param, file, params) if depth == _CONFIG_DEPTH else Role.EDIT


def _role_in_layer(param: Param, file: DraftFile, params: tuple[Param, ...]) -> Role:
    if _LAYER_KEYS.match(param.key):
        return Role.WRITTEN
    if param.when and not when_holds(param, params, lambda p: key_state(file, p).value):
        return Role.UNFIT
    given = _SOURCE_KEYS.match(param.key) and param.key not in _CREDIT_KEYS
    return Role.SOURCE if given else Role.EDIT


def names_for(key: str, names: Iterable[str]) -> list[str] | None:
    """The attributes to offer for a key, as GeoLeaf reads them there; `None` when the key names
    none. A name with a dot cannot be reached from the root of a feature."""
    if key in _ROOTED:
        return [f"properties.{name}" for name in names if "." not in name]
    return list(names) if key in _BARE else None


def is_scale(param: Param) -> bool:
    """Whether a number is the denominator of a scale."""
    return param.widget == "number" and param.key.endswith(("minScale", "maxScale"))


_SHAPES: dict[str, Callable[[Any], bool]] = {
    "text": lambda v: isinstance(v, str),
    "url": lambda v: isinstance(v, str),
    "color": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "checkbox": lambda v: isinstance(v, bool),
    "tags": lambda v: isinstance(v, list) and all(isinstance(x, str) and "\n" not in x for x in v),
}


def widget_for(param: Param, value: Any) -> str:
    """The field that can show a value: that of the descriptor, or JSON when the value held is not
    of its kind, so that nothing is lost."""
    if value is MISSING or (value is None and is_scale(param)):
        return param.widget
    if param.widget == "dropdown":
        return "dropdown" if value in param.enum else "json"
    if param.widget == "collection":
        kind = dict if param.collection == "map" else list
        held = value.values() if isinstance(value, dict) else value
        fits = isinstance(value, kind) and all(isinstance(x, dict) for x in held)
        return "collection" if fits else "json"
    fits_shape = _SHAPES.get(param.widget)
    return param.widget if fits_shape is not None and fits_shape(value) else "json"


def first_value(param: Param) -> Any:
    """What a key takes when it is switched on: its default, else an empty value of its kind."""
    usable = param.default is not MISSING and param.default is not None
    if usable and widget_for(param, param.default) == param.widget:
        return param.default
    if param.enum:
        return param.enum[0]
    empty: Json = {"checkbox": False, "tags": [], "number": param.min or 0, "collection": []}
    if param.widget == "color":
        return "#000000"
    if param.widget == "json" or param.collection == "map":
        return [] if param.type == "array" else {}
    return empty.get(param.widget, "")


def number(text: str, param: Param) -> int | float | None:
    """The number typed, `None` when it is none or out of the bounds of the key."""
    try:
        value = float(text.strip().replace(",", ".").replace("\u202f", ""))
    except ValueError:
        return None
    low = param.min is not None and value < param.min
    high = param.max is not None and value > param.max
    if low or high or not math.isfinite(value):
        return None
    return int(value) if value.is_integer() else value


def title_of(element: Json, fallback: str) -> str:
    """What an element of a collection is called in its list."""
    for key in ("label", "title", "name", "id", "field", "key", "value"):
        held = element.get(key)
        if isinstance(held, str) and held.strip():
            return held.strip()
    when = element.get("legend")
    held = when.get("label") if isinstance(when, dict) else None
    return held if isinstance(held, str) and held else fallback
