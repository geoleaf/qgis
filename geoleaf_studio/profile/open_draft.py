# SPDX-License-Identifier: GPL-2.0-or-later
"""A draft from the files of an opened profile, all of them untrusted.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from .draft import (
    DataAsset,
    Draft,
    DraftFile,
)
from .json_text import Json
from .paths import (
    PROFILE_FILE,
    is_identifier,
    layer_config_path,
)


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
