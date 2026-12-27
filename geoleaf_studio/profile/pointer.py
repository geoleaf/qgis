# SPDX-License-Identifier: GPL-2.0-or-later
"""JSON pointers (RFC 6901) into a profile file.

A write copies the path it follows and shares the rest.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from .json_text import UNSAFE_KEYS, Json

_MAX_KEYS = 100
_INDEX = re.compile(r"0|[1-9][0-9]{0,8}")


class PointerError(ValueError):
    """The pointer is malformed, empty where a key is needed, or names an unsafe key."""


class _Missing:
    """What stands for an absent value, `None` being a JSON value."""


MISSING: Any = _Missing()


def parse_pointer(pointer: str) -> list[str]:
    """The unescaped keys of a pointer; `""` is the whole file."""
    if pointer == "":
        return []
    keys = [k.replace("~1", "/").replace("~0", "~") for k in pointer[1:].split("/")]
    if not pointer.startswith("/") or len(keys) > _MAX_KEYS or UNSAFE_KEYS.intersection(keys):
        raise PointerError(pointer[:200])
    return keys


def key_path(pointer: str) -> list[str]:
    """The keys of a pointer that must name one key."""
    keys = parse_pointer(pointer)
    if not keys:
        raise PointerError(pointer)
    return keys


def format_pointer(keys: Sequence[str | int]) -> str:
    """Writes keys as a pointer."""
    return "".join(f"/{str(k).replace('~', '~0').replace('/', '~1')}" for k in keys)


def _index(key: str, length: int) -> int | None:
    return int(key) if _INDEX.fullmatch(key) and int(key) < length else None


def get_at(root: Any, keys: Sequence[str]) -> Any:
    """The value at a path, `MISSING` when there is none."""
    node = root
    for key in keys:
        if isinstance(node, list):
            index = _index(key, len(node))
            node = MISSING if index is None else node[index]
        else:
            node = node.get(key, MISSING) if isinstance(node, dict) else MISSING
        if node is MISSING:
            return MISSING
    return node


def set_at(root: Json, keys: Sequence[str], value: Any) -> Json:
    """A copy with the value written; missing objects are created, a scalar on the way refuses."""
    written = _write(root, keys, value)
    return written if isinstance(written, dict) else root


def remove_at(root: Any, keys: Sequence[str]) -> Any:
    """A copy without the value, nor any container the removal leaves empty."""
    if not keys or get_at(root, keys) is MISSING:
        return root
    left = _drop(root, keys)
    return type(root)() if left is MISSING else left


def _write(node: Any, keys: Sequence[str], value: Any) -> Any:
    if not keys:
        return value
    key, rest = keys[0], keys[1:]
    if isinstance(node, list):
        index = _index(key, len(node))
        child = MISSING if index is None else _write(node[index], rest, value)
        return (
            MISSING
            if child is MISSING
            else [child if i == index else x for i, x in enumerate(node)]
        )
    if node is not MISSING and not isinstance(node, dict):
        return MISSING
    base = {} if node is MISSING else node
    child = _write(base.get(key, MISSING), rest, value)
    return MISSING if child is MISSING else {**base, key: child}


def _drop(node: Any, keys: Sequence[str]) -> Any:
    key, rest = keys[0], keys[1:]
    if isinstance(node, list):
        index = int(key)
        child = _drop(node[index], rest) if rest else MISSING
        items = [child if i == index else x for i, x in enumerate(node)]
        return [x for x in items if x is not MISSING] or MISSING
    child = _drop(node[key], rest) if rest else MISSING
    if child is MISSING:
        return {k: v for k, v in node.items() if k != key} or MISSING
    return {**node, key: child}
