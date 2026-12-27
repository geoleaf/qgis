# SPDX-License-Identifier: GPL-2.0-or-later
"""The servers the user has saved, on this computer: never in a project, and without a password."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, fields
from pathlib import Path

from ..profile.json_text import Json, JsonError, parse_object, source_text
from .publish import Sent
from .sftp import Client, Server

_SENT_KEPT = 200


class Servers:
    """The saved servers, the keys accepted here, and what was last sent to each place."""

    def __init__(self, folder: Path) -> None:
        self._file, self._known = folder / "servers.json", folder / "known_hosts"

    def _read(self) -> Json:
        try:
            return parse_object(self._file.read_bytes())
        except (OSError, JsonError):
            return {}

    def _write(self, content: Json) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        aside = self._file.with_suffix(".new")
        aside.write_text(source_text(content), encoding="utf-8", newline="\n")
        aside.replace(self._file)

    def all(self) -> list[Server]:
        """The servers, in the order they were saved."""
        return [s for s in map(_server, self._read().get("servers") or []) if s is not None]

    def save(self, servers: Sequence[Server]) -> None:
        self._write({**self._read(), "servers": [asdict(s) for s in servers]})

    def client(self, server: Server) -> Client:
        return Client(server, self._known)

    def last(self, address: str) -> str:
        """The digest of the `profile.json` last sent to a place; empty for none."""
        sent = self._read().get("sent")
        return str(sent.get(address, "")) if isinstance(sent, dict) else ""

    def note(self, sent: Sent) -> None:
        """Remembers what was just sent, to tell later a change made by someone else."""
        held = self._read()
        former = held.get("sent")
        kept = dict(former) if isinstance(former, dict) else {}
        kept.pop(sent.address, None)
        kept[sent.address] = sent.digest
        self._write({**held, "sent": dict(list(kept.items())[-_SENT_KEPT:])})


def _server(raw: object) -> Server | None:
    """A server as it was saved; `None` for what is not one."""
    if not isinstance(raw, dict):
        return None
    given = {f.name: raw.get(f.name, f.default) for f in fields(Server)}
    texts = [given[f.name] for f in fields(Server) if f.name != "port"]
    if not all(isinstance(t, str) for t in texts) or type(given["port"]) is not int:
        return None
    return Server(**given)
