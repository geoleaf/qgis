# SPDX-License-Identifier: GPL-2.0-or-later
"""The changes a user can ask for. Each is one step of the history: a label, and a pure function
from a draft to the next. Undoing means going back to the draft before, never an inverse.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from .draft import (
    DataAsset,
    Draft,
    DraftError,
    DraftFile,
    alike,
    content,
    key_state,
    untouched,
    with_assets,
    with_files,
    with_links,
    with_value,
    without_key,
)
from .json_text import Json, as_list, as_object
from .paths import (
    BASEMAPS_FILE,
    CORE_DIR,
    LAYERS_DIR,
    LAYERS_FILE,
    PROFILE_FILE,
    STYLES_DIR,
    THEMES_FILE,
    is_identifier,
    is_safe_path,
    layer_config_path,
    layer_data_dir,
    layer_style_path,
    module_path,
)
from .pointer import key_path
from .spec import (
    BASEMAP,
    DATA,
    EVERYTHING,
    IMAGE,
    SERVED,
    SETTINGS,
    STYLES,
    LayerLink,
    LayerSpec,
)

_OF_DATA = ("geometry", "data", "plugin")
DATA_KINDS = (".geojson", ".fgb")
"""The files QGIS gives the features of a layer in."""
_FROM_QGIS = frozenset(
    {
        "id",
        "label",
        "zIndex",
        "geometry",
        "data",
        "plugin",
        "styles",
        "attributes",
        "time",
    }  # a layer
    | {"showIconsOnMap"}
    | {"style", "styleRules", "legend", "label", "labelScale", "scaleConfig"}  # a style
)
"""What QGIS answers for: absent from it, such a key goes. Any other key is the profile's own."""


@dataclass(frozen=True)
class Command:
    """One change. `label` and `names` say what it did, for the undo button."""

    label: str
    apply: Callable[[Draft], Draft]
    names: Mapping[str, str] = field(default_factory=dict)


def _edit(path: str, change: Callable[[DraftFile], DraftFile]) -> Callable[[Draft], Draft]:
    def apply(draft: Draft) -> Draft:
        file = draft.files.get(path)
        after = change(file) if file else None
        return draft if after is None or after is file else with_files(draft, [after])

    return apply


def set_value(path: str, pointer: str, value: Any) -> Command:
    """Sets one key of a file; a whole collection for a key edited element by element."""
    key_path(pointer)
    return Command("set", _edit(path, lambda f: with_value(f, pointer, value)), {"key": pointer})


def rename(label: str, profile_id: str) -> Command:
    """Names the profile, and the folder it goes out in."""
    _guarded(profile_id)

    def apply(draft: Draft) -> Draft:
        file = draft.files[PROFILE_FILE]
        after = with_value(with_value(file, "/label", label), "/id", profile_id)
        return draft if after is file else replace(with_files(draft, [after]), id=profile_id)

    return Command("rename", apply, {"name": label})


def switch_off(path: str, pointer: str) -> Command:
    """Takes one key out of a file, and every key under it."""
    key_path(pointer)
    return Command("switch-off", _edit(path, lambda f: without_key(f, pointer)), {"key": pointer})


def restore(path: str, pointer: str) -> Command:
    """Gives a key back the value QGIS or the opened profile gave it."""
    key_path(pointer)
    return Command("restore", _edit(path, lambda f: untouched(f, pointer)), {"key": pointer})


def _guarded(name: str) -> str:
    if not is_identifier(name):
        raise DraftError(name)
    return name


def add_module(module: str) -> Command:
    """Adds a module on its defaults."""
    path = module_path(_guarded(module))
    return Command(
        "add-module",
        lambda d: d if path in d.files else with_files(d, [DraftFile(path, {})]),
        {"name": module},
    )


def remove_module(module: str) -> Command:
    """Removes a module's file."""
    path = module_path(_guarded(module))
    return Command(
        "remove-module",
        lambda d: with_files(d, [], [path]) if path in d.files else d,
        {"name": module},
    )


def add_file(path: str, first: Json) -> Command:
    """Adds a file of the core the profile lacks, with its first content."""
    if not path.startswith(f"{CORE_DIR}/") or not is_safe_path(path):
        raise DraftError(path)
    return Command(
        "add-file", lambda d: d if path in d.files else with_files(d, [DraftFile(path, first)])
    )


def remove_file(path: str) -> Command:
    """Takes a file of the core out of the profile: GeoLeaf then does without it."""
    if not path.startswith(f"{CORE_DIR}/"):
        raise DraftError(path)
    return Command("remove-file", lambda d: with_files(d, [], [path]) if path in d.files else d)


def entries(draft: Draft, path: str, key: str) -> list[Json]:
    """The objects of a top-level list of a file, as it stands."""
    return [e for e in as_list(content(draft, path).get(key)) if isinstance(e, dict)]


def set_list(draft: Draft, path: str, key: str, values: list[Json] | Json) -> Draft:
    """The draft with a top-level collection replaced where it is held: among the settings of the
    user once they have edited it, in what QGIS gives until then."""
    file = draft.files.get(path) or DraftFile(path, {})
    if f"/{key}" in file.overrides:
        return with_files(draft, [with_value(file, f"/{key}", values)])
    return with_files(draft, [replace(file, base={**file.base, key: values})])


def themes_of(draft: Draft, layer: str) -> list[str]:
    """The themes that show a layer."""
    return [
        str(t.get("id"))
        for t in entries(draft, THEMES_FILE, "themes")
        if any(as_object(e).get("id") == layer for e in as_list(t.get("layers")))
    ]


def _layer_files(spec: LayerSpec) -> list[DraftFile]:
    head: Json = {"id": spec.id, "label": spec.label, "zIndex": spec.rank}
    if not spec.styles:  # an image: GeoLeaf refuses it a geometry and styles
        return [DraftFile(layer_config_path(spec.id), {**head, **spec.config})]
    styles = {
        "directory": STYLES_DIR,
        "default": f"{spec.styles[0].id}.json",
        "available": [{"id": s.id, "label": s.label, "file": f"{s.id}.json"} for s in spec.styles],
    }
    head["geometry"] = spec.geometry
    config = DraftFile(layer_config_path(spec.id), {**head, **spec.config, "styles": styles})
    return [
        config,
        *(
            DraftFile(layer_style_path(spec.id, s.id), {"id": s.id, **s.content})
            for s in spec.styles
        ),
    ]


def _merged(draft: Draft, fresh: DraftFile) -> DraftFile:
    """The file QGIS gives, with what the user set on the one it replaces, and the keys of an
    opened profile that QGIS knows nothing of. The same file when nothing differs."""
    held = draft.files.get(fresh.path)
    if held is None:
        return fresh
    foreign = {k: v for k, v in held.base.items() if k not in _FROM_QGIS}
    after = replace(held, base={**fresh.base, **foreign}, opened=False)
    named = {e["file"] for e in as_object(fresh.base.get("styles")).get("available", [])}
    if named and key_state(after, "/styles/default").value not in named:
        after = untouched(untouched(after, "/styles/default"), "/styles")
    return held if alike(held, after) else after


def _updated(held: DraftFile, fresh: DraftFile, takes: frozenset[str]) -> DraftFile:
    """The configuration of a layer of an opened profile, with only what the user takes of QGIS."""
    base, new = dict(held.base), fresh.base
    if DATA in takes:
        credit = as_object(base.get("data")).get("attribution")
        base = {k: v for k, v in base.items() if k not in _OF_DATA}
        base |= {k: new[k] for k in _OF_DATA if k in new}
        data = {k: v for k, v in as_object(base.get("data")).items() if k != "attribution"}
        base["data"] = {**data, "attribution": credit} if credit else data
    if STYLES in takes:
        base = {k: v for k, v in base.items() if k != "showIconsOnMap"}
        base |= {k: new[k] for k in ("styles", "showIconsOnMap") if k in new}
    if SETTINGS in takes:
        base |= {k: new[k] for k in ("label", "attributes", "time") if k in new}
        credit = as_object(new.get("data")).get("attribution")
        if credit:
            base["data"] = {**as_object(base.get("data")), "attribution": credit}
    after = replace(held, base=base)
    return held if alike(held, after) else after


def _own_styles(draft: Draft, spec: LayerSpec) -> list[Json]:
    """The styles of an opened profile that QGIS does not give: they stay."""
    folder = f"{LAYERS_DIR}/{spec.id}/{STYLES_DIR}/"
    given = {f"{s.id}.json" for s in spec.styles}
    names = [p[len(folder) :] for p, f in draft.files.items() if p.startswith(folder) and f.opened]
    config = draft.files.get(layer_config_path(spec.id))
    listed = as_list(as_object(config.base.get("styles")).get("available")) if config else []
    known = {e.get("file"): e for e in listed if isinstance(e, dict)}
    return [
        known.get(n, {"id": n[: -len(".json")], "label": n[: -len(".json")], "file": n})
        for n in names
        if n not in given
    ]


def _files_of(draft: Draft, spec: LayerSpec, takes: frozenset[str]) -> list[DraftFile]:
    """The files of a layer, what QGIS gives laid over what the draft holds."""
    config, *styles = _layer_files(spec)
    held = draft.files.get(config.path)
    own = _own_styles(draft, spec) if spec.styles else []
    if own:
        there = config.base["styles"]
        everything = {**there, "available": [*there["available"], *own]}
        config = replace(config, base={**config.base, "styles": everything})
    if held is None or not held.opened:
        return [_merged(draft, f) for f in (config, *styles)]
    first = _updated(held, config, takes)
    return [first, *(_merged(draft, f) for f in styles if STYLES in takes)]


def put_layer(spec: LayerSpec, link: LayerLink | None = None) -> Command:
    """Adds a layer, or takes it again from QGIS: the user's settings on it are kept."""
    _guarded(spec.id)
    for style in spec.styles:
        _guarded(style.id)

    def apply(draft: Draft) -> Draft:
        known = layer_config_path(spec.id) in draft.files
        takes_styles = link is None or STYLES in link.takes
        files = _files_of(draft, spec, link.takes if link else EVERYTHING)
        folder = f"{LAYERS_DIR}/{spec.id}/{STYLES_DIR}/"
        kept = {f.path for f in files}
        gone = [
            p
            for p, f in draft.files.items()
            if p.startswith(folder) and p not in kept and not f.opened and takes_styles
        ]
        same = not gone and all(draft.files.get(f.path) is f for f in files)
        out = draft if same else with_files(draft, files, gone)
        if link and draft.links.get(spec.id) != link:
            out = with_links(out, {spec.id: link})
        if (
            link and link.format in (SERVED, IMAGE) and DATA in link.takes
        ):  # nothing of it is copied any more
            data = [p for p in out.assets if p.startswith(f"{LAYERS_DIR}/{spec.id}/")]
            out = with_assets(out, [], data) if data else out
        out = _registered(out, spec)
        return _restyled(out, spec) if known and takes_styles else out

    return Command("put-layer", apply, {"name": spec.label})


def put_back(layer: str, documents: Mapping[str, Json], assets: Mapping[str, DataAsset]) -> Command:
    """Gives a layer back the files of the opened profile; the settings of the user stay."""
    prefix = f"{LAYERS_DIR}/{_guarded(layer)}/"

    def apply(draft: Draft) -> Draft:
        files = [
            replace(draft.files.get(p) or DraftFile(p, {}), base=d, opened=True)
            for p, d in documents.items()
            if p.startswith(prefix)
        ]
        there = {f.path for f in files}
        gone = [p for p in draft.files if p.startswith(prefix) and p not in there]
        data = [a for p, a in assets.items() if p.startswith(prefix)]
        kept = {a.path for a in data}
        stale = [p for p in draft.assets if p.startswith(prefix) and p not in kept]
        return with_assets(with_files(draft, files, gone), data, stale) if files else draft

    return Command("put-back", apply, {"name": layer})


def put_link(layer: str, link: LayerLink) -> Command:
    """Ties a layer or a basemap to its layer of QGIS, and reads nothing of it."""
    _guarded(layer)
    return Command("put-layer", lambda d: with_links(d, {layer: link}))


def is_theirs(draft: Draft, path: str, pointer: str) -> bool:
    """Whether a list is no longer that of QGIS: edited by the user, or of an opened profile."""
    file = draft.files.get(path)
    return file is not None and (file.opened or pointer in file.overrides)


def _registered(draft: Draft, spec: LayerSpec) -> Draft:
    """The list of layers with this one, in the section QGIS gives it unless the user has edited
    the list."""
    held = entries(draft, LAYERS_FILE, "layers")
    there = any(e.get("id") == spec.id for e in held)
    if there and is_theirs(draft, LAYERS_FILE, "/layers"):
        return draft
    entry: Json = {"id": spec.id, "configFile": layer_config_path(spec.id)}
    if spec.section:
        entry["layerManagerId"] = spec.section
    after = [{**e, **entry} if e.get("id") == spec.id else e for e in held]
    after = after if there else [*after, entry]
    return set_list(draft, LAYERS_FILE, "layers", after) if after != held else draft


def _restyled(draft: Draft, spec: LayerSpec) -> Draft:
    """The themes of a layer whose styles changed: none may name a style that is gone."""
    known = {s.id for s in spec.styles} | {e.get("id") for e in _own_styles(draft, spec)}

    def repaired(entry: Any) -> Any:
        if as_object(entry).get("id") != spec.id or entry.get("style") in (None, *known):
            return entry
        return {**entry, "style": spec.styles[0].id}

    themes = entries(draft, THEMES_FILE, "themes")
    after = [
        {**t, "layers": [repaired(e) for e in as_list(t.get("layers"))]} if "layers" in t else t
        for t in themes
    ]
    return set_list(draft, THEMES_FILE, "themes", after) if after != themes else draft


def _without_basemap(draft: Draft, basemap: str) -> Draft:
    held = as_object(content(draft, BASEMAPS_FILE).get("basemaps"))
    if basemap not in held:
        return draft
    kept = {key: entry for key, entry in held.items() if key != basemap}
    return set_list(draft, BASEMAPS_FILE, "basemaps", kept)


def remove_layer(layer: str) -> Command:
    """Removes a layer: its folder, its data, and every entry that names it; or a basemap."""
    prefix = f"{LAYERS_DIR}/{_guarded(layer)}/"

    def apply(draft: Draft) -> Draft:
        gone = [p for p in draft.files if p.startswith(prefix)]
        data = [p for p in draft.assets if p.startswith(prefix)]
        if layer in draft.links and draft.links[layer].format == BASEMAP:
            return _without_basemap(with_links(draft, {}, layer), layer)
        out = with_assets(with_files(draft, [], gone), [], data) if gone or data else draft
        out = with_links(out, {}, layer) if layer in out.links else out
        registry = entries(out, LAYERS_FILE, "layers")
        kept = [e for e in registry if e.get("id") != layer]
        if len(kept) != len(registry):
            out = set_list(out, LAYERS_FILE, "layers", kept)
        if themes_of(out, layer):
            out = set_list(out, THEMES_FILE, "themes", _themes_without(out, layer))
        return out

    return Command("remove-layer", apply, {"name": layer})


def _themes_without(draft: Draft, layer: str) -> list[Json]:
    return [
        {
            **theme,
            "layers": [e for e in as_list(theme.get("layers")) if as_object(e).get("id") != layer],
        }
        if "layers" in theme
        else theme
        for theme in entries(draft, THEMES_FILE, "themes")
    ]


def put_themes(themes: list[Json], default: str) -> Command:
    """Replaces the themes, and the one the map starts on."""

    def apply(draft: Draft) -> Draft:
        file = draft.files.get(THEMES_FILE) or DraftFile(THEMES_FILE, {})
        after = with_value(with_value(file, "/defaultTheme", default), "/themes", themes)
        return draft if after is file else with_files(draft, [after])

    return Command("themes", apply)


def put_data(layer: str, asset: DataAsset) -> Command:
    """Replaces the data files of a layer."""
    folder = f"{layer_data_dir(_guarded(layer))}/"
    if not asset.path.startswith(folder):
        raise DraftError(asset.path)

    def apply(draft: Draft) -> Draft:
        stale = [
            p
            for p in draft.assets  # a table joined to the layer, brought by a profile, stays
            if p.startswith(folder) and p != asset.path and p.endswith(DATA_KINDS)
        ]
        if draft.assets.get(asset.path) == asset and not stale:
            return draft
        return with_assets(draft, [asset], stale)

    return Command("put-data", apply, {"name": layer})


def grouped(label: str, commands: list[Command], names: Mapping[str, str] | None = None) -> Command:
    """Several changes as one step of the history."""

    def apply(draft: Draft) -> Draft:
        for command in commands:
            draft = command.apply(draft)
        return draft

    return Command(label, apply, names or {})
