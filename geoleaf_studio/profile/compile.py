# SPDX-License-Identifier: GPL-2.0-or-later
"""From the draft to the documents of the profile: written out, validated, bundled.

A profile with an error is not compiled. After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu
Pottier).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from .bundle import assemble
from .descriptor import Descriptor
from .draft import DataAsset, Draft, materialize
from .json_text import Json, as_object, ordered, stringify
from .paths import CORE_DIR, PROFILE_FILE, module_path
from .retired import check_retired, without_retired
from .validate import Validation, validate

_CORE = ("themes", "layers", "basemaps", "ui", "menu", "features", "mapping")
_HASH_LENGTH = 16


@dataclass(frozen=True)
class Compiled:
    """A profile ready to be written; `documents` are in the order of the draft."""

    id: str
    documents: Mapping[str, Json]
    bundle_file: str
    bundle_text: str
    assets: Mapping[str, DataAsset]
    validation: Validation


class ProfileInvalidError(Exception):
    """The profile has errors: nothing is written."""

    def __init__(self, validation: Validation) -> None:
        super().__init__(f"{len(validation.errors)} errors")
        self.validation = validation


def _manifest(draft: Draft, opened: object) -> Json:
    """The `Files` of `profile.json`, derived from the files present, never kept in step."""
    before = as_object(opened)
    out: Json = {k: before[k] for k in ordered(before) if k.startswith("_comment")}
    for name in _CORE:
        path = f"{CORE_DIR}/{name}.json"
        if path in draft.files:
            out[f"{name}File"] = path
    present = draft.module_ids()
    declared = [m for m in ordered(as_object(before.get("modules"))) if m in present]
    order = [*declared, *(m for m in present if m not in declared)]
    if order:
        out["modules"] = {m: module_path(m) for m in order}
    return out


def _held(draft: Draft, descriptor: Descriptor) -> dict[str, Json]:
    """Every document as the draft holds it, the settings GeoLeaf removed included."""
    return {p: materialize(f, descriptor.defaults(p)) for p, f in draft.files.items()}


def write_out(draft: Draft, descriptor: Descriptor) -> dict[str, Json]:
    """Every document as it will be written, `profile.json` without a bundle name yet."""
    out = {p: without_retired(p, d) for p, d in _held(draft, descriptor).items()}
    profile = {k: v for k, v in out.get(PROFILE_FILE, {}).items() if k != "bundleFile"}
    out[PROFILE_FILE] = {**profile, "Files": _manifest(draft, profile.get("Files"))}
    return out


def validate_draft(draft: Draft, descriptor: Descriptor) -> Validation:
    """The findings on the draft as it stands."""
    return _judged(draft, write_out(draft, descriptor), descriptor)


def _judged(draft: Draft, documents: Mapping[str, Json], descriptor: Descriptor) -> Validation:
    """The findings on the documents to write, and on what was left out of them."""
    found = validate(draft.layer_ids(), documents, draft.assets, descriptor)
    return Validation((*found.issues, *check_retired(_held(draft, descriptor))))


def bundle_of(profile_id: str, documents: Mapping[str, Json]) -> tuple[str, str]:
    """The name and the text of the bundle; a name per content, so no cache serves an old one."""
    text = stringify(assemble(documents[PROFILE_FILE], profile_id, documents))
    digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
    return f"profile-bundle.{digest[:_HASH_LENGTH]}.json", text


def compile_profile(draft: Draft, descriptor: Descriptor) -> Compiled:
    """Validates, then bundles."""
    documents = write_out(draft, descriptor)
    validation = _judged(draft, documents, descriptor)
    if validation.errors:
        raise ProfileInvalidError(validation)
    name, text = bundle_of(draft.id, documents)
    documents[PROFILE_FILE] = {**documents[PROFILE_FILE], "bundleFile": name}
    return Compiled(draft.id, documents, name, text, draft.assets, validation)
