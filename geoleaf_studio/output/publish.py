# SPDX-License-Identifier: GPL-2.0-or-later
"""Sends a profile to a server so that a cut at any file leaves the former map in service.

The page reads `profile.json` first, which names the bundle, which names the data. The data goes
first, under names made from its content, then the documents and the bundle, and `profile.json`
last. Each file is written aside, then put in place in one move. Data that no document names has
no name of its own to take: what it replaces waits until the new map is in service. Nothing is
ever deleted on the server, but for stale compressed copies and what a cut left aside: what is no
longer read is only told.
"""

from __future__ import annotations

import gzip
import hashlib
import secrets
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..profile.json_text import Json, JsonError, parse_object
from ..profile.paths import LAYERS_DIR, PROFILE_FILE, README_FILE, Kind, file_kind, is_identifier
from ..profile.publish import content_named
from .sftp import Client, ServerError, listed, mode_of, path
from .spread import Group, spread

_ASIDE = ".geoleaf-"
_BUNDLE = "profile-bundle."
_SENT, _LAST = 80, 95
"""How far a sending is, of 100, once the data is there, then the documents."""
_OPEN = 0o055
"""What the program that serves a folder needs on it."""
Report = Callable[[float], bool]
GoOn = Callable[[], bool]


class MovedError(ServerError):
    """The profile on the server is no longer the one the user agreed to replace."""


class LateError(ServerError):
    """The new profile is in service, but what comes after it was not all sent."""

    def __init__(self, reason: str, address: str, digest: str) -> None:
        super().__init__(reason)
        self.address, self.digest = address, digest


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
class Mark:
    """What tells the files a sending writes aside, and those left by sendings cut short."""

    own: str
    left: tuple[str, ...] = ()


@dataclass(frozen=True)
class Terms:
    """What a sending goes by: what the user agreed to replace, its mark, and the digests of the
    documents the last one left there, when nothing has moved since."""

    agreed: There
    mark: Mark
    known: Mapping[str, str] = field(default_factory=dict)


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
    documents: Mapping[str, str] = field(default_factory=dict)


def _near() -> tempfile.TemporaryDirectory[str]:
    return tempfile.TemporaryDirectory(prefix="geoleaf-", ignore_cleanup_errors=True)


def test(client: Client, go_on: GoOn = lambda: True) -> None:
    """Goes to the folder of the profiles, writes there and leaves nothing."""
    folder = client.server.place(f"{_ASIDE}{secrets.token_hex(4)}")
    with _near() as near:
        ask = [f"mkdir {path(folder)}", f"rmdir {path(folder)}"]
        client.run(ask, Path(near), lambda _done: go_on())


def look(client: Client, profile: str, go_on: GoOn = lambda: True) -> There:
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
            lambda _done: go_on(),
        )
        file = Path(near) / "there"
        if file.is_file():
            return _there(file.read_bytes())
        # A first sending cut short leaves files of ours, and no `profile.json`.
        if not all(map(_is_left, listed(said[1]) or ())):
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

    def __init__(self, client: Client, folder: Path, near: Path, mark: Mark) -> None:
        self._client, self._folder, self._near, self._mark = client, folder, near, mark
        self._place = client.server.place(folder.name)
        self._held: dict[str, dict[str, int] | None] = {}
        self._layers: list[str] = []
        self._rank = 0

    def on_server(self, name: str) -> str:
        return path(f"{self._place}/{name}" if name else self._place)

    def held(self, name: str) -> int | None:
        """The size of a file of the server."""
        folder, _, last = name.rpartition("/")
        return (self._held.get(folder) or {}).get(last)

    def survey(self, names: Sequence[str], go_on: GoOn) -> None:
        """Lists the folders these files go in, and those above."""
        folders = {""}
        for name in names:
            parts = name.split("/")[:-1]
            folders |= {"/".join(parts[: n + 1]) for n in range(len(parts))}
        order = sorted(folders)
        ask = [Group([f"-ls -lan {self.on_server(f)}"]) for f in order]
        said = spread(self._client, ask, self._near, lambda _share: go_on())
        for folder, (lines,) in zip(order, said, strict=True):
            self._held[folder] = listed(lines)
            if folder == LAYERS_DIR:
                self._layers = [n for n in listed(lines, "d") or () if is_identifier(n)]

    def ready(self, go_on: GoOn) -> list[Group]:
        """Makes the folders that are not there. Gives what is left to do before the documents:
        opening those a strict server closes to the program that serves them, and clearing what a
        sending cut short left aside."""
        absent = [f for f, files in self._held.items() if files is None]
        out = []
        if absent:
            self.run([f"-mkdir {self.on_server(f)}" for f in absent], go_on)
            ask = [Group([f"-ls -la {self.on_server(f)}"]) for f in absent]
            said = spread(self._client, ask, self._near, lambda _share: go_on())
            for folder, (lines,) in zip(absent, said, strict=True):
                mode = mode_of(lines)
                if mode is not None and mode | _OPEN != mode:
                    out.append(f"chmod {mode | _OPEN:o} {self.on_server(folder)}")
        asides = tuple(f"{_ASIDE}{m}-" for m in self._mark.left)
        for folder, files in self._held.items():
            left = [f for f in files or () if asides and f.startswith(asides)]
            out += [f"-rm {self.on_server(f'{folder}/{f}' if folder else f)}" for f in left]
        return [Group([command]) for command in out]

    def put(self, name: str, source: Path | None = None) -> list[str]:
        """Writes a file aside, then puts it in place in one move, which is the last command."""
        self._rank += 1
        here = str(self._rank)
        shutil.copyfile(source or self._folder / name, self._near / here)
        folder, slash, _ = name.rpartition("/")
        digest = hashlib.sha256(name.encode()).hexdigest()[:12]
        aside = self.on_server(f"{folder}{slash}{_ASIDE}{self._mark.own}-{digest}")
        return [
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

    def both(self, name: str) -> list[str]:
        """Writes a file, and its compressed copy if there is one."""
        return [*self.put(name), *self.refreshed(name)]

    def run(self, commands: Sequence[str], go_on: GoOn) -> list[list[str]]:
        return self._client.run(commands, self._near, lambda _done: go_on())

    def spread(self, groups: Sequence[Group], report: Report, start: int, end: int) -> None:
        """Runs what may go in any order, from a share of the whole to another."""
        spread(self._client, groups, self._near, lambda s: report(start + (end - start) * s))

    def served(self, go_on: GoOn = lambda: True) -> str:
        """The digest of the `profile.json` in service; empty for none."""
        file = self._near / "there"
        file.unlink(missing_ok=True)
        self.run([f"-get {self.on_server(PROFILE_FILE)} {file.name}"], go_on)
        return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else ""

    def switch(self, parts: Sequence[str], turn: int, digest: str, report: Report) -> None:
        """Runs the last commands, in order. After the one that puts the new profile in service,
        at `turn`, a failure no longer means that nothing has changed."""
        try:
            self._client.run(
                parts, self._near, lambda done: report(_LAST + (100 - _LAST) * done / len(parts))
            )
        except ServerError as error:
            if error.begun > turn or (error.begun == turn and self._is_served(digest)):
                address = self._client.server.address(self._folder.name)
                raise LateError(error.reason, address, digest) from error
            raise

    def _is_served(self, digest: str) -> bool:
        try:
            return self.served() == digest
        except ServerError:
            return False

    def verify(self, agreed: There, go_on: GoOn) -> None:
        """Refuses to go on when someone else has published meanwhile."""
        if self.served(go_on) != agreed.digest:
            raise MovedError(self._place)

    def unread(self, names: set[str]) -> tuple[str, ...]:
        """The data and the bundles on the server that the new profile does not read."""
        out = []
        for folder, files in self._held.items():
            for file in files or {}:
                name = f"{folder}/{file}" if folder else file
                plain = name.removesuffix(".gz").removesuffix(".br")
                ours = folder.startswith(f"{LAYERS_DIR}/") or folder == "icons"
                aside = file.startswith(_ASIDE)
                if plain not in names and not aside and (ours or file.startswith(_BUNDLE)):
                    out.append(name)
        read = {n.split("/")[1] for n in names if n.startswith(f"{LAYERS_DIR}/")}
        out += [f"{LAYERS_DIR}/{layer}/" for layer in self._layers if layer not in read]
        return tuple(sorted(out))


def send(client: Client, folder: Path, terms: Terms, report: Report) -> Sent:
    """Sends the profile that a folder holds, named after it, over what the user agreed to
    replace. The data of the folder has its names made from its content."""
    names = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    sizes = {n: (folder / n).stat().st_size for n in names}
    data, texts, bundle = _sorted(names)
    digest, digests = _digest(folder / PROFILE_FILE), {n: _digest(folder / n) for n in texts}
    with _near() as near:
        sending = _Sending(client, folder, Path(near), terms.mark)
        sending.survey(names, lambda: report(1))
        before = sending.ready(lambda: report(2))
        documents = [
            n for n in texts if (terms.known.get(n), sending.held(n)) != (digests[n], sizes[n])
        ]
        named = [n for n in data if _is_named(folder, n)]
        loose = [n for n in data if n not in named]
        new = [n for n in named if sending.held(n) != sizes[n]]
        sending.spread([Group(sending.put(n), sizes[n]) for n in new], report, 3, _SENT)
        sending.verify(terms.agreed, lambda: report(_SENT))
        before += [Group(sending.put(n)) for n in loose if sending.held(n) is None]
        after = [n for n in loose if sending.held(n) is not None]
        late = [c for n in after for c in sending.both(n)]
        bundle = [n for n in bundle if sending.held(n) != sizes[n]]
        main = [c for n in bundle for c in sending.put(n)]
        main += sending.put(PROFILE_FILE)
        turn = len(main)
        if terms.agreed.bundled:
            before += [Group(sending.both(n)) for n in documents]
        else:  # the page in service reads the documents themselves
            late = [c for n in documents for c in sending.both(n)] + late
        sending.spread(before, report, _SENT, _LAST)
        main += [*sending.refreshed(PROFILE_FILE), *late]
        sending.switch(main, turn, digest, report)
        written = [*new, *loose, *documents, *bundle, PROFILE_FILE]
        return Sent(
            client.server.address(folder.name),
            digest,
            len(written),
            sum(sizes[n] for n in written),
            len(named) + len(texts) - len(new) - len(documents),
            sending.unread(set(names)),
            digests,
        )


def _sorted(names: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    """The data, the documents and the bundle; `profile.json` goes by itself."""
    kinds = {n: file_kind(n) for n in names if n != PROFILE_FILE}
    texts = (Kind.JSON, Kind.GENERATED)
    return (
        [n for n, k in kinds.items() if k not in (*texts, Kind.BUNDLE)],
        [n for n, k in kinds.items() if k in texts],
        [n for n, k in kinds.items() if k is Kind.BUNDLE],
    )


def _is_named(folder: Path, name: str) -> bool:
    """Whether the name of a file tells its content: the same name is then the same file."""
    return content_named(name, _digest(folder / name)) == name


def _digest(file: Path) -> str:
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()
