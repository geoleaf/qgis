# SPDX-License-Identifier: GPL-2.0-or-later
"""The profile being made: a tree of files that commands replace, never modify.

A file is what QGIS or an opened profile gave (`base`), plus what the user set or switched off. So
a style read again from QGIS replaces the base and keeps the settings, and undo keeps old drafts.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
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
    """One JSON file: its content as read, the keys set, the keys switched off (pointers)."""

    path: str
    base: Json
    overrides: Mapping[str, Any] = field(default_factory=dict)
    removed: frozenset[str] = frozenset()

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
    """The profile: its identifier, its JSON files and its byte files, by path."""

    id: str
    files: Mapping[str, DraftFile]
    assets: Mapping[str, DataAsset] = field(default_factory=dict)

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


def with_value(file: DraftFile, pointer: str, value: Any) -> DraftFile:
    """The file with a key set; itself when the key already held that value."""
    key_path(pointer)
    if pointer in file.overrides and same(file.overrides[pointer], value):
        return file
    kept = {k: v for k, v in file.overrides.items() if not k.startswith(f"{pointer}/")}
    return replace(file, overrides={**kept, pointer: value}, removed=file.removed - {pointer})


def without_key(file: DraftFile, pointer: str) -> DraftFile:
    """The file with a key off, and every key under it; itself when it already was."""
    key_path(pointer)
    under = {k for k in (*file.overrides, *file.removed) if k.startswith(f"{pointer}/")}
    gone = under | {pointer}
    overrides = {k: v for k, v in file.overrides.items() if k not in gone}
    removed = (file.removed - under) | {pointer}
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
    return replace(file, overrides=overrides, removed=file.removed - gone)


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


def content(draft: Draft, path: str) -> Json:
    """A file as it stands, defaults included; empty when the draft has none."""
    return as_object(materialize(draft.files[path])) if path in draft.files else {}
