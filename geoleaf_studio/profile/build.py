# SPDX-License-Identifier: GPL-2.0-or-later
"""The first draft of a profile, from what QGIS gives: its name, its extent, its layers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from .commands import grouped, put_layer, put_themes
from .draft import Draft, empty_draft, with_files
from .json_text import Json, as_object
from .paths import PROFILE_FILE, identifier
from .spec import LayerSpec

Bounds = tuple[float, float, float, float]
"""West, south, east, north, in degrees."""

MAIN_THEME = "projet"


def bounds_json(bounds: Bounds) -> Json:
    """An extent as `profile.json` writes it: south-west corner, north-east corner."""
    west, south, east, north = bounds
    return {"bounds": [[south, west], [north, east]]}


def framed(draft: Draft, bounds: Bounds) -> Draft:
    """The draft whose starting view, as QGIS gives it, is this extent."""
    file = draft.files[PROFILE_FILE]
    view = {**as_object(file.base.get("map")), **bounds_json(bounds)}
    return with_files(draft, [replace(file, base={**file.base, "map": view})])


def main_theme(label: str, layers: Iterable[LayerSpec]) -> Json:
    """The theme that shows every layer on its default style."""
    shown = [{"id": la.id, "visible": True, "style": la.styles[0].id} for la in layers]
    return {"id": MAIN_THEME, "label": label, "type": "primary", "layers": shown}


def first_draft(label: str, bounds: Bounds, layers: list[LayerSpec]) -> Draft:
    """The draft of a new profile; layers go top first."""
    draft = empty_draft(identifier(label), bounds_json(bounds))
    root = draft.files[PROFILE_FILE]
    named = type(root)(root.path, {**root.base, "label": label})
    commands = [put_layer(la) for la in layers]
    theme = put_themes([main_theme(label, layers)], MAIN_THEME)
    return grouped("new", [*commands, theme]).apply(with_files(draft, [named]))
