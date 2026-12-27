# SPDX-License-Identifier: GPL-2.0-or-later
"""The README of an exported profile: what to do with the folder. Derived each time, never read.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .compile import Compiled
from .json_text import Json, as_object, stringify
from .paths import BASEMAPS_FILE, PROFILE_FILE, layer_config_path
from .source import plugins_of_basemaps, plugins_required


@dataclass(frozen=True)
class ReadmeWords:
    """The sentences, in the language of QGIS. `{label}`, `{id}` and `{bundle}` are filled here."""

    title: str
    intro: str
    plugins: str
    none: str
    credits: str
    deposit: str
    local: str
    switcher: str
    remote: str
    remote_body: str


def plugins_of(profile: Compiled) -> list[str]:
    """The GeoLeaf plugins the layers and the basemaps need, sorted."""
    found = set(plugins_of_basemaps(profile.documents.get(BASEMAPS_FILE)))
    for config in _layers(profile.documents).values():
        found.update(plugins_required(config))
    return sorted(found)


def _layers(documents: Mapping[str, Json]) -> dict[str, Json]:
    names = {path.split("/")[1] for path in documents if path.startswith("layers/")}
    configs = {name: documents.get(layer_config_path(name)) for name in sorted(names)}
    return {name: config for name, config in configs.items() if config}


def credits_of(profile: Compiled) -> list[str]:
    """Who the data comes from, layer by layer."""
    out = []
    for name, config in _layers(profile.documents).items():
        data = as_object(config.get("data"))
        said = [str(data[k]) for k in ("attribution", "licence") if data.get(k)]
        if said:
            out.append(f"{config.get('label') or name} : {' — '.join(said)}")
    return out


def _plain(text: str) -> str:
    """A name typed by someone, on one line and without the marks Markdown would read."""
    shown = " ".join(text.split())
    return "".join(f"\\{c}" if c in "\\`*_[]<>#|" else c for c in shown)


def readme(profile: Compiled, words: ReadmeWords) -> str:
    """The README, in Markdown."""
    label = str(profile.documents[PROFILE_FILE].get("label") or profile.id)
    names = {"{label}": _plain(label), "{id}": profile.id, "{bundle}": profile.bundle_file}

    def said(text: str) -> str:
        for name, value in names.items():
            text = text.replace(name, value)
        return text

    def listed(items: list[str]) -> list[str]:
        return [f"- {item}" for item in items] or [said(words.none)]

    pointer = {"data": {"profilesBasePath": "profiles", "activeProfile": profile.id}}
    return "\n".join(
        [
            f"# {said(words.title)}",
            "",
            said(words.intro),
            "",
            f"## {said(words.plugins)}",
            "",
            *listed([f"`{plugin}`" for plugin in plugins_of(profile)]),
            "",
            f"## {said(words.credits)}",
            "",
            *listed([_plain(credit) for credit in credits_of(profile)]),
            "",
            f"## {said(words.deposit)}",
            "",
            said(words.local),
            "",
            "```json",
            stringify(pointer),
            "```",
            "",
            said(words.switcher),
            "",
            f"## {said(words.remote)}",
            "",
            said(words.remote_body),
            "",
        ]
    )
