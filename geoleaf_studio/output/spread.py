# SPDX-License-Identifier: GPL-2.0-or-later
"""Runs commands whose order does not count over a few connections at once: far from the server,
each command waits for several crossings, and one line would do nothing else than wait."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from .sftp import Client, CutError, ServerError

_LINES = 4
_LOAD = 6
"""How many groups make a connection of their own worth opening."""
_TICK = 0.2


@dataclass(frozen=True)
class Group:
    """Commands that go together, in order, and their share of the work."""

    commands: Sequence[str]
    weight: float = 1


@dataclass
class _Line:
    """What one connection has to do, and how far it is."""

    groups: Sequence[Group]
    done: float = 0
    said: list[list[list[str]]] = field(default_factory=list)

    def run(self, client: Client, folder: Path, stop: Event) -> None:
        commands, before, total = [], [0.0], 0.0
        for group in self.groups:
            for rank, command in enumerate(group.commands, 1):
                commands.append(command)
                total += group.weight if rank == len(group.commands) else 0
                before.append(total)

        def go_on(begun: int) -> bool:
            self.done = before[max(begun - 1, 0)]
            return not stop.is_set()

        try:
            said = client.run(commands, folder, go_on)
        except Exception:
            stop.set()
            raise
        self.done = total
        for group in self.groups:
            self.said.append(said[: len(group.commands)])
            said = said[len(group.commands) :]


def spread(
    client: Client, groups: Sequence[Group], folder: Path, report: Callable[[float], bool]
) -> list[list[list[str]]]:
    """Runs the groups, and gives what the commands of each one said. `report` gets the share
    done, 0 to 1, on the thread of the caller, and says whether to go on. The first failure stops
    the other connections."""
    if not groups:
        return []
    count = min(_LINES, -(-len(groups) // _LOAD))
    lines = [_Line(groups[rank::count]) for rank in range(count)]
    whole, stop = sum(g.weight for g in groups) or 1, Event()
    with ThreadPoolExecutor(count) as pool:
        futures = [pool.submit(line.run, client, folder, stop) for line in lines]
        while wait(futures, _TICK).not_done:
            if not report(sum(line.done for line in lines) / whole):
                stop.set()
    _settle(futures, report)
    out: list[list[list[str]]] = [[] for _ in groups]
    for rank, line in enumerate(lines):
        out[rank::count] = line.said
    return out


def _settle(futures: Sequence[Future[None]], report: Callable[[float], bool]) -> None:
    """Raises what went wrong first: the others only stopped because of it."""
    errors = [e for f in futures if (e := f.exception()) is not None]
    for error in sorted(errors, key=lambda e: isinstance(e, CutError)):
        if isinstance(error, ServerError):
            error.begun = 0
        raise error
    if not report(1):
        raise CutError
