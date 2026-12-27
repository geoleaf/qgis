# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes a profile where the user said: beside it first, then in one move.

A failure leaves what was there. A profile already there is replaced only when the user has seen
it and said so, and a file in it that no profile holds is kept. Nothing here knows QGIS, hence no
translation: an error says what happened by its type and its fields.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..profile.compile import Compiled
from ..profile.json_text import JsonError, parse_object, source_text
from ..profile.paths import PROFILE_FILE, file_kind, is_safe_path

_MAX_PROFILE = 1 << 20


class TargetError(Exception):
    """The destination stands in the way; what is there was left alone."""

    def __init__(self, path: Path) -> None:
        super().__init__(str(path))
        self.path = path


class FolderMissingError(TargetError):
    """The chosen folder does not exist."""


class TargetForeignError(TargetError):
    """What is there is not a profile."""


class TargetExistsError(TargetError):
    """What is there appeared, or changed, since the user agreed to replace it."""


class TargetBusyError(TargetError):
    """Another program holds what is there, or the folder cannot be written."""


Stamp = tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Held:
    """What is at the destination: the name of the profile, its files, those that are not of a
    profile, and what tells whether anything has moved since."""

    path: Path
    label: str
    files: int
    foreign: tuple[str, ...]
    stamp: Stamp


@contextmanager
def staging(parent: Path) -> Iterator[Path]:
    """A hidden folder next to the target, gone at the end whatever happens."""
    if not parent.is_dir():
        raise FolderMissingError(parent)
    try:
        folder = Path(tempfile.mkdtemp(prefix=".geoleaf-", dir=parent))
    except OSError as error:
        raise TargetBusyError(parent) from error
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_documents(root: Path, profile: Compiled) -> None:
    """Adds the documents and the bundle to a folder that already holds the data."""
    for name, document in profile.documents.items():
        write_text(root / name, source_text(document))
    write_text(root / profile.bundle_file, profile.bundle_text)


def target_in(chosen: Path, profile_id: str) -> Path:
    """The folder of the profile: in the chosen one, or the chosen one if it is that profile."""
    itself = chosen.name == profile_id and (chosen / PROFILE_FILE).is_file()
    return chosen if itself else chosen / profile_id


def _walk(folder: Path) -> Iterator[tuple[str, os.stat_result]]:
    """Every file under a folder, links not followed: a link counts as a file."""
    for entry in sorted(os.scandir(folder), key=lambda e: e.name):
        path = Path(entry.path)
        if entry.is_dir(follow_symlinks=False) and not path.is_junction():
            yield from ((f"{entry.name}/{name}", stat) for name, stat in _walk(path))
        else:
            yield entry.name, entry.stat(follow_symlinks=False)


def _label(folder: Path) -> str | None:
    """The name a profile gives itself, `None` when there is no profile."""
    file = folder / PROFILE_FILE
    try:
        if not file.is_file() or file.stat().st_size > _MAX_PROFILE:
            return None
        held = parse_object(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, JsonError):
        return None
    name = held.get("label") or held.get("id")
    return name if isinstance(name, str) else None


def look_at(target: Path) -> Held | None:
    """What is at the destination, `None` when it is free."""
    if not target.exists() and not target.is_symlink():
        return None
    label = None if target.is_symlink() or target.is_junction() else _label(target)
    if label is None:
        raise TargetForeignError(target)
    try:
        found = list(_walk(target))
    except OSError as error:
        raise TargetBusyError(target) from error
    foreign = tuple(n for n, _ in found if not is_safe_path(n) or file_kind(n) is None)
    stamp = tuple((name, stat.st_size, stat.st_mtime_ns) for name, stat in found)
    return Held(target, label, len(found) - len(foreign), foreign, stamp)


def look_at_file(target: Path) -> Held | None:
    """The same for an archive, which is one file."""
    if not target.exists() and not target.is_symlink():
        return None
    if target.is_symlink() or not target.is_file():
        raise TargetForeignError(target)
    stat = target.stat()
    return Held(target, target.name, 1, (), ((target.name, stat.st_size, stat.st_mtime_ns),))


def settle(folder: Path, target: Path, agreed: Held | None) -> None:
    """Moves a finished folder to its place. `agreed` is what the user accepted to replace there:
    anything else is left alone."""
    held = look_at(target)
    if held != agreed:
        raise TargetExistsError(target)
    if held is None:
        folder.rename(target)
        return
    try:
        for name in held.foreign:
            place = folder / name
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target / name, place, follow_symlinks=False)
        aside = Path(tempfile.mkdtemp(prefix=".geoleaf-", dir=target.parent))
    except OSError as error:
        raise TargetBusyError(target) from error
    _swap(folder, target, aside)


def _swap(folder: Path, target: Path, aside: Path) -> None:
    """Puts a folder in place of another, or leaves both where they were."""
    before = aside / target.name
    try:
        target.rename(before)
    except OSError as error:
        aside.rmdir()
        raise TargetBusyError(target) from error
    try:
        folder.rename(target)
    except OSError as error:
        before.rename(target)  # if this fails too, the profile is whole in `aside`
        aside.rmdir()
        raise TargetBusyError(target) from error
    shutil.rmtree(aside, ignore_errors=True)
