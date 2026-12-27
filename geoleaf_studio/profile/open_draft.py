# SPDX-License-Identifier: GPL-2.0-or-later
"""A draft from the files of an opened profile, all of them untrusted.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .draft import DataAsset, Draft, DraftFile
from .json_text import Json
from .paths import PROFILE_FILE, is_identifier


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
    root = DraftFile(PROFILE_FILE, profile, {} if named else {"/id": profile_id})
    files = {PROFILE_FILE: root}
    files.update({p: DraftFile(p, d) for p, d in documents.items() if p != PROFILE_FILE})
    return Draft(profile_id, files, {a.path: a for a in assets if a.path not in files})
