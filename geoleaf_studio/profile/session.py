# SPDX-License-Identifier: GPL-2.0-or-later
"""The draft as the user works on it: its history, and the text it is kept as in the QGIS project.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from .commands import Command
from .draft import DataAsset, Draft, DraftError, DraftFile
from .json_text import Json, JsonError, as_list, as_object, parse_object, stringify
from .paths import file_kind, is_safe_path
from .pointer import PointerError, key_path

HISTORY = 100
SNAPSHOT_VERSION = 1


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

    def modified(self) -> set[str]:
        """The paths added, removed or changed since the draft was opened."""
        before = {**self.origin.files, **self.origin.assets}
        after = {**self.draft.files, **self.draft.assets}
        return {p for p in {*before, *after} if before.get(p) != after.get(p)}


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
                    "removed": sorted(f.removed),
                }
                for f in draft.files.values()
            ],
            "assets": [
                {"path": a.path, "size": a.size, "digest": a.digest, "summary": a.summary}
                for a in draft.assets.values()
            ],
        }
    )


def _file(raw: Json) -> DraftFile:
    overrides = {str(key): value for key, value in as_list(raw.get("overrides"))}
    removed = frozenset(map(str, as_list(raw.get("removed"))))
    for pointer in (*overrides, *removed):
        key_path(pointer)
    return DraftFile(_path(raw), as_object(raw.get("base")), overrides, removed)


def _asset(raw: Json) -> DataAsset:
    size: Any = raw.get("size")
    summary = raw.get("summary")
    return DataAsset(
        _path(raw),
        size if isinstance(size, int) else 0,
        str(raw.get("digest", "")),
        summary if isinstance(summary, dict) else None,
    )


def _path(raw: Json) -> str:
    path = raw.get("path")
    if not isinstance(path, str) or not is_safe_path(path) or file_kind(path) is None:
        raise SnapshotError(str(path))
    return path


def from_snapshot(text: str) -> Draft:
    """The draft from its text. A project file comes from anywhere: any doubt refuses it whole."""
    try:
        raw = parse_object(text)
        if raw.get("version") != SNAPSHOT_VERSION:
            raise SnapshotError(str(raw.get("version")))
        files = [_file(as_object(f)) for f in as_list(raw.get("files"))]
        assets = [_asset(as_object(a)) for a in as_list(raw.get("assets"))]
        return Draft(str(raw.get("id")), {f.path: f for f in files}, {a.path: a for a in assets})
    except (JsonError, PointerError, DraftError, TypeError, ValueError) as error:
        raise SnapshotError(str(error)) from error
