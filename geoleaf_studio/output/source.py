# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads a profile from a folder or a zip. All of it is untrusted, the archive most of all.

Nothing is unpacked: names are checked against the closed list of a profile, sizes are counted on
the bytes actually read, and a file out of the list is set aside and named, never kept on the quiet.
The limits are those of the studio of GeoLeaf-JS.
"""

from __future__ import annotations

import hashlib
import os
import stat
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import IO, Protocol

from ..profile.advice import PRIVATE, is_private_file, private_in
from ..profile.draft import DataAsset
from ..profile.inspect_data import summarize
from ..profile.json_text import Json, JsonError, parse, parse_object
from ..profile.open_draft import Opened, SetAside, opened_id
from ..profile.paths import PROFILE_FILE, README_FILE, Kind, file_kind, identifier, is_safe_path
from ..profile.svg import is_plain_svg

MAX_ENTRIES = 4000
MAX_FILE = 50 << 20
MAX_TOTAL = 200 << 20
MAX_DOCUMENTS = 4 << 20
"""What is parsed whole, documents and icons together: parsed, it can take twenty times its size."""
MAX_WEIGHT = 4_000_000
"""What a data file may weigh once parsed, counted before: two for an object, one for an array."""
_MAX_RATIO = 200
_RATIO_FLOOR = 1 << 20
_BLOCK = 1 << 18
_MAX_DIRECTORY = MAX_ENTRIES * 2048
_FOLDERS = ("config", "icons", "layers")
_END = b"PK\x05\x06"
_END_64 = b"PK\x06\x07"
_LOCATOR_SIZE = 20
_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
"""The others unpack a whole file at the first read, whatever is asked."""
_END_SIZE = 22
_SIXTEEN = 0xFFFF
_BROKEN = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, ValueError)
"""What `zipfile` raises on a damaged archive, a name it cannot decode among them."""
Step = Callable[[], bool]


class OpenRefusedError(Exception):
    """This is not a profile that can be opened; `why` is a code."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


class OriginChangedError(Exception):
    """A file of the opened profile is no longer what it was."""


class OpenCancelledError(Exception):
    """The user stopped the opening."""


class Source(Protocol):
    """The files of a profile, by their path in it."""

    names: Mapping[str, str]
    aside: tuple[SetAside, ...]
    label: str

    def chunks(self, name: str) -> Iterator[bytes]:
        """The bytes of a file, block by block."""

    def stamp(self, name: str) -> tuple[int, int]:
        """What tells without reading it that a file moved: its size, and its date or its sum."""


class _Folder:
    """A folder. No link is followed, and only the folders a profile has are entered."""

    def __init__(self, root: Path) -> None:
        self.label = root.name
        if not (root / PROFILE_FILE).is_file():
            raise OpenRefusedError("no-profile")
        aside: list[SetAside] = []
        names: dict[str, str] = {}
        for folder, inside, files in os.walk(root, onerror=_raised):
            here = Path(folder)
            top = here == root
            for name in list(inside):
                path = here / name
                linked = path.is_symlink() or path.is_junction()
                if linked or (top and name not in _FOLDERS):
                    inside.remove(name)
                    shown = f"{path.relative_to(root).as_posix()}/"
                    aside.append(SetAside(shown, "link" if linked else "not-in-profile"))
            for name in files:
                path = here / name
                shown = path.relative_to(root).as_posix()
                if path.is_symlink():
                    aside.append(SetAside(shown, "link"))
                else:
                    names[shown] = str(path)
            if len(names) > MAX_ENTRIES:
                raise OpenRefusedError("too-many-entries")
        self.names: Mapping[str, str] = _distinct(names, aside)
        self.aside = tuple(aside)

    def stamp(self, name: str) -> tuple[int, int]:
        state = Path(self.names[name]).stat()
        return state.st_size, state.st_mtime_ns

    def chunks(self, name: str) -> Iterator[bytes]:
        with Path(self.names[name]).open("rb") as file:
            yield from _blocks(file)


class _Zip:
    """An archive. The sizes it declares are never believed."""

    def __init__(self, path: Path, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        found = [e for e in archive.infolist() if not e.is_dir()]
        if len(found) > MAX_ENTRIES:
            raise OpenRefusedError("too-many-entries")
        named = [e.orig_filename for e in found]
        folder = _wrapping(named)
        self.label = folder or path.stem
        prefix = f"{folder}/" if folder else ""
        self._entries: dict[str, zipfile.ZipInfo] = {}
        aside: list[SetAside] = []
        for entry, raw in zip(found, named, strict=True):
            name = raw.removeprefix(prefix)
            if not raw.startswith(prefix):
                aside.append(SetAside(raw, "not-in-profile"))
            elif stat.S_ISLNK(entry.external_attr >> 16):
                aside.append(SetAside(name, "link"))
            elif name in self._entries:
                aside.append(SetAside(name, "duplicate"))
            else:
                self._entries[name] = entry
        self.names: Mapping[str, str] = _distinct({n: n for n in self._entries}, aside)
        self.aside = tuple(aside)

    def stamp(self, name: str) -> tuple[int, int]:
        entry = self._entries[name]
        return entry.file_size, entry.CRC

    def chunks(self, name: str) -> Iterator[bytes]:
        entry, size = self._entries[name], 0
        if entry.flag_bits & 1:
            raise OpenRefusedError("encrypted")
        if entry.compress_type not in _METHODS:
            raise OpenRefusedError("method")
        try:
            with self._archive.open(entry) as file:
                for block in _blocks(file):
                    size += len(block)
                    if size > _RATIO_FLOOR and size > _MAX_RATIO * max(entry.compress_size, 1):
                        raise OpenRefusedError("ratio")
                    yield block
        except (*_BROKEN, OSError) as error:
            raise OpenRefusedError("corrupt") from error


def _raised(error: OSError) -> None:
    raise error


def _distinct(names: Mapping[str, str], aside: list[SetAside]) -> dict[str, str]:
    """The files whose names differ by more than case: two of them would be one on Windows."""
    out: dict[str, str] = {}
    seen: set[str] = set()
    for name, place in names.items():
        if name.casefold() in seen:
            aside.append(SetAside(name, "duplicate"))
        else:
            seen.add(name.casefold())
            out[name] = place
    return out


def _blocks(file: IO[bytes]) -> Iterator[bytes]:
    while block := file.read(_BLOCK):
        yield block


def _wrapping(names: list[str]) -> str:
    """The one folder an archive may wrap a profile in, a README beside it left aside."""
    if PROFILE_FILE in names:
        return ""
    folders = {n.partition("/")[0] for n in names if n.endswith(f"/{PROFILE_FILE}")}
    tops = [f for f in folders if f"{f}/{PROFILE_FILE}" in names]
    if len(tops) != 1:
        raise OpenRefusedError("several-profiles" if tops else "no-profile")
    return tops[0]


def _check_directory(path: Path) -> None:
    """Refuses an archive whose list of files is itself a trap: it is read whole, in memory."""
    size = path.stat().st_size
    if size > MAX_TOTAL:
        raise OpenRefusedError("too-large")
    with path.open("rb") as file:
        # A comment as long as it can be must not push the locator of a second list out of sight.
        file.seek(max(0, size - _LOCATOR_SIZE - _END_SIZE - _SIXTEEN))
        tail = file.read()
    at = tail.rfind(_END)
    if at < 0 or len(tail) - at < _END_SIZE:
        raise OpenRefusedError("not-a-zip")
    if tail[max(0, at - _LOCATOR_SIZE) : at].startswith(_END_64):  # a second, larger count
        raise OpenRefusedError("too-many-entries")
    entries, directory = struct.unpack_from("<HI", tail, at + 10)
    if entries >= _SIXTEEN or directory > _MAX_DIRECTORY:
        raise OpenRefusedError("too-many-entries")


@contextmanager
def source_at(path: Path) -> Iterator[Source]:
    """The files at a path, a folder or an archive."""
    if path.is_dir():
        yield _Folder(path)
        return
    if not path.is_file():
        raise OpenRefusedError("missing")
    _check_directory(path)
    try:
        archive = zipfile.ZipFile(path)
    except _BROKEN as error:
        raise OpenRefusedError("not-a-zip") from error
    with archive:
        yield _unwrapped(path, archive)


def _unwrapped(path: Path, archive: zipfile.ZipFile) -> Source:
    source = _Zip(path, archive)
    if PROFILE_FILE not in source.names:
        raise OpenRefusedError("no-profile")
    return source


def whole(source: Source, name: str, limit: int) -> bytes:
    """A file held in memory, refused past its limit."""
    held = bytearray()
    for block in source.chunks(name):
        held += block
        if len(held) > limit:
            raise OpenRefusedError("too-large")
    return bytes(held)


def _data(source: Source, name: str, limit: int) -> tuple[DataAsset | None, int]:
    """A file kept as bytes, `None` for an icon that holds more than a drawing; and its size."""
    held = whole(source, name, limit)
    if 2 * held.count(b"{") + held.count(b"[") > MAX_WEIGHT:
        raise OpenRefusedError("too-large")
    if name.endswith(".svg") and not is_plain_svg(held):
        return None, len(held)
    summary = None
    if file_kind(name) is Kind.DATA and name.endswith(("json", "geojson")):
        try:
            document = parse(held)
        except JsonError:
            document = None
        if isinstance(document, dict) and document.get("type") == "FeatureCollection":
            summary = summarize(document)
            private = private_in(document)
            summary |= {PRIVATE: private} if private else {}
    if summary is None and is_private_file(held):
        summary = {PRIVATE: {"": 1}}
    return DataAsset(name, len(held), hashlib.sha256(held).hexdigest(), summary), len(held)


def read_profile(path: Path, go_on: Step = lambda: True) -> Opened:
    """The profile at a path, with what was set aside and why."""
    with source_at(path) as source:
        documents: dict[str, Json] = {}
        assets: list[DataAsset] = []
        aside, total, parsed = list(source.aside), 0, 0
        for name in source.names:
            if not go_on():
                raise OpenCancelledError
            kind = file_kind(name) if is_safe_path(name) else None
            if kind is None:
                why = "not-in-profile" if is_safe_path(name) else "unsafe-path"
                aside.append(SetAside(name, why))
            elif kind is Kind.JSON:
                raw = whole(source, name, MAX_DOCUMENTS - parsed)
                total += len(raw)
                parsed += len(raw)
                try:
                    documents[name] = parse_object(raw)
                except JsonError:
                    aside.append(SetAside(name, "invalid-json"))
            elif kind in (Kind.DATA, Kind.COMPANION):
                drawn = name.endswith(".svg")
                asset, size = _data(source, name, MAX_DOCUMENTS - parsed if drawn else MAX_FILE)
                total += size
                parsed += size if drawn else 0
                if asset is None:
                    aside.append(SetAside(name, "not-sanitized"))
                else:
                    assets.append(asset)
            if total > MAX_TOTAL:
                raise OpenRefusedError("too-large")
        if PROFILE_FILE not in documents:
            raise OpenRefusedError("no-profile")
        found = opened_id(documents[PROFILE_FILE], identifier(source.label))
    return Opened(found, documents, tuple(assets), tuple(aside), str(path))


def documents_at(path: Path) -> dict[str, Json]:
    """The documents of a profile, those that can be read; nothing for what is not a profile."""
    out: dict[str, Json] = {}
    total = 0
    try:
        with source_at(path) as source:
            for name in source.names:
                if is_safe_path(name) and file_kind(name) is Kind.JSON:
                    raw = whole(source, name, MAX_DOCUMENTS - total)
                    total += len(raw)
                    with suppress(JsonError):
                        out[name] = parse_object(raw)
    except (OpenRefusedError, OSError):
        return {}
    return out


def stamps_at(path: Path) -> dict[str, tuple[int, int]]:
    """The data and companion files of a profile and its README, each with what tells that it
    moved."""
    kinds = (Kind.DATA, Kind.COMPANION, Kind.GENERATED)
    try:
        with source_at(path) as source:
            names = [n for n in source.names if is_safe_path(n) and file_kind(n) in kinds]
            return {n: source.stamp(n) for n in names}
    except (OpenRefusedError, OSError):
        return {}


def digest_at(path: Path, name: str) -> str:
    """The digest of a file of a profile, empty when it cannot be read."""
    digest = hashlib.sha256()
    try:
        with source_at(path) as source:
            for block in source.chunks(name) if name in source.names else ():
                digest.update(block)
    except (OpenRefusedError, OSError):
        return ""
    return digest.hexdigest()


def same_readme(one: Path, other: Path) -> bool:
    """Whether two profiles have the same README."""
    return digest_at(one, README_FILE) == digest_at(other, README_FILE)


def copy_assets(path: Path, wanted: Mapping[str, DataAsset], folder: Path, go_on: Step) -> None:
    """Copies files of an opened profile, each checked to be the one that was opened."""
    with source_at(path) as source:
        for name, asset in wanted.items():
            if not go_on():
                raise OpenCancelledError
            if name not in source.names:
                raise OriginChangedError(name)
            target, digest = folder / name, hashlib.sha256()
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("wb") as out:
                for block in source.chunks(name):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != asset.digest:
                raise OriginChangedError(name)


def texts_at(path: Path) -> dict[str, bytes]:
    """The documents, the bundle and the README of an opened profile, as they are written there."""
    kinds = (Kind.JSON, Kind.BUNDLE, Kind.GENERATED)
    with source_at(path) as source:
        return {
            n: whole(source, n, MAX_FILE)
            for n in source.names
            if is_safe_path(n) and file_kind(n) in kinds
        }
