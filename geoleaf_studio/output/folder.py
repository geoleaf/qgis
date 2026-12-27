# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes a profile where the user said: beside it first, then in one move.

A failure leaves what was there. A profile already there is replaced only when the user has seen
it and said so, and a file in it that no profile holds is kept. Nothing here knows QGIS, hence no
translation: an error says what happened by its type and its fields.
"""

from __future__ import annotations

import os
import secrets
import shutil
import stat
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..profile.compile import Compiled
from ..profile.json_text import Json, JsonError, parse_object, source_text
from ..profile.paths import PROFILE_FILE, README_FILE, Kind, file_kind, is_safe_path
from ..profile.schema import same
from ..profile.svg import is_plain_svg

_MAX_DOCUMENT = 16 << 20
_README_HEAD = 4096
_BUNDLE_NAME = "profile-bundle."
_PREFIX = ".geoleaf-"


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


class TargetSourceError(TargetError):
    """A layer of the project reads its data there."""


class TargetAsideError(TargetError):
    """The former profile could not be put back: it is whole at this path."""


Stamp = tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Held:
    """What is at the destination: the name of the profile, its files, those that are not of a
    profile, what tells whether anything has moved since, and its empty folders."""

    path: Path
    label: str
    files: int
    foreign: tuple[str, ...]
    stamp: Stamp
    empty: tuple[str, ...] = ()


def _hidden(parent: Path) -> Path:
    """A new hidden folder. `tempfile` would close it to everyone but the user, and the folder
    moved into place would keep that: a web server could not read it."""
    folder = parent / f"{_PREFIX}{secrets.token_hex(6)}"
    folder.mkdir()
    return folder


def _remove(folder: Path) -> None:
    """Removes a folder of ours, files marked read-only included, as those of git are."""

    def again(remove: Callable[[str], Any], path: str, _error: BaseException) -> None:
        with suppress(OSError):
            Path(path).chmod(stat.S_IWRITE | stat.S_IREAD)
            remove(path)

    shutil.rmtree(folder, onexc=again)


@contextmanager
def staging(parent: Path) -> Iterator[Path]:
    """A hidden folder next to the target, gone at the end whatever happens."""
    if not parent.is_dir():
        raise FolderMissingError(parent)
    try:
        folder = _hidden(parent)
    except OSError as error:
        raise TargetBusyError(parent) from error
    try:
        yield folder
    finally:
        _remove(folder)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_documents(
    root: Path, profile: Compiled, opened: Mapping[str, bytes] | None = None
) -> bool:
    """Adds the documents and the bundle to a folder that already holds the data. A document that
    says what the `opened` one says keeps its very bytes. True when all of them did."""
    texts, whole = opened or {}, True
    for name, document in profile.documents.items():
        held = texts.get(name)
        if held is not None and _says(held, document):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(held)
            continue
        write_text(root / name, source_text(document))
        whole = False
    write_text(root / profile.bundle_file, profile.bundle_text)
    return whole and profile.bundle_file in texts


def _says(content: bytes, document: Json) -> bool:
    try:
        return same(parse_object(content), document)
    except JsonError:
        return False


def target_in(chosen: Path, profile_id: str) -> Path:
    """The folder of the profile: in the chosen one, or the chosen one if it is that profile."""
    itself = chosen.name == profile_id and (chosen / PROFILE_FILE).is_file()
    return chosen if itself else chosen / profile_id


def _walk(folder: Path) -> Iterator[tuple[str, os.stat_result | None]]:
    """Every file under a folder, links not followed: a link counts as a file. A folder that holds
    nothing comes too, without a state."""
    entries = sorted(os.scandir(folder), key=lambda e: e.name)
    for entry in entries:
        path = Path(entry.path)
        if entry.is_dir(follow_symlinks=False) and not path.is_junction():
            inside = list(_walk(path))
            yield from ((f"{entry.name}/{name}", stat) for name, stat in inside)
            if not inside:
                yield entry.name, None
        else:
            yield entry.name, entry.stat(follow_symlinks=False)


def _document(file: Path) -> Json | None:
    """A JSON file of the folder, `None` for one that is not one, or is too big to be one."""
    try:
        if file.is_symlink() or not file.is_file() or file.stat().st_size > _MAX_DOCUMENT:
            return None
        return parse_object(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, JsonError):
        return None


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for held in value.values() if isinstance(value, dict) else value:
            yield from _texts(held)


def _foreign(folder: Path, names: list[str]) -> tuple[str, ...]:
    """The files no document of the profile names: someone put them there, they are kept."""
    kinds = {n: file_kind(n) if is_safe_path(n) else None for n in names}
    kinds = {n: None if _is_strange(folder / n, k) else k for n, k in kinds.items()}
    documents = [d for n, k in kinds.items() if k is Kind.JSON and (d := _document(folder / n))]
    cited = {text.rsplit("/", 1)[-1] for d in documents for text in _texts(d)}
    cited |= {f"{text}.json" for text in cited}  # a style may go by its identifier

    def is_ours(name: str) -> bool:
        kind, file = kinds[name], name.rsplit("/", 1)[-1]
        if name == README_FILE:
            return _BUNDLE_NAME in _head(folder / name)
        return name == PROFILE_FILE or kind is Kind.BUNDLE or (kind is not None and file in cited)

    return tuple(n for n in names if not is_ours(n))


def _is_strange(file: Path, kind: Kind | None) -> bool:
    """Whether a file is one that an opening leaves aside: no JSON, or more than a drawing."""
    if kind is Kind.JSON:
        return _document(file) is None
    if kind is None or file.suffix != ".svg":
        return False
    try:
        return not is_plain_svg(file.read_bytes())
    except OSError:
        return True


def _head(file: Path) -> str:
    try:
        with file.open(encoding="utf-8", errors="replace") as text:
            return text.read(_README_HEAD)
    except OSError:
        return ""


def look_at(target: Path) -> Held | None:
    """What is at the destination, `None` when it is free."""
    try:
        if not target.exists() and not target.is_symlink():
            return None
        linked = target.is_symlink() or target.is_junction()
        if target.is_dir() and not linked:
            os.scandir(target).close()  # a folder closed to the user is no foreign one
        root = None if linked else _document(target / PROFILE_FILE)
        label = root and (root.get("label") or root.get("id"))
        if not isinstance(label, str):
            raise TargetForeignError(target)
        found = list(_walk(target))
    except OSError as error:
        raise TargetBusyError(target) from error
    names = [name for name, stat in found if stat is not None]
    foreign = _foreign(target, names)
    empty = tuple(name for name, stat in found if stat is None)
    return Held(target, label, len(names) - len(foreign), foreign, _stamp(found), empty)


def _stamp(found: Iterable[tuple[str, os.stat_result | None]]) -> Stamp:
    return tuple((n, s.st_size, s.st_mtime_ns) if s else (n, 0, 0) for n, s in found)


def look_at_file(target: Path) -> Held | None:
    """The same for an archive, which is one file."""
    if not target.exists() and not target.is_symlink():
        return None
    if target.is_symlink() or not target.is_file():
        raise TargetForeignError(target)
    return Held(target, target.name, 1, (), _stamp([(target.name, target.stat())]))


def _keep(held: Held, folder: Path) -> None:
    """Takes along what is not of a profile. A new file has its place first: the former one then
    stands beside it, as `name.previous`."""
    for name in held.foreign:
        place = folder / name
        while place.exists():
            place = place.with_name(f"{place.stem}.previous{place.suffix}")
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(held.path / name, place, follow_symlinks=False)
    for name in held.empty:
        (folder / name).mkdir(parents=True, exist_ok=True)


def settle(folder: Path, target: Path, agreed: Held | None) -> None:
    """Moves a finished folder to its place. `agreed` is what the user accepted to replace there:
    anything else is left alone."""
    held = look_at(target)
    if held != agreed:
        raise TargetExistsError(target)
    try:
        if held is None:
            folder.rename(target)
            return
        _keep(held, folder)
        aside = _hidden(target.parent)
    except OSError as error:
        raise TargetBusyError(target) from error
    _swap(folder, held, aside)


def _swap(folder: Path, held: Held, aside: Path) -> None:
    """Puts a folder in place of another, or leaves both where they were."""
    target, before = held.path, aside / held.path.name
    try:
        target.rename(before)
    except OSError as error:
        aside.rmdir()
        raise TargetBusyError(target) from error
    try:
        if _stamp(_walk(before)) != held.stamp:  # written to while its files were being copied
            raise TargetExistsError(target)
        folder.rename(target)
    except (OSError, TargetExistsError) as error:
        _put_back(before, target)
        if isinstance(error, TargetExistsError):
            raise
        raise TargetBusyError(target) from error
    _remove(aside)


def _put_back(before: Path, target: Path) -> None:
    try:
        before.rename(target)
    except OSError as error:
        raise TargetAsideError(before) from error
    before.parent.rmdir()


def left_in(parent: Path) -> list[Path]:
    """The hidden folders an export could not remove, or was cut before it could."""
    return sorted(p for p in parent.glob(f"{_PREFIX}*") if p.is_dir())
