# SPDX-License-Identifier: GPL-2.0-or-later
"""What writing a profile over another would change, file by file and key by key."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from .json_text import Json, as_list, as_object
from .paths import PROFILE_FILE
from .pointer import format_pointer
from .schema import same

ADDED, REMOVED, CHANGED = "added", "removed", "changed"
_DERIVED = {"bundleFile", "Files"}
_DEEPEST = 3


@dataclass(frozen=True)
class Change:
    """A file that comes, goes or changes, and the keys that differ in it."""

    path: str
    kind: str
    keys: tuple[str, ...] = ()


def _keys(before: Any, after: Any, keys: tuple[str, ...] = ()) -> Iterator[str]:
    if same(before, after):
        return
    both = isinstance(before, dict) and isinstance(after, dict)
    if not both or len(keys) >= _DEEPEST:
        yield format_pointer(keys)
        return
    for key in dict.fromkeys([*before, *after]):
        if key not in before or key not in after:
            yield format_pointer((*keys, key))
        else:
            yield from _keys(before[key], after[key], (*keys, key))


def compare(before: Mapping[str, Json], after: Mapping[str, Json]) -> list[Change]:
    """What changes from one profile to another. What the plugin derives says nothing new."""
    out = []
    for path in dict.fromkeys([*before, *after]):
        if path not in after:
            out.append(Change(path, REMOVED))
        elif path not in before:
            out.append(Change(path, ADDED))
        else:
            old, new = before[path], after[path]
            if path == PROFILE_FILE:
                old, new = ({k: v for k, v in d.items() if k not in _DERIVED} for d in (old, new))
            keys = tuple(_keys(old, new))
            if keys:
                out.append(Change(path, CHANGED, keys))
    return out


def classes_differ(held: Json, fresh: Json) -> bool:
    """Whether two versions of a style do not sort the features alike: its data would then be
    drawn with the classes of another time."""

    def classes(style: Json) -> list[Json]:
        rules = map(as_object, as_list(style.get("styleRules")))
        return [
            {"when": r.get("when"), "label": as_object(r.get("legend")).get("label")} for r in rules
        ]

    return not same(classes(held), classes(fresh))
