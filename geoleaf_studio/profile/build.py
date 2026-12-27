# SPDX-License-Identifier: GPL-2.0-or-later
"""What the project as a whole gives a profile: extent, sections, themes.

It goes in the base of the files, under the settings of the user. A list the user has edited is
theirs: it is no longer replaced, only kept in step with the layers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from .commands import Command, entries, grouped, is_theirs, put_layer, set_list
from .draft import Draft, DraftFile, alike, content, empty_draft, with_files, with_value
from .json_text import Json, as_list, as_object
from .paths import (
    BASEMAPS_FILE,
    LAYERS_FILE,
    PROFILE_FILE,
    THEMES_FILE,
    UI_FILE,
    identifier,
    module_path,
)
from .spec import LayerSpec, Loss

Bounds = tuple[float, float, float, float]
"""West, south, east, north, in degrees."""

MAIN_THEME = "projet"
BASEMAP_SECTION = "basemap"
RESERVED_SECTIONS = (BASEMAP_SECTION, "poi", "route")
"""The sections GeoLeaf keeps for itself: it does not list the layers put in them."""
_BASEMAP_LABELS = {  # the words of GeoLeaf, `ui.layer_manager.basemap_section`
    "de": "Hintergrundkarte",
    "en": "Basemap",
    "es": "Mapa base",
    "fr": "Fond de carte",
    "it": "Mappa di base",
    "pt": "Mapa base",
}


@dataclass(frozen=True)
class Section:
    """A group of the layer list."""

    id: str
    label: str
    opened: bool = True


@dataclass(frozen=True)
class ThemeSpec:
    """A theme: the layers it lists top first, whether each is seen, and on which style."""

    id: str
    label: str
    layers: tuple[tuple[str, bool, str], ...]


@dataclass(frozen=True)
class ProjectSpec:
    """A project as QGIS gives it, its layers left out. The first theme is the one it opens on."""

    bounds: Bounds | None = None
    description: str | None = None
    language: str = ""
    sections: tuple[Section, ...] = ()
    themes: tuple[ThemeSpec, ...] = ()
    basemaps: tuple[Json, ...] = ()
    lost: tuple[Loss, ...] = ()


def bounds_json(bounds: Bounds) -> Json:
    """An extent as `profile.json` writes it: south-west corner, north-east corner."""
    west, south, east, north = (round(side, 6) for side in bounds)  # a tenth of a metre
    return {"bounds": [[south, west], [north, east]]}


_THEME_BAR = module_path("theme-selector")


def _given(draft: Draft, path: str, values: Mapping[str, Any]) -> Draft:
    """Sets what QGIS gives for keys of a file, under what the user set; `None` when it no longer
    gives a key."""
    file = draft.files.get(path) or DraftFile(path, {})
    if file.opened:
        return draft
    base = {**file.base, **values}
    after = replace(file, base={k: v for k, v in base.items() if v is not None})
    return draft if alike(draft.files.get(path), after) else with_files(draft, [after])


def _theme(theme: ThemeSpec) -> Json:
    layers = [
        {"id": i, "visible": seen, **({"style": style} if style else {})}
        for i, seen, style in theme.layers
    ]
    return {"id": theme.id, "label": theme.label, "type": "primary", "layers": layers}


def _with_basemaps(draft: Draft, fresh: tuple[Json, ...]) -> Draft:
    """The basemaps with those of QGIS. None is taken from an opened profile, nor its default one;
    those the user has edited only gain the ones they do not know."""
    held = as_object(content(draft, BASEMAPS_FILE).get("basemaps"))
    theirs = is_theirs(draft, BASEMAPS_FILE, "/basemaps") and bool(held)
    ids = {str(entry["id"]) for entry in fresh}
    others = {key: entry for key, entry in held.items() if theirs or key not in ids}
    chosen = any(as_object(entry).get("defaultBasemap") for entry in others.values())
    out = dict(others)
    for entry in fresh:
        if entry["id"] not in others:
            out[str(entry["id"])] = entry if chosen else {**entry, "defaultBasemap": True}
            chosen = True
    return set_list(draft, BASEMAPS_FILE, "basemaps", out) if out != held else draft


def _with_theme_bar(draft: Draft, several: bool) -> Draft:
    """The bar that offers the themes, shown when there comes to be a choice. In between, the user
    may have taken it away: it does not come back."""
    held = draft.files.get(THEMES_FILE)
    before = held is not None and len(as_list(held.base.get("themes"))) > 1
    if several == before or not (several or _THEME_BAR in draft.files):
        return draft
    return _given(draft, _THEME_BAR, {"enabled": several})


def _with_themes(draft: Draft, themes: tuple[ThemeSpec, ...]) -> Draft:
    """The themes; those the user edited only gain, on the first, the layers they do not know."""
    if not themes:
        return draft
    after = _given(
        _with_theme_bar(draft, len(themes) > 1),
        THEMES_FILE,
        {
            "defaultTheme": themes[0].id,
            "config": {"primaryThemes": {"enabled": len(themes) > 1}},
            "themes": [_theme(theme) for theme in themes],
        },
    )
    if not is_theirs(after, THEMES_FILE, "/themes"):
        return after
    held = entries(after, THEMES_FILE, "themes")
    known = {as_object(e).get("id") for t in held for e in as_list(t.get("layers"))}
    fresh = [e for e in _theme(themes[0])["layers"] if e["id"] not in known]
    if not held or not fresh:
        return after
    first = {**held[0], "layers": [*fresh, *as_list(held[0].get("layers"))]}
    return set_list(after, THEMES_FILE, "themes", [first, *held[1:]])


def put_project(spec: ProjectSpec) -> Command:
    """Takes the project again from QGIS: the user's settings are kept."""

    def apply(draft: Draft) -> Draft:
        root = draft.files[PROFILE_FILE].base
        given: Json = {}
        if spec.description is not None:
            given["description"] = spec.description or None
        if spec.bounds:
            given["map"] = {**as_object(root.get("map")), **bounds_json(spec.bounds)}
        out = _with_basemaps(_given(draft, PROFILE_FILE, given), spec.basemaps)
        return _with_themes(_with_own_sections(_with_look(out, spec), spec.sections), spec.themes)

    return Command("project", apply)


def _with_look(draft: Draft, spec: ProjectSpec) -> Draft:
    """The language, the groups of the layer list and, under them, the choice of the basemap, which
    GeoLeaf would otherwise put over the map."""
    held = draft.files.get(UI_FILE) or DraftFile(UI_FILE, {})
    if held.opened:
        return draft
    ui, manager = (as_object(held.base.get(key)) for key in ("ui", "layerManagerConfig"))
    language = spec.language or str(ui.get("language", ""))
    before = as_list(manager.get("sections"))
    groups = [s for s in before if s.get("id") != BASEMAP_SECTION]
    groups = _sections(spec.sections) or groups
    choice = _basemap_choice(draft, language, len(groups) + 1)
    look: Json = {
        "ui": {**ui, "showBaseLayerControls": False, **({"language": language} if language else {})}
    }
    if before or groups or choice:
        look["layerManagerConfig"] = {**manager, "sections": [*groups, *choice]}
    after = _given(draft, UI_FILE, look)
    known = any(s.get("id") == BASEMAP_SECTION for s in before)  # then taken away by the user
    return after if known else _gained(after, choice)


def _basemap_choice(draft: Draft, language: str, rank: int) -> list[Json]:
    """The section where the basemap is chosen, folded as in the profiles of GeoLeaf."""
    if not content(draft, BASEMAPS_FILE).get("basemaps"):
        return []
    label = _BASEMAP_LABELS.get(language, _BASEMAP_LABELS["en"])
    return [{"id": BASEMAP_SECTION, "label": label, "order": rank, "collapsedByDefault": True}]


def _gained(draft: Draft, choice: list[Json]) -> Draft:
    """The list the user has edited with the choice of the basemap."""
    shown = as_list(as_object(content(draft, UI_FILE).get("layerManagerConfig")).get("sections"))
    if not choice or any(as_object(s).get("id") == BASEMAP_SECTION for s in shown):
        return draft
    file = with_value(draft.files[UI_FILE], "/layerManagerConfig/sections", [*shown, *choice])
    return with_files(draft, [file])


def _with_own_sections(draft: Draft, sections: tuple[Section, ...]) -> Draft:
    """An opened profile only gains the groups its new layers are in."""
    file = draft.files.get(UI_FILE)
    if file is None or not file.opened:
        return draft
    used = {e.get("layerManagerId") for e in entries(draft, LAYERS_FILE, "layers")}
    manager = as_object(content(draft, UI_FILE).get("layerManagerConfig"))
    held = as_list(manager.get("sections"))
    known = {as_object(e).get("id") for e in held}
    new = [s for s in _sections(sections) if s["id"] in used - known]
    if not new or not held:  # without a list, GeoLeaf shows every group
        return draft
    return set_list(draft, UI_FILE, "layerManagerConfig", {**manager, "sections": [*held, *new]})


def _sections(sections: tuple[Section, ...]) -> list[Json]:
    return [
        {"id": s.id, "label": s.label, "order": rank, "collapsedByDefault": not s.opened}
        for rank, s in enumerate(sections, 1)
    ]


def order_layers(ids: list[str]) -> Command:
    """Lists the layers in this order; those of the profile that QGIS does not have come last."""

    def apply(draft: Draft) -> Draft:
        if LAYERS_FILE in draft.files and draft.files[LAYERS_FILE].opened:
            return draft
        held = entries(draft, LAYERS_FILE, "layers")
        place = {layer: rank for rank, layer in enumerate(ids)}
        after = sorted(held, key=lambda e: place.get(str(e.get("id")), len(place)))
        return set_list(draft, LAYERS_FILE, "layers", after) if after != held else draft

    return Command("order", apply)


def first_draft(label: str, bounds: Bounds, layers: list[LayerSpec]) -> Draft:
    """The draft of a new profile; layers go top first, all seen."""
    draft = empty_draft(identifier(label), bounds_json(bounds))
    root = draft.files[PROFILE_FILE]
    named = replace(root, base={**root.base, "label": label})
    shown = tuple((la.id, True, la.styles[0].id if la.styles else "") for la in layers)
    project = put_project(ProjectSpec(themes=(ThemeSpec(MAIN_THEME, label, shown),)))
    return grouped("new", [*map(put_layer, layers), project]).apply(with_files(draft, [named]))
