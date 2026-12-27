# SPDX-License-Identifier: GPL-2.0-or-later
"""JSON as JavaScript reads and writes it.

GeoLeaf names its bundle after its bytes, so the plugin must write the bytes the studio would:
numbers laid out as JavaScript lays them out, integer-like keys first. Reading is the one door for
untrusted files: a key that touches a JavaScript prototype is dropped at every level.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Mapping
from typing import Any

Json = dict[str, Any]
UNSAFE_KEYS = frozenset({"__proto__", "constructor", "prototype"})

_MAX_SAFE = 2**53
_MAX_INDEX = 2**32 - 2
_INDEX = re.compile(r"0|[1-9][0-9]{0,9}")
_LONE = re.compile("[\ud800-\udfff]")
_FIXED_DIGITS = 21  # beyond, JavaScript turns to exponents
_SMALLEST_FIXED = -6
_MAX_DEPTH = 200


class JsonError(ValueError):
    """The text is not the JSON a profile may hold."""


def _number_text(value: float) -> str:
    if value == 0:
        return "0"
    mantissa, _, exponent = repr(float(value)).lstrip("-").partition("e")
    whole, _, fraction = mantissa.partition(".")
    fraction = "" if fraction == "0" else fraction
    point = len(whole) + int(exponent or 0)
    digits = (whole + fraction).lstrip("0")
    point -= len(whole + fraction) - len(digits)
    digits = digits.rstrip("0")
    sign, count = "-" if value < 0 else "", len(digits)
    if count <= point <= _FIXED_DIGITS:
        return f"{sign}{digits}{'0' * (point - count)}"
    if 0 < point <= _FIXED_DIGITS:
        return f"{sign}{digits[:point]}.{digits[point:]}"
    if _SMALLEST_FIXED < point <= 0:
        return f"{sign}0.{'0' * -point}{digits}"
    tail = f".{digits[1:]}" if count > 1 else ""
    return f"{sign}{digits[0]}{tail}e{'+' if point > 0 else '-'}{abs(point - 1)}"


def _scalar_text(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, str):
        text = json.dumps(value, ensure_ascii=False)
        return _LONE.sub(lambda m: f"\\u{ord(m[0]):04x}", text)
    if isinstance(value, int) and abs(value) <= _MAX_SAFE:
        return str(value)
    if isinstance(value, int | float):
        return _number_text(value) if math.isfinite(value) else "null"
    raise JsonError(f"not a JSON value: {type(value).__name__}")


def _is_index(key: str) -> bool:
    return bool(_INDEX.fullmatch(key)) and int(key) <= _MAX_INDEX


def ordered(value: Mapping[str, Any]) -> list[str]:
    """The keys in the order JavaScript enumerates them: indices ascending, then the others."""
    indices = sorted((k for k in value if _is_index(k)), key=int)
    return [*indices, *(k for k in value if not _is_index(k))] if indices else list(value)


def _pieces(value: Any, pad: str) -> Iterator[str]:
    inner = f"{pad}  "
    if isinstance(value, Mapping) and value:
        yield "{\n"
        for rank, key in enumerate(ordered(value)):
            yield f"{',' if rank else ''}{chr(10) if rank else ''}{inner}{_scalar_text(key)}: "
            yield from _pieces(value[key], inner)
        yield f"\n{pad}}}"
    elif isinstance(value, list | tuple) and value:
        yield "[\n"
        for rank, item in enumerate(value):
            yield f"{',' if rank else ''}{chr(10) if rank else ''}{inner}"
            yield from _pieces(item, inner)
        yield f"\n{pad}]"
    elif isinstance(value, Mapping):
        yield "{}"
    elif isinstance(value, list | tuple):
        yield "[]"
    else:
        yield _scalar_text(value)


def stringify(value: Any) -> str:
    """The bytes of `JSON.stringify(value, null, 2)`."""
    return "".join(_pieces(value, ""))


def source_text(document: Mapping[str, Any]) -> str:
    """A profile document as its file holds it: two-space indent, a final newline."""
    return f"{stringify(document)}\n"


def _pairs(pairs: list[tuple[str, Any]]) -> Json:
    return {key: value for key, value in pairs if key not in UNSAFE_KEYS}


def _constant(name: str) -> Any:
    raise JsonError(f"not JSON: {name}")


def _integer(text: str) -> float:
    if len(text) <= len(str(_MAX_SAFE)):
        value = int(text)
        if abs(value) <= _MAX_SAFE:
            return value
    return _decimal(text)


def _decimal(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise JsonError("number out of range")
    return value


def _depth(value: Any, level: int = 0) -> None:
    if level > _MAX_DEPTH:
        raise JsonError("nested too deep")
    children = value.values() if isinstance(value, dict) else value
    if isinstance(value, dict | list):
        for child in children:
            _depth(child, level + 1)


def parse(content: bytes | str, deeper: int = 0) -> Any:
    """Reads untrusted JSON; a byte-order mark is accepted, as some editors still write one.
    `deeper` adds to the nesting allowed."""
    try:
        text = content.decode("utf-8") if isinstance(content, bytes) else content
        value = json.loads(
            text.removeprefix("\ufeff"),
            object_pairs_hook=_pairs,
            parse_constant=_constant,
            parse_int=_integer,
            parse_float=_decimal,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise JsonError(type(error).__name__) from error
    _depth(value, -deeper)
    return value


def parse_object(content: bytes | str, deeper: int = 0) -> Json:
    """Reads a profile document, which is always an object."""
    value = parse(content, deeper)
    if not isinstance(value, dict):
        raise JsonError("not an object")
    return value


def as_object(value: Any) -> Json:
    """The value when it is an object, an empty one otherwise."""
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    """The value when it is a list, an empty one otherwise."""
    return value if isinstance(value, list) else []
