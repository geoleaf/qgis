# SPDX-License-Identifier: GPL-2.0-or-later
"""What a profile becomes to be sent to a server that serves it.

An upload can stop at any file. A data file the published profile still reads must then never be
overwritten: each one goes under a name made from its content, and the documents that name it
follow. After the publication of the studio in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from .bundle import is_modular
from .compile import Compiled, bundle_of
from .json_text import Json
from .paths import LAYERS_DIR, LAYERS_FILE, PROFILE_FILE, layer_config_path

_DIGITS = 8
_LONGEST = 119
"""What a stem keeps so that the whole stays a name a profile may hold."""
_NAMED = re.compile(rf"-[0-9a-f]{{{_DIGITS}}}$", re.ASCII)
_ADDRESS = re.compile(r"([^?#]*)(.*)", re.DOTALL)
_LEADS = re.compile(r"(?:file|url|path|src|source|image|icon|sprite|href)$", re.IGNORECASE)
"""The keys whose value may be a file of the profile: a label never is one."""
_OWN = frozenset({"data", "join"})
"""The blocks of a layer that name its data; a style is a file too, and has names of its own."""


def content_named(path: str, digest: str) -> str:
    """The name of a file from its content: a name already made so is not made longer."""
    folder, slash, name = path.rpartition("/")
    stem, dot, extension = name.rpartition(".")
    return f"{folder}{slash}{_NAMED.sub('', stem)[:_LONGEST]}-{digest[:_DIGITS]}{dot}{extension}"


@dataclass(frozen=True)
class _Renaming:
    """The files of a profile under their new names, and those a document really names."""

    profile: str
    names: Mapping[str, str]
    used: set[str]

    def said(self, text: str, layer: str) -> str:
        """A value, following the file it names. A bare name counts within its layer only."""
        whole = _ADDRESS.match(text)
        address, tail = (whole[1], whole[2]) if whole else (text, "")
        lead, home, rest = address.rpartition(f"profiles/{self.profile}/")
        here = bool(home) and "//" not in lead and (not lead or lead.endswith("/"))
        start, rest = (lead + home, rest) if here else ("", address)
        start, rest = (f"{start}./", rest[2:]) if rest.startswith("./") else (start, rest)
        own = f"{LAYERS_DIR}/{layer}/"
        for folder in ("", own, f"{own}data/") if layer and not here else ("",):
            new = self.names.get(folder + rest)
            if new is not None:
                self.used.add(folder + rest)
                return f"{start}{new.removeprefix(folder)}{tail}"
        return text

    def value(self, value: Any, layer: str = "", key: str = "") -> Any:
        """A value rewritten: only a key that tells a file or an address is read."""
        if isinstance(value, str):
            return self.said(value, layer) if _LEADS.search(key) else value
        if isinstance(value, dict):
            return {k: self.value(v, layer, k) for k, v in value.items()}
        if isinstance(value, list):
            return [self.value(v, layer, key) for v in value]
        return value

    def document(self, path: str, document: Json) -> Json:
        parts = path.split("/")
        if parts[0] == LAYERS_DIR and path == layer_config_path(parts[1]):
            return {k: self.value(v, parts[1] if k in _OWN else "", k) for k, v in document.items()}
        out: Json = self.value(document)
        if path == LAYERS_FILE:
            templates = [_object(t) for t in _list(out.get("layerTemplates"))]
            for instance in (_object(i) for t in templates for i in _list(t.get("instances"))):
                layer = instance.get("id")
                if isinstance(layer, str):
                    instance.update(self.value(instance, layer))
        return out


def _object(value: Any) -> Json:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


@dataclass(frozen=True)
class Published:
    """A profile ready to be sent. `files` gives, by name on the server, the name here of what is
    not a document."""

    profile: Compiled
    files: Mapping[str, str]


def published(profile: Compiled) -> Published:
    """Gives the data its names. A file that no document names keeps its own."""
    names = {p: content_named(p, a.digest) for p, a in profile.assets.items() if a.digest}
    renaming = _Renaming(profile.id, names, set())
    documents = {p: renaming.document(p, d) for p, d in profile.documents.items()}
    assets, files = {}, {}
    for path, asset in profile.assets.items():
        name = names[path] if path in renaming.used else path
        assets[name], files[name] = replace(asset, path=name), path
    if not is_modular(documents[PROFILE_FILE]):
        return Published(replace(profile, documents=documents, assets=assets), files)
    bare = {k: v for k, v in documents[PROFILE_FILE].items() if k != "bundleFile"}
    bundle, text = bundle_of(profile.id, {**documents, PROFILE_FILE: bare})
    documents[PROFILE_FILE] = {**bare, "bundleFile": bundle}
    out = replace(profile, documents=documents, assets=assets, bundle_file=bundle, bundle_text=text)
    return Published(out, files)
