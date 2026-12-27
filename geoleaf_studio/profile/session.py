# SPDX-License-Identifier: GPL-2.0-or-later
"""The draft as the user works on it: its history, and the text it is kept as in the QGIS project.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from .commands import Command
from .draft import DataAsset, Draft, DraftError, DraftFile, alike
from .json_text import Json, JsonError, parse_object, stringify
from .paths import PROFILE_FILE, Kind, file_kind, is_identifier, is_safe_path
from .pointer import PointerError, key_path
from .spec import EVERYTHING, FORMATS, PICTURES, LayerLink, StyleLink

HISTORY = 100
MAX_PRECISION = 15
SNAPSHOT_VERSION = 1
Entry = DraftFile | DataAsset
_OWN_DEPTH = 10  # what a snapshot nests a document in


class SnapshotError(ValueError):
    """The kept draft cannot be read back."""


@dataclass(frozen=True)
class Step:
    """A draft the history returns to, and the command that left it."""

    draft: Draft
    command: Command


@dataclass(frozen=True)
class Session:
    """The current draft, those before it (undo) and after it (redo), and the one it began with."""

    origin: Draft
    draft: Draft
    past: tuple[Step, ...] = ()
    future: tuple[Step, ...] = ()

    @classmethod
    def start(cls, draft: Draft) -> Session:
        return cls(draft, draft)

    def execute(self, command: Command) -> Session:
        """Applies a change. One that changes nothing leaves no step, and loses no redo."""
        after = command.apply(self.draft)
        if after is self.draft:
            return self
        past = (*self.past, Step(self.draft, command))[-HISTORY:]
        return replace(self, draft=after, past=past, future=())

    def undo(self) -> Session:
        """Goes back one change; itself when there is none."""
        if not self.past:
            return self
        step = self.past[-1]
        future = (Step(self.draft, step.command), *self.future)
        return replace(self, draft=step.draft, past=self.past[:-1], future=future)

    def redo(self) -> Session:
        """Applies again the change last undone; itself when there is none."""
        if not self.future:
            return self
        step = self.future[0]
        past = (*self.past, Step(self.draft, step.command))
        return replace(self, draft=step.draft, past=past, future=self.future[1:])

    def rebased(self, draft: Draft) -> Session:
        """The same history on a draft whose QGIS side was read again: no gesture of the user."""
        return replace(self, draft=draft)

    def modified(self) -> set[str]:
        """The paths added, removed or changed since the draft was opened."""
        before: dict[str, Entry] = {**self.origin.files, **self.origin.assets}
        after: dict[str, Entry] = {**self.draft.files, **self.draft.assets}
        return {p for p in {*before, *after} if not alike(before.get(p), after.get(p))}


def to_snapshot(draft: Draft) -> str:
    """The draft as text."""
    return stringify(
        {
            "version": SNAPSHOT_VERSION,
            "id": draft.id,
            "files": [
                {
                    "path": f.path,
                    "base": f.base,
                    "overrides": [[k, v] for k, v in f.overrides.items()],
                    "removed": list(f.removed),
                    "opened": f.opened,
                }
                for f in draft.files.values()
            ],
            "assets": [
                {"path": a.path, "size": a.size, "digest": a.digest, "summary": a.summary}
                for a in draft.assets.values()
            ],
            "links": {i: _link_json(link) for i, link in draft.links.items()},
            "origin": draft.origin,
        }
    )


def _held[T](raw: Any, kind: type[T]) -> T:
    """The value when it is of the kind the snapshot writes there; `True` is no number."""
    if not isinstance(raw, kind) or (isinstance(raw, bool) and kind is not bool):
        raise SnapshotError(f"{kind.__name__} expected")
    return raw


def _link_json(link: LayerLink) -> Json:
    return {
        "source": link.source,
        "styles": [[s.name, s.id] for s in link.styles],
        "fields": None if link.fields is None else list(link.fields),
        "precision": link.precision,
        "format": link.format,
        "takes": sorted(link.takes),
    }


def _style(raw: Any) -> StyleLink:
    name, style = _held(raw, list)
    if not is_identifier(style):
        raise SnapshotError("style")
    return StyleLink(_held(name, str), style)


def _link(layer: str, raw: Json) -> LayerLink:
    styles = tuple(map(_style, _held(raw.get("styles"), list)))
    fields, precision = raw.get("fields"), _held(raw.get("precision"), int)
    form = raw.get("format")
    distinct = len({s.id for s in styles}) == len(styles)
    fits = form in FORMATS and bool(styles) != (form in PICTURES)
    if not is_identifier(layer) or not distinct or not fits:
        raise SnapshotError(layer[:200])
    if not 0 <= precision <= MAX_PRECISION:
        raise SnapshotError("precision")
    names = None if fields is None else tuple(_held(f, str) for f in _held(fields, list))
    takes = frozenset(_held(t, str) for t in _held(raw.get("takes", list(EVERYTHING)), list))
    if not takes <= EVERYTHING:
        raise SnapshotError("takes")
    source = _held(raw.get("source"), str)
    return LayerLink(source, styles, names, precision, raw["format"], takes)


def _file(raw: Json) -> DraftFile:
    pairs = [_held(p, list) for p in _held(raw.get("overrides"), list)]
    overrides = {_held(key, str): value for key, value in pairs}
    removed = tuple(_held(p, str) for p in _held(raw.get("removed"), list))
    for pointer in (*overrides, *removed):
        key_path(pointer)
    if len(overrides) != len(pairs) or len(set(removed)) != len(removed):
        raise SnapshotError("a key twice")
    path = _path(raw, {Kind.JSON})
    opened = _held(raw.get("opened", False), bool)
    return DraftFile(path, _held(raw.get("base"), dict), overrides, removed, opened)


def _asset(raw: Json) -> DataAsset:
    size, summary = _held(raw.get("size"), int), raw.get("summary")
    if size < 0:
        raise SnapshotError("size")
    return DataAsset(
        _path(raw, {Kind.DATA, Kind.COMPANION}),
        size,
        _held(raw.get("digest"), str),
        None if summary is None else _held(summary, dict),
    )


def _path(raw: Json, kinds: set[Kind]) -> str:
    path = raw.get("path")
    if not isinstance(path, str) or not is_safe_path(path) or file_kind(path) not in kinds:
        raise SnapshotError(str(path)[:200])
    return path


def from_snapshot(text: str) -> Draft:
    """The draft from its text. A project file comes from anywhere: any doubt refuses it whole."""
    try:
        raw = parse_object(text, _OWN_DEPTH)
        if _held(raw.get("version"), int) != SNAPSHOT_VERSION:
            raise SnapshotError(str(raw["version"]))
        files = [_file(_held(f, dict)) for f in _held(raw.get("files"), list)]
        assets = [_asset(_held(a, dict)) for a in _held(raw.get("assets"), list)]
        paths = [f.path for f in files] + [a.path for a in assets]
        if len(set(paths)) != len(paths) or PROFILE_FILE not in paths:
            raise SnapshotError("a file twice, or no profile")
        links = {i: _link(i, _held(v, dict)) for i, v in _held(raw.get("links"), dict).items()}
        by_path = {f.path: f for f in files}
        by_name = {a.path: a for a in assets}
        origin = _held(raw.get("origin", ""), str)
        return Draft(_held(raw.get("id"), str), by_path, by_name, links, origin)
    except (JsonError, PointerError, DraftError, TypeError, ValueError) as error:
        raise SnapshotError(str(error)) from error
