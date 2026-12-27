# SPDX-License-Identifier: GPL-2.0-or-later
"""Remembers each profile as it was when it was last written or opened from here.

This is the common ground of the draft and of a profile changed elsewhere: without it, nobody can
tell which side moved. One file per profile, in a folder of this computer: nothing of it goes into
the QGIS project, and nothing leaves the computer.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..profile.changes import compare
from ..profile.json_text import Json, JsonError, parse_object, stringify
from ..profile.paths import README_FILE
from .source import digest_at, documents_at, stamps_at

_KEPT = 20
_OWN_DEPTH = 10
_MAX_TEXT = 32 << 20


@dataclass(frozen=True)
class Seen:
    """A profile as it was: its documents, the digest and the stamp of its other files, and the
    QGIS project it was written from."""

    path: str
    id: str
    project: str
    documents: Mapping[str, Json]
    digests: Mapping[str, str] = field(default_factory=dict)
    stamps: Mapping[str, tuple[int, int]] = field(default_factory=dict)


def _seen(text: str) -> Seen | None:
    try:
        raw = parse_object(text, _OWN_DEPTH)
        stamps = {str(k): (int(v[0]), int(v[1])) for k, v in raw["stamps"].items()}
        documents = {str(k): dict(v) for k, v in raw["documents"].items()}
        digests = {str(k): str(v) for k, v in raw["digests"].items()}
        path, name, project = (str(raw[k]) for k in ("path", "id", "project"))
        return Seen(path, name, project, documents, digests, stamps)
    except (JsonError, KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None


class Memory:
    """The last profiles seen, in a folder. What cannot be kept is forgotten, never a failure."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def _file(self, path: Path) -> Path:
        name = hashlib.sha256(str(path).casefold().encode("utf-8", "surrogatepass")).hexdigest()
        return self._folder / f"{name[:32]}.json"

    def _files(self) -> list[Path]:
        """The files kept, the latest first."""
        return sorted(
            self._folder.glob(f"{'[0-9a-f]' * 32}.json"),
            key=lambda f: f.stat().st_mtime_ns,
            reverse=True,
        )

    def at(self, path: Path) -> Seen | None:
        """The profile last seen at a path."""
        try:
            return _seen(self._file(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return None

    def of(self, path: Path, profile: str, project: str) -> Seen | None:
        """What a profile opened at a path comes from: the one seen there, or the last one of this
        name written from the same project, as a copy travels under other names."""
        here = self.at(path)
        if here is not None and here.id == profile:
            return here
        try:
            for file in self._files() if project else ():
                found = _seen(file.read_text(encoding="utf-8"))
                if found and found.id == profile and found.project == project:
                    return found
        except (OSError, UnicodeDecodeError):
            pass
        return None

    def adopt(self, paths: Iterable[Path], project: str) -> None:
        """Gives its name to a project that was saved after its profiles went out."""
        for seen in filter(None, map(self.at, paths)):
            self.put(replace(seen, project=project))

    def put(self, seen: Seen) -> None:
        raw: Json = {
            "path": seen.path,
            "id": seen.id,
            "project": seen.project,
            "documents": dict(seen.documents),
            "digests": dict(seen.digests),
            "stamps": {k: list(v) for k, v in seen.stamps.items()},
        }
        try:
            file, text = self._file(Path(seen.path)), stringify(raw)
            self._folder.mkdir(parents=True, exist_ok=True)
            file.unlink(missing_ok=True)
            if len(text) <= _MAX_TEXT:
                file.write_text(text, encoding="utf-8", newline="\n")
            for old in self._files()[_KEPT:]:
                old.unlink(missing_ok=True)
        except (OSError, UnicodeEncodeError):
            return


def see(path: Path, profile: str, project: str, digests: Mapping[str, str]) -> Seen:
    """A profile just written or opened, to be remembered."""
    held = {README_FILE: digest_at(path, README_FILE), **digests}
    return Seen(str(path), profile, project, documents_at(path), held, stamps_at(path))


_UNSEEN = (-1, 0)
"""The stamp of no file."""


def reopened(now: Seen, before: Seen | None, own: str) -> tuple[Seen, bool]:
    """A profile just opened, and whether its README holds more than was written. An opening does
    not take that file: what was added to it is still to be told at the next export. `own` is the
    digest of the one the plugin writes, for a profile never seen here."""
    known = before is not None and README_FILE in before.stamps
    then = before.digests.get(README_FILE, "") if before is not None and known else own
    stamp = before.stamps[README_FILE] if before is not None and known else _UNSEEN
    if README_FILE not in now.stamps or now.digests.get(README_FILE) == then:
        return now, False
    digests, stamps = {**now.digests, README_FILE: then}, {**now.stamps, README_FILE: stamp}
    return replace(now, digests=digests, stamps=stamps), True


def moved(seen: Seen, documents: Mapping[str, Json]) -> tuple[str, ...]:
    """The files of a profile that are not as they were seen, given the documents it holds now. A
    file with another date is read: a copy keeps the content and not always the date."""
    path, stamps = Path(seen.path), stamps_at(Path(seen.path))
    out = [c.path for c in compare(seen.documents, documents)]
    for name in sorted({*stamps, *seen.stamps}):
        now, then = stamps.get(name), seen.stamps.get(name)
        if now == then or (name == README_FILE and then is None):  # an older memory
            continue
        same_size = now is not None and then is not None and now[0] == then[0]
        if not same_size or digest_at(path, name) != seen.digests.get(name):
            out.append(name)
    return tuple(out)
