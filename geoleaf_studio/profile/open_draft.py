# SPDX-License-Identifier: GPL-2.0-or-later
"""A draft from the files of an opened profile, all of them untrusted.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .commands import set_list
from .draft import (
    DataAsset,
    Draft,
    DraftFile,
    content,
    with_assets,
    with_files,
    with_value,
    without_key,
)
from .json_text import Json, as_list, as_object
from .paths import (
    LAYERS_DIR,
    LAYERS_FILE,
    PROFILE_FILE,
    is_identifier,
    layer_config_path,
)
from .pointer import format_pointer
from .schema import same

_WRITTEN = {
    PROFILE_FILE: {"id", "Files", "bundleFile"},
    "config": {"id", "geometry", "data", "styles"},
    "style": {"id"},
}
"""What the plugin writes by itself, by kind of file: a difference there is no setting."""
_CONFIG_DEPTH = 2


@dataclass(frozen=True)
class SetAside:
    """A file not taken from an opened profile, and why."""

    path: str
    why: str


@dataclass(frozen=True)
class Opened:
    """A profile as it was read: its documents, its other files, what was left out, its place."""

    id: str
    documents: Mapping[str, Json]
    assets: tuple[DataAsset, ...]
    aside: tuple[SetAside, ...]
    origin: str


def opened_id(profile: Json, fallback: str) -> str:
    """The identifier `profile.json` declares when it is a valid one, the fallback otherwise."""
    declared = profile.get("id")
    return str(declared) if is_identifier(declared) else fallback


def draft_from_files(
    profile_id: str, documents: Mapping[str, Json], assets: Iterable[DataAsset]
) -> Draft:
    """The draft of an opened profile, `profile.json` first. An unusable identifier is replaced."""
    profile = documents.get(PROFILE_FILE, {"id": profile_id, "label": profile_id})
    named = profile.get("id") == profile_id
    root = DraftFile(PROFILE_FILE, profile, {} if named else {"/id": profile_id}, opened=True)
    files = {PROFILE_FILE: root}
    files.update(
        {p: DraftFile(p, d, opened=True) for p, d in documents.items() if p != PROFILE_FILE}
    )
    return Draft(profile_id, files, {a.path: a for a in assets if a.path not in files})


def opened_draft(opened: Opened) -> Draft:
    """The draft that writes the same profile again."""
    draft = draft_from_files(opened.id, opened.documents, opened.assets)
    return replace(draft, origin=opened.origin)


# Back into the draft it came from


def is_of(draft: Draft, opened: Opened) -> bool:
    """Whether a profile was written from this draft: same name, and layers in common."""
    here = {layer_config_path(i) for i in draft.links}
    return draft.id == opened.id and bool(here & opened.documents.keys())


def _differences(now: Any, held: Any, fresh: Any, keys: tuple[str, ...]) -> list[tuple[Any, ...]]:
    """The keys of a document that are neither as the draft had them nor as QGIS has them."""
    if same(now, held) or same(now, fresh):
        return []
    if isinstance(now, dict) and isinstance(held, dict):
        new = fresh if isinstance(fresh, dict) else {}
        out = []
        for key in dict.fromkeys([*now, *held]):
            if key in now:
                out += _differences(now[key], held.get(key), new.get(key), (*keys, key))
            elif key in new:  # taken away elsewhere, and QGIS still gives it
                out.append((*keys, key))
        return out
    return [keys]


def _written(path: str) -> set[str]:
    if path == PROFILE_FILE:
        return _WRITTEN[PROFILE_FILE]
    if not path.startswith(f"{LAYERS_DIR}/"):
        return set()
    return _WRITTEN["config" if path.count("/") == _CONFIG_DEPTH else "style"]


def _settings(path: str, document: Json) -> Json:
    """What a file says that the plugin does not write by itself."""
    own = _written(path)
    out = {k: v for k, v in document.items() if k not in own}
    credit = as_object(document.get("data")).get("attribution")
    return {**out, "data": {"attribution": credit}} if "data" in own and credit else out


def _at(document: Any, keys: tuple[str, ...]) -> tuple[bool, Any]:
    for key in keys:
        if not isinstance(document, dict) or key not in document:
            return False, None
        document = document[key]
    return True, document


def merged_onto(
    draft: Draft, opened: Opened, held: Mapping[str, Json], fresh: Mapping[str, Json]
) -> tuple[Draft, tuple[tuple[str, str], ...]]:
    """The draft with what was changed in the profile it wrote, each change as a setting of the
    user; and these changes. `held` is what the draft wrote, `fresh` what it would write now."""
    changed, kept = [], []
    for path, now in opened.documents.items():
        file = draft.files.get(path)
        if file is None:
            continue
        there, *known = (_settings(path, d.get(path, {})) for d in (opened.documents, held, fresh))
        for keys in _differences(there, known[0], known[1], ()):
            pointer = format_pointer(keys)
            found, value = _at(now, keys)
            file = with_value(file, pointer, value) if found else without_key(file, pointer)
            kept.append((path, pointer))
        if file is not draft.files[path]:
            changed.append(file)
    out = with_files(draft, changed) if changed else draft
    return _with_additions(out, opened), tuple(kept)


def _with_additions(draft: Draft, opened: Opened) -> Draft:
    """The draft with the layers, modules and styles the profile gained elsewhere."""
    new = [
        DraftFile(p, d, opened=True) for p, d in opened.documents.items() if p not in draft.files
    ]
    layers = {p.split("/")[1] for p in (f.path for f in new) if p.startswith(f"{LAYERS_DIR}/")}
    whole = {i for i in layers if layer_config_path(i) in {f.path for f in new}}
    prefixes = tuple(f"{LAYERS_DIR}/{i}/" for i in whole)
    assets = [a for a in opened.assets if a.path.startswith(prefixes) or a.path not in draft.assets]
    linked = {f"{LAYERS_DIR}/{i}/data/" for i in draft.links}
    assets = [a for a in assets if not a.path.startswith(tuple(linked))]
    if not new and not assets:
        return draft
    out = replace(with_assets(with_files(draft, new), assets), origin=opened.origin)
    listed = {as_object(e).get("id") for e in as_list(content(out, LAYERS_FILE).get("layers"))}
    there = as_list(opened.documents.get(LAYERS_FILE, {}).get("layers"))
    missing = [e for e in there if as_object(e).get("id") in whole - listed]
    if missing:
        held = as_list(content(out, LAYERS_FILE).get("layers"))
        out = set_list(out, LAYERS_FILE, "layers", [*held, *missing])
    return out
