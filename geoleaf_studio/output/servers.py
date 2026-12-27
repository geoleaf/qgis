# SPDX-License-Identifier: GPL-2.0-or-later
"""The servers the user has saved, on this computer: never in a project, and without a password."""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, fields
from pathlib import Path

from ..profile.json_text import Json, JsonError, as_list, parse_object, source_text
from .publish import Mark
from .sftp import Client, Server

_SENT_KEPT = 200
_MARKS_KEPT = 20
_NONE: Mapping[str, str] = {}
_MARK = re.compile(r"[0-9a-f]{8}")


class Servers:
    """The saved servers, the keys accepted here, and what was last sent to each place."""

    def __init__(self, folder: Path) -> None:
        self._file, self._known = folder / "servers.json", folder / "known_hosts"

    def _read(self) -> Json:
        try:
            return self._held()
        except (OSError, JsonError):
            return {}

    def _held(self) -> Json:
        """What the file holds, to be written again: one that cannot be read is an error, never
        an empty list. One that is damaged is kept aside."""
        try:
            return parse_object(self._file.read_bytes())
        except FileNotFoundError:
            return {}
        except JsonError:
            self._file.replace(self._file.with_suffix(".damaged"))
            return {}

    def _write(self, content: Json) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        aside = self._file.with_suffix(".new")
        aside.write_text(source_text(content), encoding="utf-8", newline="\n")
        aside.replace(self._file)

    def _to_change(self) -> Json | None:
        """What the file holds, `None` when it cannot be read: it is then left as it is."""
        try:
            return self._held()
        except OSError:
            return None

    def _put(self, held: Json | None, **changed: object) -> None:
        if held is not None:
            with suppress(OSError):
                self._write({**held, **changed})

    def all(self) -> list[Server]:
        """The servers, in the order they were saved."""
        return [s for s in map(_server, as_list(self._read().get("servers"))) if s is not None]

    def save(self, servers: Sequence[Server]) -> None:
        self._write({**self._held(), "servers": [asdict(s) for s in servers]})

    def client(self, server: Server) -> Client:
        return Client(server, self._known)

    def last(self, address: str) -> str:
        """The digest of the `profile.json` last sent to a place; empty for none."""
        return str(_table(self._read().get("sent")).get(address, ""))

    def begin(self, address: str) -> Mark:
        """A mark for what a sending writes aside, kept until one ends: the next clears what a cut
        left. Two people sending at once never write the same file."""
        held = self._to_change()
        left = _table((held or {}).get("begun"))
        former = [str(m) for m in left.get(address) or [] if _MARK.fullmatch(str(m))]
        mark = Mark(secrets.token_hex(4), tuple(former))
        left[address] = [*former, mark.own][-_MARKS_KEPT:]
        self._put(held, begun=left)
        return mark

    def known(self, address: str) -> dict[str, str]:
        """The digests of the documents last sent to a place."""
        held = _table(_table(self._read().get("documents")).get(address))
        return {name: str(digest) for name, digest in held.items()}

    def note(self, address: str, digest: str, documents: Mapping[str, str] = _NONE) -> None:
        """Remembers what was just sent, to tell later a change made by someone else. The map is
        in service by then: a disk that refuses is no reason to say otherwise."""
        held = self._to_change()
        was = held or {}
        kept, left = _table(was.get("sent")), _table(was.get("begun"))
        kept.pop(address, None)
        kept[address] = digest
        left.pop(address, None)
        kept = dict(list(kept.items())[-_SENT_KEPT:])
        known = {**_table(was.get("documents")), address: dict(documents)}
        known = {place: files for place, files in known.items() if place in kept}
        self._put(held, sent=kept, begun=left, documents=known)


def _table(raw: object) -> Json:
    return dict(raw) if isinstance(raw, dict) else {}


def _server(raw: object) -> Server | None:
    """A server as it was saved; `None` for what is not one."""
    if not isinstance(raw, dict):
        return None
    given = {f.name: raw.get(f.name, f.default) for f in fields(Server)}
    texts = [given[f.name] for f in fields(Server) if f.name != "port"]
    if not all(isinstance(t, str) for t in texts) or type(given["port"]) is not int:
        return None
    return Server(**given)
