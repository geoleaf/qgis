# SPDX-License-Identifier: GPL-2.0-or-later
"""The profile being made: a tree of files that commands replace, never modify.

A file is what QGIS or an opened profile gave (`base`), plus what the user set or switched off. So
a style read again from QGIS replaces the base and keeps the settings, and undo keeps old drafts.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Set
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any

from .json_text import Json, as_object
from .paths import (
    CORE_DIR,
    LAYERS_DIR,
    PLUGINS_DIR,
    PROFILE_FILE,
    is_identifier,
    is_safe_path,
    layer_config_path,
)
from .pointer import MISSING, format_pointer, get_at, key_path, remove_at, set_at
from .schema import same
from .spec import LayerLink

DefaultLookup = Callable[[str], Any]
"""The default GeoLeaf applies at a pointer, `MISSING` when it applies none."""

_CORE_FILES: tuple[tuple[str, Json], ...] = (
    ("basemaps", {"basemaps": {}}),
    ("features", {}),
    ("layers", {}),
    ("themes", {}),
    ("ui", {}),
)
_WORLD: Json = {"center": [20, 0], "zoom": 2}


class DraftError(ValueError):
    """The draft refuses an identifier or a path."""


@dataclass(frozen=True)
class DraftFile:
    """One JSON file: its content as read, the keys set, the keys switched off (pointers).

    `opened` says that the content comes from an opened profile: QGIS replaces nothing in it that
    was not asked for."""

    path: str
    base: Json
    overrides: Mapping[str, Any] = field(default_factory=dict)
    removed: tuple[str, ...] = ()
    opened: bool = False

    def __post_init__(self) -> None:
        if not is_safe_path(self.path):
            raise DraftError(self.path)


@dataclass(frozen=True)
class DataAsset:
    """A file kept as bytes; `summary` says what a data file holds."""

    path: str
    size: int
    digest: str = ""
    summary: Json | None = None


@dataclass(frozen=True)
class Draft:
    """The profile: its JSON files and its byte files by path, its ties to QGIS by layer, and
    where the byte files QGIS does not give are read (`origin`, the profile that was opened)."""

    id: str
    files: Mapping[str, DraftFile]
    assets: Mapping[str, DataAsset] = field(default_factory=dict)
    links: Mapping[str, LayerLink] = field(default_factory=dict)
    origin: str = ""

    def __post_init__(self) -> None:
        if not is_identifier(self.id):
            raise DraftError(self.id)

    def layer_ids(self) -> list[str]:
        """The layers, by the presence of their configuration file."""
        folders = [p.split("/")[1] for p in self.files if p.startswith(f"{LAYERS_DIR}/")]
        return [
            i
            for i in dict.fromkeys(folders)
            if is_identifier(i) and layer_config_path(i) in self.files
        ]

    def module_ids(self) -> list[str]:
        """The modules, by the presence of their file."""
        prefix = f"{PLUGINS_DIR}/"
        names = [p[len(prefix) : -len(".json")] for p in self.files if p.startswith(prefix)]
        return [n for n in names if is_identifier(n)]


@dataclass(frozen=True)
class KeyState:
    """What a key is: in the file or not, its value (`MISSING` when off), changed or not."""

    on: bool
    value: Any
    touched: bool


def empty_draft(profile_id: str, view: Json = _WORLD) -> Draft:
    """A profile the application can load as it stands."""
    files = [
        DraftFile(PROFILE_FILE, {"id": profile_id, "label": profile_id, "map": dict(view)}),
        *(DraftFile(f"{CORE_DIR}/{name}.json", base) for name, base in _CORE_FILES),
    ]
    return Draft(profile_id, {f.path: f for f in files})


def no_default(_pointer: str) -> Any:
    """The lookup of a file GeoLeaf gives no default for."""
    return MISSING


def materialize(file: DraftFile, default_at: DefaultLookup = no_default) -> Json:
    """The file as written: a key set to its default is left out, a key never touched is kept."""
    out = file.base
    for pointer in file.removed:
        out = remove_at(out, key_path(pointer))
    for pointer, value in file.overrides.items():
        keys, default = key_path(pointer), default_at(pointer)
        at_default = default is not MISSING and same(default, value)
        out = remove_at(out, keys) if at_default else set_at(out, keys, value)
    return out


def key_state(file: DraftFile, pointer: str) -> KeyState:
    """What a key currently is; one under a value set whole is read inside that value."""
    keys = key_path(pointer)
    for depth in range(len(keys), 0, -1):
        at = format_pointer(keys[:depth])
        if at in file.overrides:
            value = get_at(file.overrides[at], keys[depth:])
            return KeyState(value is not MISSING, value, True)
    if any(pointer == r or pointer.startswith(f"{r}/") for r in file.removed):
        return KeyState(False, MISSING, True)
    value = get_at(file.base, keys)
    return KeyState(value is not MISSING, value, False)


def _without(pointers: tuple[str, ...], gone: Set[str]) -> tuple[str, ...]:
    return tuple(p for p in pointers if p not in gone)


def with_value(file: DraftFile, pointer: str, value: Any) -> DraftFile:
    """The file with a key set; itself when the key already held that value."""
    key_path(pointer)
    kept = {k: v for k, v in file.overrides.items() if not k.startswith(f"{pointer}/")}
    if len(kept) == len(file.overrides) and same(kept.get(pointer, MISSING), value):
        return file
    value = deepcopy(value)  # the history must not change with the caller's object
    return replace(
        file, overrides={**kept, pointer: value}, removed=_without(file.removed, {pointer})
    )


def without_key(file: DraftFile, pointer: str) -> DraftFile:
    """The file with a key off, and every key under it; itself when it already was."""
    keys = key_path(pointer)
    for depth in range(len(keys) - 1, 0, -1):
        at = format_pointer(keys[:depth])
        if at in file.overrides:  # a value set whole: the key goes from inside it
            whole = file.overrides[at]
            inner = remove_at(whole, keys[depth:]) if isinstance(whole, dict | list) else whole
            bare = untouched(file, pointer)
            return bare if inner is whole else with_value(bare, at, inner)
    under = {k for k in (*file.overrides, *file.removed) if k.startswith(f"{pointer}/")}
    gone = under | {pointer}
    overrides = {k: v for k, v in file.overrides.items() if k not in gone}
    removed = _without(file.removed, under)
    removed = removed if pointer in removed else (*removed, pointer)
    if len(overrides) == len(file.overrides) and removed == file.removed:
        return file
    return replace(file, overrides=overrides, removed=removed)


def untouched(file: DraftFile, pointer: str) -> DraftFile:
    """The file with a key back to what was read, the settings under it forgotten."""
    gone = {
        k for k in (*file.overrides, *file.removed) if k == pointer or k.startswith(f"{pointer}/")
    }
    if not gone:
        return file
    overrides = {k: v for k, v in file.overrides.items() if k not in gone}
    return replace(file, overrides=overrides, removed=_without(file.removed, gone))


def alike(a: DraftFile | DataAsset | None, b: DraftFile | DataAsset | None) -> bool:
    """Whether two files are the same as JSON tells values apart: `true` is not `1`."""
    if not isinstance(a, DraftFile) or not isinstance(b, DraftFile):
        return a == b
    settings = same(dict(a.overrides), dict(b.overrides)) and a.removed == b.removed
    return a.path == b.path and a.opened == b.opened and settings and same(a.base, b.base)


def with_files(draft: Draft, changed: Iterable[DraftFile], gone: Iterable[str] = ()) -> Draft:
    """The draft with files replaced or dropped; its identifier follows `profile.json`."""
    dropped = set(gone)
    files = {p: f for p, f in draft.files.items() if p not in dropped}
    files.update({f.path: f for f in changed})
    declared = key_state(files[PROFILE_FILE], "/id").value if PROFILE_FILE in files else None
    return replace(draft, id=str(declared) if is_identifier(declared) else draft.id, files=files)


def with_assets(draft: Draft, changed: Iterable[DataAsset], gone: Iterable[str] = ()) -> Draft:
    """The draft with byte files replaced or dropped."""
    dropped = set(gone)
    assets = {p: a for p, a in draft.assets.items() if p not in dropped}
    assets.update({a.path: a for a in changed})
    return replace(draft, assets=assets)


def with_links(draft: Draft, changed: Mapping[str, LayerLink], gone: str = "") -> Draft:
    """The draft with ties to QGIS replaced, or one dropped."""
    kept = {i: link for i, link in draft.links.items() if i != gone}
    return replace(draft, links={**kept, **changed})


def content(draft: Draft, path: str) -> Json:
    """A file as it stands, defaults included; empty when the draft has none."""
    return as_object(materialize(draft.files[path])) if path in draft.files else {}
