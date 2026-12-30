# SPDX-License-Identifier: GPL-2.0-or-later
"""A profile this project wrote, back from elsewhere: what was changed in it comes into the draft.

Three versions are compared: the profile as it was last seen, as it is now, and what the draft
says. What moved elsewhere comes in; what moved here stays; a key that moved on both sides keeps
the setting made here, and is named. Without the profile as it was, the draft stands in for it, and
nothing set here is ever undone.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Set
from dataclasses import dataclass, field, replace
from typing import Any

from .changes import ADDED, CHANGED, REMOVED, Change
from .commands import DATA_KINDS, put_back, remove_layer, set_list
from .draft import (
    DataAsset,
    Draft,
    DraftFile,
    content,
    key_state,
    untouched,
    with_assets,
    with_files,
    with_links,
    with_value,
    without_key,
)
from .icons import SPRITE, is_ours
from .json_text import Json, as_list, as_object
from .open_draft import Opened
from .paths import (
    BASEMAPS_FILE,
    LAYERS_DIR,
    LAYERS_FILE,
    PROFILE_FILE,
    THEMES_FILE,
    layer_config_path,
    layer_style_path,
)
from .pointer import format_pointer
from .retired import without_retired
from .schema import same

_DERIVED = {"id", "Files", "bundleFile"}
"""What `profile.json` gets at each writing: a difference there is no setting."""
_CREDITS = {"attribution", "licence"}
_LISTS = {(LAYERS_FILE, ("layers",)), (THEMES_FILE, ("themes",))}
_DEPTH = 40
"""A difference deeper than this is taken whole."""
Keys = tuple[Any, ...]


@dataclass(frozen=True)
class Merged:
    """`kept` came from elsewhere; `mine` was also changed here, and stays as set here; `here` is
    only in this project and goes out again; `left` follows QGIS, whatever was said elsewhere."""

    draft: Draft
    kept: tuple[Change, ...] = ()
    mine: tuple[Change, ...] = ()
    here: tuple[str, ...] = ()
    left: tuple[Change, ...] = ()


@dataclass(frozen=True)
class Sides:
    """What the draft writes from what it holds, what it would write with QGIS read again, and the
    profile when it was last seen, `None` when nobody remembers; with its other files' digests."""

    held: Mapping[str, Json]
    fresh: Mapping[str, Json]
    before: Mapping[str, Json] | None = None
    digests: Mapping[str, str] = field(default_factory=dict)


def _basemap(name: str) -> str:
    return f"{BASEMAPS_FILE}#{name}"


def parts_of(documents: Mapping[str, Json]) -> frozenset[str]:
    """What a profile is made of: its files, and its basemaps, which share one."""
    basemaps = as_object(documents.get(BASEMAPS_FILE, {}).get("basemaps"))
    return frozenset([*documents, *map(_basemap, basemaps)])


# What differs


def _differences(now: Any, before: Any, here: tuple[Any, ...], keys: Keys = ()) -> Iterator[Keys]:
    """The keys changed elsewhere, unless this project says the same already."""
    if same(now, before) or any(same(now, h) for h in here):
        return
    if not (isinstance(now, dict) and isinstance(before, dict)) or len(keys) >= _DEPTH:
        yield keys
        return
    inside = [h if isinstance(h, dict) else {} for h in here]
    for key in dict.fromkeys([*now, *before]):
        if key in now:
            yield from _differences(
                now[key], before.get(key), tuple(h[key] for h in inside if key in h), (*keys, key)
            )
        elif any(key in h for h in inside):
            yield (*keys, key)


def _at(document: Any, keys: tuple[str, ...]) -> tuple[bool, Any]:
    for key in keys:
        if not isinstance(document, dict) or key not in document:
            return False, None
        document = document[key]
    return True, document


def _is_config(path: str) -> bool:
    return path.startswith(f"{LAYERS_DIR}/") and path == layer_config_path(path.split("/")[1])


def _settings(path: str, document: Json, given: Set[str]) -> Json:
    """What a file says that neither the plugin nor QGIS writes by itself."""
    if path == PROFILE_FILE:
        return {k: v for k, v in document.items() if k not in _DERIVED}
    if not _is_config(path):
        return {k: v for k, v in document.items() if k != "id"} if "/styles/" in path else document
    out = {k: v for k, v in document.items() if k not in ("id", "geometry", "styles")}
    data = as_object(document.get("data"))
    return {**out, "data": {k: v for k, v in data.items() if k not in given}}


def _given(path: str, sides: Sides) -> set[str]:
    """The keys of the data that QGIS writes: where it is, and how it is read."""
    documents = [d.get(path, {}) for d in (sides.held, sides.fresh)]
    return {k for d in documents for k in as_object(d.get("data"))} - _CREDITS


# What was taken away, there or here


def _without(draft: Draft, part: str) -> Draft:
    """The draft without a part taken away elsewhere: a basemap, a layer, a style or a module."""
    if part.startswith(f"{BASEMAPS_FILE}#"):
        return remove_layer(part.partition("#")[2]).apply(draft)
    names = part.split("/")
    if names[0] == LAYERS_DIR and part == layer_config_path(names[1]):
        return remove_layer(names[1]).apply(draft)
    link = draft.links.get(names[1]) if names[0] == LAYERS_DIR else None
    if link is not None:
        styles = tuple(s for s in link.styles if layer_style_path(names[1], s.id) != part)
        if not styles:  # QGIS gives at least one
            return draft
        draft = with_links(draft, {names[1]: replace(link, styles=styles)})
    return with_files(draft, [], [part]) if part in draft.files else draft


def _layers_in(parts: Set[str]) -> set[str]:
    """The layers named by their configuration among parts."""
    named = {p.split("/")[1] for p in parts if p.startswith(f"{LAYERS_DIR}/")}
    return {i for i in named if layer_config_path(i) in parts}


def _entries_without(entries: Any, layers: set[str]) -> list[Any]:
    return [e for e in as_list(entries) if as_object(e).get("id") not in layers]


def _trimmed(documents: Mapping[str, Json], parts: Set[str]) -> dict[str, Json]:
    """The documents without parts that only one side has: the lists naming them say nothing."""
    out, layers = dict(documents), _layers_in(parts)
    if layers and LAYERS_FILE in out:
        listed = _entries_without(out[LAYERS_FILE].get("layers"), layers)
        out[LAYERS_FILE] = {**out[LAYERS_FILE], "layers": listed}
    if layers and "themes" in out.get(THEMES_FILE, {}):
        themes = [
            {**t, "layers": _entries_without(t["layers"], layers)}
            if "layers" in as_object(t)
            else t
            for t in as_list(out[THEMES_FILE]["themes"])
        ]
        out[THEMES_FILE] = {**out[THEMES_FILE], "themes": themes}
    held = as_object(out.get(BASEMAPS_FILE, {}).get("basemaps"))
    if any(_basemap(k) in parts for k in held):
        left = {k: v for k, v in held.items() if _basemap(k) not in parts}
        out[BASEMAPS_FILE] = {**out[BASEMAPS_FILE], "basemaps": left}
    return out


def _regrown(value: Any, held: Any, here: set[str]) -> Any:
    """A list of layers, or of themes, with the layers that are only in this project."""
    entries = [e for e in as_list(held) if isinstance(e, dict)]
    by_id = {e.get("id"): e for e in entries}
    if any("layers" in e for e in entries):  # themes
        return [
            {
                **t,
                "layers": _regrown(t["layers"], as_object(by_id.get(t["id"])).get("layers"), here),
            }
            if t.get("layers") is not None and t.get("id") in by_id
            else t
            for t in map(as_object, as_list(value))
        ]
    return [*as_list(value), *(e for e in entries if e.get("id") in here)]


# The three versions together


@dataclass
class _Merge:
    """The draft as it takes in the profile."""

    draft: Draft
    now: Mapping[str, Json]
    before: Mapping[str, Json]
    sides: Sides
    known: bool
    kept: list[Change]
    mine: list[Change]

    def _is_mine(self, file: DraftFile, keys: Keys) -> bool:
        """Whether a key was set here since the profile was last seen."""
        pointer = format_pointer(keys)
        under = any(k.startswith(f"{pointer}/") for k in (*file.overrides, *file.removed))
        if not under and not key_state(file, pointer).touched:
            return False
        held = _at(self.sides.held.get(file.path, {}), keys)
        return not self.known or not same(held, _at(self.before.get(file.path, {}), keys))

    def settings(self, whole: Mapping[str, Json], here: set[str]) -> None:
        """Takes the settings changed elsewhere, file by file. `whole` is what the draft wrote,
        `here` the layers that are only in it."""
        changed = []
        for path, document in self.now.items():
            file = self.draft.files.get(path)
            if file is None:
                continue
            given = _given(path, self.sides) if not file.opened else set()
            documents = (d.get(path, {}) for d in (self.now, self.before))
            there, then = (_settings(path, d, given) for d in documents)
            ours = (
                _settings(path, d.get(path, {}), given) for d in (self.sides.held, self.sides.fresh)
            )
            taken: list[Keys] = []
            both: list[Keys] = []
            for keys in _differences(there, then, tuple(ours)):
                (both if self._is_mine(file, keys) else taken).append(keys)
            for keys in taken:
                present, value = _at(document, keys)
                if (path, keys) in _LISTS:
                    value = _regrown(value, whole.get(path, {}).get(keys[0]), here)
                file = _with(file, format_pointer(keys), present, value)
            if file.opened:
                file = replace(file, base=document)
            changed.append(file)
            for keys_of, told in ((taken, self.kept), (both, self.mine)):
                if keys_of:
                    told.append(Change(path, CHANGED, tuple(map(format_pointer, keys_of))))
        self.draft = with_files(self.draft, changed)

    def layers(self, opened: Opened) -> None:
        """Gives the layers of an opened profile their files as they are now, and lists the styles
        of the others as they are there."""
        assets = {a.path: a for a in opened.assets}
        for layer in self.draft.layer_ids():
            path = layer_config_path(layer)
            if path not in self.now:
                continue
            if self.draft.files[path].opened:
                self.draft = put_back(layer, self.now, assets).apply(self.draft)
            elif layer in self.draft.links:
                self._styles(layer, path)

    def _styles(self, layer: str, path: str) -> None:
        link = self.draft.links[layer]
        styles, then = (as_object(d.get(path, {}).get("styles")) for d in (self.now, self.before))
        if not styles:
            return
        first = [s for s in link.styles if f"{s.id}.json" == styles.get("default")]
        moved = styles.get("default") != then.get("default")
        if moved and first and first[0] != link.styles[0]:
            here = f"{link.styles[0].id}.json" != then.get("default")
            change = Change(path, CHANGED, ("/styles/default",))
            if here and self.known:
                self.mine.append(change)
            else:
                rest = [s for s in link.styles if s != first[0]]
                after = replace(link, styles=(first[0], *rest))
                self.draft = with_links(self.draft, {layer: after})
                self.kept.append(change)
        file = self.draft.files[path]
        self.draft = with_files(self.draft, [replace(file, base={**file.base, "styles": styles})])


def _with(file: DraftFile, pointer: str, present: bool, value: Any) -> DraftFile:
    """A file with a key as it is elsewhere: read there when the file comes from an opened profile,
    a setting of the user otherwise."""
    if file.opened:
        return untouched(file, pointer)
    return with_value(file, pointer, value) if present else without_key(file, pointer)


def _absent(draft: Draft, opened: Opened, sides: Sides) -> tuple[Set[str], Set[str]]:
    """What the draft has and the profile lacks: taken away there, or new here. A file that came
    from an opened profile can only have been taken away."""
    mine, theirs = parts_of(sides.held), parts_of(opened.documents)
    came = {p for p, f in draft.files.items() if f.opened}
    gone = (mine - theirs) & (parts_of(sides.before or {}) | came)
    return gone, mine - theirs - gone


def _current(documents: Mapping[str, Json]) -> dict[str, Json]:
    return {p: without_retired(p, d) for p, d in documents.items()}


def merged_onto(draft: Draft, opened: Opened, sides: Sides) -> Merged:
    """The draft with what was changed in the profile it wrote. A setting GeoLeaf removed is no
    change: it does not come in."""
    opened = replace(opened, documents=_current(opened.documents))
    if sides.before is not None:
        sides = replace(sides, before=_current(sides.before))
    gone, here = _absent(draft, opened, sides)
    out = draft
    for part in sorted(gone):
        out = _without(out, part)
    left_here = parts_of(sides.before or {}) - parts_of(sides.held)
    now = _trimmed(opened.documents, left_here)
    held, fresh = (_trimmed(d, gone | here) for d in (sides.held, sides.fresh))
    before = sides.before if sides.before is not None else sides.held
    then = _trimmed(before, gone | here | left_here)
    told = replace(sides, held=held, fresh=fresh)
    work = _Merge(out, now, then, told, sides.before is not None, [], [])
    work.settings(sides.held, _layers_in(here))
    work.layers(opened)
    out, added = _with_additions(work.draft, opened, left_here)
    out, files = _other_files(out, opened, sides)
    kept = [Change(p, REMOVED) for p in _shown(gone)] + work.kept
    kept += [Change(p, ADDED) for p in _shown(added)]
    left = (*_left(out, opened, told, then), *files)
    return Merged(out, tuple(kept), tuple(work.mine), tuple(_shown(here)), left)


# What does not come in, and is said


def _listed(document: Json) -> Json:
    """The styles of a configuration, by file."""
    styles = as_list(as_object(document.get("styles")).get("available"))
    return {str(as_object(e).get("file")): e for e in styles}


def _left(
    draft: Draft, opened: Opened, sides: Sides, before: Mapping[str, Json]
) -> Iterator[Change]:
    """What was changed elsewhere in what QGIS gives: its source, its geometry, a style's name."""
    for path, now in opened.documents.items():
        file = draft.files.get(path)
        if file is None or file.opened or not _is_config(path):
            continue
        given = _given(path, sides)

        def own(document: Json, given: set[str] = given) -> Json:
            data = {k: v for k, v in as_object(document.get("data")).items() if k in given}
            return {"geometry": document.get("geometry"), "data": data}

        then, ours = before.get(path, {}), (sides.held.get(path, {}), sides.fresh.get(path, {}))
        found = [*_differences(own(now), own(then), tuple(map(own, ours)))]
        here, there = _listed(then), _listed(now)
        found += [("styles", n) for n in here if n in there and not same(here[n], there[n])]
        if found:
            yield Change(path, CHANGED, tuple(map(format_pointer, found)))


def _other_files(draft: Draft, opened: Opened, sides: Sides) -> tuple[Draft, list[Change]]:
    """The draft with the data and icons of the profile that QGIS does not give; and those it gives
    again although they were replaced elsewhere."""
    taken: list[DataAsset] = []
    left = []
    live = {i for i in draft.links if not _is_opened(draft, i)}
    for asset in opened.assets:
        layer = asset.path.split("/")[1] if asset.path.startswith(f"{LAYERS_DIR}/") else ""
        given = layer in live and asset.path.endswith(DATA_KINDS)
        if given or (asset.path == SPRITE and is_ours(draft)):
            if sides.digests.get(asset.path, asset.digest) != asset.digest:
                left.append(Change(asset.path, CHANGED))
        elif not _is_opened(draft, layer) and (not layer or layer in draft.layer_ids()):
            taken.append(asset)
    there = {a.path for a in opened.assets}
    gone = [p for p in draft.assets if not p.startswith(f"{LAYERS_DIR}/") and p not in there]
    gone = [p for p in gone if p != SPRITE or not is_ours(draft)]
    mixed = bool(taken) or any(f.opened for f in draft.files.values())
    out = with_assets(draft, taken, gone) if taken or gone else draft
    return replace(out, origin=opened.origin) if mixed else out, left


def _is_opened(draft: Draft, layer: str) -> bool:
    file = draft.files.get(layer_config_path(layer)) if layer else None
    return file is not None and file.opened


def _shown(parts: Set[str]) -> list[str]:
    """Parts by name, the styles of a whole layer left unsaid."""
    whole = {p for p in parts if p.startswith(f"{LAYERS_DIR}/") and p.endswith("_config.json")}
    folders = tuple(f"{LAYERS_DIR}/{p.split('/')[1]}/" for p in whole)
    return sorted(p for p in parts if p in whole or not p.startswith(folders))


def _with_additions(draft: Draft, opened: Opened, left_here: Set[str]) -> tuple[Draft, set[str]]:
    """The draft with the layers, modules and styles the profile gained elsewhere, and these. What
    was taken away here stays away."""
    new = [
        DraftFile(p, d, opened=True)
        for p, d in opened.documents.items()
        if p not in draft.files and p not in left_here
    ]
    added = {f.path for f in new}
    whole = _layers_in(added)
    # A style whose layer was taken away here has nowhere to go.
    ids = {*whole, *draft.layer_ids()}
    new = [f for f in new if not f.path.startswith(f"{LAYERS_DIR}/") or f.path.split("/")[1] in ids]
    if not new:
        return draft, set()
    prefixes = tuple(f"{LAYERS_DIR}/{i}/" for i in whole)
    out = with_files(draft, new)
    if prefixes:
        out = with_assets(out, [a for a in opened.assets if a.path.startswith(prefixes)])
    listed = {as_object(e).get("id") for e in as_list(content(out, LAYERS_FILE).get("layers"))}
    there = as_list(opened.documents.get(LAYERS_FILE, {}).get("layers"))
    missing = [e for e in there if as_object(e).get("id") in whole - listed]
    if missing:
        held = as_list(content(out, LAYERS_FILE).get("layers"))
        out = set_list(out, LAYERS_FILE, "layers", [*held, *missing])
    return out, {f.path for f in new}
