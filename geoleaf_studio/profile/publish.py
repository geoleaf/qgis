# SPDX-License-Identifier: GPL-2.0-or-later
"""What a profile becomes to be sent to a server that serves it.

An upload can stop at any file. A data file the published profile still reads must then never be
overwritten: each one goes under a name made from its content, and the documents that name it
follow. After the publication of the studio in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .bundle import is_modular
from .compile import Compiled, bundle_of
from .json_text import Json
from .paths import LAYERS_DIR, PROFILE_FILE

_DIGITS = 8
_LONGEST = 119
"""What a stem keeps so that the whole stays a name a profile may hold."""
_NAMED = re.compile(rf"-[0-9a-f]{{{_DIGITS}}}$", re.ASCII)
Said = Callable[[str], str | None]


def content_named(path: str, digest: str) -> str:
    """The name of a file from its content: a name already made so is not made longer."""
    folder, slash, name = path.rpartition("/")
    stem, dot, extension = name.rpartition(".")
    return f"{folder}{slash}{_NAMED.sub('', stem)[:_LONGEST]}-{digest[:_DIGITS]}{dot}{extension}"


def _rewritten(value: Any, new: Said) -> Any:
    if isinstance(value, str):
        return new(value) or value
    if isinstance(value, dict):
        return {k: _rewritten(v, new) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewritten(v, new) for v in value]
    return value


def _owned(path: str, document: str) -> bool:
    """Whether a document may name this file by its bare name: only its layer does."""
    parts = path.split("/")
    return parts[0] == LAYERS_DIR and document.startswith(f"{LAYERS_DIR}/{parts[1]}/")


def _renamed(documents: Mapping[str, Json], old: str, new: str) -> dict[str, Json] | None:
    """The documents, with a file under its new name; `None` when none of them names it."""
    found = False
    bare_old, bare_new = old.rpartition("/")[2], new.rpartition("/")[2]
    out = {}
    for name, document in documents.items():
        bare = _owned(old, name)

        def say(text: str, bare: bool = bare) -> str | None:
            nonlocal found
            whole = text == old or text.endswith(f"/{old}")
            if not whole and not (bare and text == bare_old):
                return None
            found = True
            return text.removesuffix(old) + new if whole else bare_new

        out[name] = _rewritten(document, say)
    return out if found else None


@dataclass(frozen=True)
class Published:
    """A profile ready to be sent. `files` gives, by name on the server, the name here of what is
    not a document."""

    profile: Compiled
    files: Mapping[str, str]


def published(profile: Compiled) -> Published:
    """Gives the data its names. A file that no document names keeps its own."""
    documents: dict[str, Json] = dict(profile.documents)
    assets, files = {}, {}
    for path, asset in profile.assets.items():
        name = content_named(path, asset.digest)
        after = _renamed(documents, path, name) if asset.digest else None
        documents, name = (documents, path) if after is None else (after, name)
        assets[name], files[name] = replace(asset, path=name), path
    if not is_modular(documents[PROFILE_FILE]):
        return Published(replace(profile, documents=documents, assets=assets), files)
    bare = {k: v for k, v in documents[PROFILE_FILE].items() if k != "bundleFile"}
    bundle, text = bundle_of(profile.id, {**documents, PROFILE_FILE: bare})
    documents[PROFILE_FILE] = {**bare, "bundleFile": bundle}
    out = replace(profile, documents=documents, assets=assets, bundle_file=bundle, bundle_text=text)
    return Published(out, files)
