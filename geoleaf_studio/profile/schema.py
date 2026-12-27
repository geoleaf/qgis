# SPDX-License-Identifier: GPL-2.0-or-later
"""A JSON Schema (draft-07) checker, limited to what the GeoLeaf schemas use.

QGIS ships no such library. This one is closed on purpose: a keyword it does not know raises, so
a newer contract can never be half-checked in silence. `tools/parity.mjs` compares its verdicts
with those of AJV, the checker of GeoLeaf-JS.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

Schema = Mapping[str, Any] | bool

_ANNOTATIONS = frozenset(
    {"$schema", "$id", "$comment", "title", "description", "default", "deprecated", "definitions"}
)
_NAMED = frozenset({"properties", "patternProperties", "definitions", "dependencies"})
_LISTED = frozenset({"allOf", "anyOf", "oneOf"})
_SUBSCHEMA = frozenset(
    {"additionalProperties", "items", "not", "if", "then", "else", "propertyNames", "contains"}
)


class UnknownKeywordError(ValueError):
    """The schema uses a keyword this checker does not implement."""


@dataclass(frozen=True)
class Finding:
    """A refusal: where (a JSON pointer) and which keyword refused."""

    pointer: str
    keyword: str
    detail: str = ""


@lru_cache(maxsize=256)
def _regex(pattern: str) -> re.Pattern[str]:
    # JavaScript reading: ASCII classes, and `$` matches the very end only.
    return re.compile(re.sub(r"(?<!\\)\$", r"\\Z", pattern), re.ASCII)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def is_type(value: Any, name: str) -> bool:
    """Whether a value has a JSON Schema type; an unknown type accepts anything."""
    if name == "number":
        return _is_number(value) and math.isfinite(value)
    if name == "integer":
        return _is_number(value) and math.isfinite(value) and float(value).is_integer()
    kinds: dict[str, type | tuple[type, ...]] = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
        "null": type(None),
    }
    return name not in kinds or isinstance(value, kinds[name])


def same(a: Any, b: Any) -> bool:
    """JSON equality: `true` is not `1`, while `1` is `1.0`."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    return bool(a == b)


def _has_twins(items: list[Any]) -> bool:
    return any(same(a, b) for i, a in enumerate(items) for b in items[:i])


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def _subschemas(key: str, operand: Any) -> list[Any]:
    """The schemas a keyword holds, whichever way it holds them."""
    if key in _NAMED:
        return [child for child in operand.values() if not isinstance(child, list)]
    if key in _LISTED or (key == "items" and isinstance(operand, list)):
        return list(operand)
    return [operand] if key in _SUBSCHEMA else []


class Checker:
    """Checks values against one schema document."""

    def __init__(self, root: Mapping[str, Any]) -> None:
        self._root = root
        self._validate_keywords(root)

    def check(self, value: Any) -> list[Finding]:
        """Every refusal, in schema order; an empty list means the value conforms."""
        return list(self._check(self._root, value, ""))

    def _validate_keywords(self, schema: Any) -> None:
        if isinstance(schema, bool):
            return
        for key, operand in schema.items():
            if key not in _ANNOTATIONS and key not in _KEYWORDS:
                raise UnknownKeywordError(key)
            for child in _subschemas(key, operand):
                self._validate_keywords(child)

    def _resolve(self, ref: str) -> Schema:
        node: Any = self._root
        for part in ref.removeprefix("#/").split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
        resolved: Schema = node
        return resolved

    def _check(self, schema: Schema, value: Any, at: str) -> Iterator[Finding]:
        if isinstance(schema, bool):
            if not schema:
                yield Finding(at, "false")
            return
        if "$ref" in schema:  # its siblings apply too, as AJV reads them
            yield from self._check(self._resolve(schema["$ref"]), value, at)
        for key, expected in schema.items():
            handler = _KEYWORDS.get(key)
            if handler is not None:
                yield from handler(self, schema, expected, value, at)

    def _ok(self, schema: Schema, value: Any) -> bool:
        return next(self._check(schema, value, ""), None) is None

    # One method per keyword or family; each receives its schema, its operand, the value, the place.

    def _type(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        names = want if isinstance(want, list) else [want]
        if not any(is_type(v, n) for n in names):
            yield Finding(at, "type", "|".join(names))

    def _enum(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if not any(same(v, w) for w in want):
            yield Finding(at, "enum", ", ".join(map(str, want)))

    def _const(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if not same(v, want):
            yield Finding(at, "const", str(want))

    def _required(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, dict):
            yield from (Finding(at, "required", k) for k in want if k not in v)

    def _properties(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, dict):
            for key, sub in want.items():
                if key in v:
                    yield from self._check(sub, v[key], f"{at}/{_escape(key)}")

    def _pattern_properties(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, dict):
            for pattern, sub in want.items():
                for key in v:
                    if _regex(pattern).search(key):
                        yield from self._check(sub, v[key], f"{at}/{_escape(key)}")

    def _additional(self, s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if not isinstance(v, dict):
            return
        known, patterns = s.get("properties", {}), s.get("patternProperties", {})
        for key in v:
            if key in known or any(_regex(p).search(key) for p in patterns):
                continue
            if want is False:
                yield Finding(f"{at}/{_escape(key)}", "additionalProperties", key)
            else:
                yield from self._check(want, v[key], f"{at}/{_escape(key)}")

    def _property_names(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, dict):
            yield from (Finding(at, "propertyNames", k) for k in v if not self._ok(want, k))

    def _dependencies(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if not isinstance(v, dict):
            return
        for key, need in want.items():
            if key not in v:
                continue
            if isinstance(need, list):
                yield from (Finding(at, "dependencies", k) for k in need if k not in v)
            else:
                yield from self._check(need, v, at)

    def _items(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, list):
            # A list of schemas is positional: items beyond it are free.
            pairs = zip(want, v, strict=False) if isinstance(want, list) else ((want, i) for i in v)
            for i, (sub, item) in enumerate(pairs):
                yield from self._check(sub, item, f"{at}/{i}")

    def _contains(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, list) and not any(self._ok(want, item) for item in v):
            yield Finding(at, "contains")

    def _unique(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if want and isinstance(v, list) and _has_twins(v):
            yield Finding(at, "uniqueItems")

    def _pattern(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if isinstance(v, str) and not _regex(want).search(v):
            yield Finding(at, "pattern", want)

    def _all_of(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        for sub in want:
            yield from self._check(sub, v, at)

    def _any_of(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if not any(self._ok(sub, v) for sub in want):
            yield Finding(at, "anyOf")

    def _one_of(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if sum(self._ok(sub, v) for sub in want) != 1:
            yield Finding(at, "oneOf")

    def _not(self, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if self._ok(want, v):
            yield Finding(at, "not")

    def _if(self, s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        branch = s.get("then" if self._ok(want, v) else "else")
        if branch is not None:
            yield from self._check(branch, v, at)

    def _handled_elsewhere(self, _s: Any, _w: Any, _v: Any, _at: str) -> Iterator[Finding]:
        return iter(())


Handler = Callable[[Checker, Any, Any, Any, str], Iterator[Finding]]


def _bound(
    keyword: str,
    applies: Callable[[Any], bool],
    measure: Callable[[Any], float],
    accepts: Callable[[float, float], bool],
) -> Handler:
    """A keyword that compares one measure of the value with its operand."""

    def handler(_c: Checker, _s: Any, want: Any, v: Any, at: str) -> Iterator[Finding]:
        if applies(v) and not accepts(measure(v), want):
            yield Finding(at, keyword, str(want))

    return handler


def _is(kind: type) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, kind)


def _at_least(a: float, b: float) -> bool:
    return a >= b


def _at_most(a: float, b: float) -> bool:
    return a <= b


_KEYWORDS: dict[str, Handler] = {
    "type": Checker._type,
    "enum": Checker._enum,
    "const": Checker._const,
    "required": Checker._required,
    "properties": Checker._properties,
    "patternProperties": Checker._pattern_properties,
    "additionalProperties": Checker._additional,
    "propertyNames": Checker._property_names,
    "dependencies": Checker._dependencies,
    "items": Checker._items,
    "contains": Checker._contains,
    "uniqueItems": Checker._unique,
    "pattern": Checker._pattern,
    "allOf": Checker._all_of,
    "anyOf": Checker._any_of,
    "oneOf": Checker._one_of,
    "not": Checker._not,
    "if": Checker._if,
    "then": Checker._handled_elsewhere,
    "else": Checker._handled_elsewhere,
    "$ref": Checker._handled_elsewhere,
    "minimum": _bound("minimum", _is_number, float, _at_least),
    "maximum": _bound("maximum", _is_number, float, _at_most),
    "exclusiveMinimum": _bound("exclusiveMinimum", _is_number, float, lambda a, b: a > b),
    "minLength": _bound("minLength", _is(str), len, _at_least),
    "maxLength": _bound("maxLength", _is(str), len, _at_most),
    "minItems": _bound("minItems", _is(list), len, _at_least),
    "maxItems": _bound("maxItems", _is(list), len, _at_most),
    "minProperties": _bound("minProperties", _is(dict), len, _at_least),
}
