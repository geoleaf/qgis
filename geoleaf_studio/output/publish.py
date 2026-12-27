# SPDX-License-Identifier: GPL-2.0-or-later
"""Sends a profile to a server so that a cut at any file leaves the former map in service.

The page reads `profile.json` first, which names the bundle, which names the data. The data goes
first, under names made from its content, then the documents and the bundle, and `profile.json`
last. Each file is written aside, then put in place in one move. Nothing is ever deleted on the
server, but for stale compressed copies: what is no longer read is only told.
"""

from __future__ import annotations

import gzip
import hashlib
import secrets
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..profile.json_text import Json, JsonError, parse_object
from ..profile.paths import LAYERS_DIR, PROFILE_FILE, README_FILE
from ..profile.publish import content_named
from .sftp import Client, ServerError, listed, path

_ASIDE = ".geoleaf-"
_BUNDLE = "profile-bundle."
Report = Callable[[float], bool]


class MovedError(ServerError):
    """The profile on the server is no longer the one the user agreed to replace."""


class NotProfileError(ServerError):
    """The folder on the server holds something else than a profile."""


@dataclass(frozen=True)
class There:
    """What the server holds at the place of a profile: the name of the profile and the digest of
    its `profile.json`, both empty when the place is free."""

    label: str = ""
    digest: str = ""
    bundled: bool = True


@dataclass(frozen=True)
class Sent:
    """What a sending did: the files written, their weight, those already there, and those that
    nothing reads any more, left on the server."""

    address: str
    digest: str
    files: int
    size: int
    spared: int
    unread: tuple[str, ...]


def _near() -> tempfile.TemporaryDirectory[str]:
    return tempfile.TemporaryDirectory(prefix="geoleaf-", ignore_cleanup_errors=True)


def test(client: Client) -> None:
    """Goes to the folder of the profiles, writes there and leaves nothing."""
    folder = client.server.place(f"{_ASIDE}{secrets.token_hex(4)}")
    with _near() as near:
        client.run([f"mkdir {path(folder)}", f"rmdir {path(folder)}"], Path(near))


def look(client: Client, profile: str) -> There:
    """What is at the place of a profile."""
    parent, place = client.server.place("").rstrip("/"), client.server.place(profile)
    with _near() as near:
        said = client.run(
            [
                f"ls -lan {path(parent or '/')}",
                f"-ls -lan {path(place)}",
                f"-get {path(f'{place}/{PROFILE_FILE}')} there",
            ],
            Path(near),
        )
        file = Path(near) / "there"
        if file.is_file():
            return _there(file.read_bytes())
        # A first sending cut short leaves files of ours, and no `profile.json`.
        if not all(map(_is_left, listed(said[1], place) or ())):
            raise NotProfileError(place)
        return There()


def _is_left(name: str) -> bool:
    return name == README_FILE or name.startswith((_ASIDE, _BUNDLE))


def _there(content: bytes) -> There:
    digest = hashlib.sha256(content).hexdigest()
    try:
        document: Json = parse_object(content)
    except JsonError:
        return There("?", digest, False)
    label = document.get("label") or document.get("id") or "?"
    return There(str(label), digest, isinstance(document.get("bundleFile"), str))


class _Sending:
    """One sending. Files are taken from `folder`, by their name on the server."""

    def __init__(self, client: Client, profile: str, folder: Path, near: Path) -> None:
        self._client, self._folder, self._near = client, folder, near
        self._place = client.server.place(profile)
        self._held: dict[str, dict[str, int] | None] = {}
        self._made: set[str] = set()
        self._rank = 0

    def on_server(self, name: str) -> str:
        return path(f"{self._place}/{name}" if name else self._place)

    def held(self, name: str) -> int | None:
        """The size of a file of the server."""
        folder, _, last = name.rpartition("/")
        return (self._held.get(folder) or {}).get(last)

    def survey(self, names: Sequence[str], go_on: Callable[[], bool]) -> None:
        """Lists the folders these files go in."""
        folders = sorted({"", *(n.rpartition("/")[0] for n in names)})
        ask = [f"-ls -lan {self.on_server(f)}" for f in folders]
        said = self._client.run(ask, self._near, lambda _done: go_on())
        for folder, lines in zip(folders, said, strict=True):
            place = f"{self._place}/{folder}" if folder else self._place
            self._held[folder] = listed(lines, place)

    def _folders(self, name: str) -> list[str]:
        """Makes the folders a file needs. One may be there without having been listed."""
        out, whole = [], ""
        for part in ["", *name.split("/")[:-1]]:
            whole = f"{whole}/{part}" if whole else part
            if self._held.get(whole) is None and whole not in self._made:
                self._made.add(whole)
                out.append(f"-mkdir {self.on_server(whole)}")
        return out

    def put(self, name: str, source: Path | None = None) -> list[str]:
        """Writes a file aside, then puts it in place in one move."""
        self._rank += 1
        here = str(self._rank)
        shutil.copyfile(source or self._folder / name, self._near / here)
        folder, slash, _ = name.rpartition("/")
        digest = hashlib.sha256(name.encode()).hexdigest()[:12]
        aside = self.on_server(f"{folder}{slash}{_ASIDE}{digest}")
        return [
            *self._folders(name),
            f"put {here} {aside}",
            f"chmod 644 {aside}",
            f"rename {aside} {self.on_server(name)}",
        ]

    def refreshed(self, name: str) -> list[str]:
        """The compressed copies some servers serve in place of a file must not outlive it."""
        out = []
        if self.held(f"{name}.gz") is not None:
            packed = self._near / "packed"
            packed.write_bytes(gzip.compress((self._folder / name).read_bytes(), mtime=0))
            out += self.put(f"{name}.gz", packed)
        if self.held(f"{name}.br") is not None:
            out.append(f"rm {self.on_server(f'{name}.br')}")
        return out

    def run(self, commands: Sequence[str], report: Callable[[int], bool]) -> None:
        self._client.run(commands, self._near, report)

    def verify(self, agreed: There, go_on: Callable[[], bool]) -> None:
        """Refuses to go on when someone else has published meanwhile."""
        file = self._near / "there"
        ask = f"-get {self.on_server(PROFILE_FILE)} {file.name}"
        self._client.run([ask], self._near, lambda _done: go_on())
        now = _there(file.read_bytes()).digest if file.is_file() else ""
        if now != agreed.digest:
            raise MovedError(self._place)

    def unread(self, names: set[str]) -> tuple[str, ...]:
        """The data and the bundles on the server that the new profile does not read."""
        out = []
        for folder, files in self._held.items():
            for file in files or {}:
                name = f"{folder}/{file}" if folder else file
                plain = name.removesuffix(".gz").removesuffix(".br")
                ours = folder.startswith(f"{LAYERS_DIR}/") or folder == "icons"
                if plain not in names and (ours or file.startswith(_BUNDLE)):
                    out.append(name)
        return tuple(sorted(out))


def send(client: Client, folder: Path, agreed: There, report: Report) -> Sent:
    """Sends the profile that a folder holds, named after it, over what the user `agreed` to
    replace. The data of the folder has its names made from its content."""
    names = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    sizes = {n: (folder / n).stat().st_size for n in names}
    data, documents, bundle = _sorted(names)
    with _near() as near:
        sending = _Sending(client, folder.name, folder, Path(near))
        sending.survey(names, lambda: report(1))
        new = [n for n in data if not (_is_named(folder, n) and sending.held(n) == sizes[n])]
        heavy = [(n, c) for n in new for c in sending.put(n)]
        if heavy:
            sending.run([c for _n, c in heavy], _share(heavy, sizes, report))
        sending.verify(agreed, lambda: report(90))
        texts = [c for n in documents for c in (*sending.put(n), *sending.refreshed(n))]
        last = [*sending.put(PROFILE_FILE), *sending.refreshed(PROFILE_FILE)]
        bundles = [c for n in bundle if sending.held(n) != sizes[n] for c in sending.put(n)]
        # Without a bundle, the page in service reads the documents themselves.
        parts = [*texts, *bundles, *last] if agreed.bundled else [*bundles, *last, *texts]
        sending.run(parts, lambda done: report(90 + 10 * done / len(parts)))
        written = [*new, *documents, *bundle, PROFILE_FILE]
        return Sent(
            client.server.address(folder.name),
            hashlib.sha256((folder / PROFILE_FILE).read_bytes()).hexdigest(),
            len(written),
            sum(sizes[n] for n in written),
            len(data) - len(new),
            sending.unread(set(names)),
        )


def _sorted(names: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    """The data, the documents and the bundle; `profile.json` goes by itself."""
    bundle = [n for n in names if n.startswith(_BUNDLE)]
    texts = [
        n
        for n in names
        if n != PROFILE_FILE and n not in bundle and (_is_document(n) or n == README_FILE)
    ]
    aside = {PROFILE_FILE, *bundle, *texts}
    return [n for n in names if n not in aside], texts, bundle


def _is_named(folder: Path, name: str) -> bool:
    """Whether the name of a file tells its content: the same name is then the same file."""
    with (folder / name).open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return content_named(name, digest) == name


def _is_document(name: str) -> bool:
    return name.endswith(".json") and "/data/" not in name


def _share(
    commands: Sequence[tuple[str, str]], sizes: Mapping[str, int], report: Report
) -> Callable[[int], bool]:
    """The share of the data sent, from the number of commands begun."""
    whole = sum(sizes[n] for n in {n for n, _c in commands}) or 1
    before, total = [0.0], 0
    for name, command in commands:
        total += sizes[name] if command.startswith("put ") else 0
        before.append(total)
    return lambda done: report(2 + 86 * before[max(done - 1, 0)] / whole)
