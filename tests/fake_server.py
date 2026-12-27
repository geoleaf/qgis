# SPDX-License-Identifier: GPL-2.0-or-later
"""A server made of a folder: it takes the SFTP commands the plugin gives, and can be cut."""

import re
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from geoleaf_studio.output.sftp import Client, CommandError, CutError, Server, UnreachableError

SERVER = Server("Essai", "exemple", "/srv/profiles")


class FakeClient(Client):
    """A server made of a folder. `cut` is the number of commands after which the line drops."""

    def __init__(self, root: Path) -> None:
        self.server, self.root = SERVER, root
        self.cut, self.count = 10**9, 0

    def run(
        self,
        commands: Sequence[str],
        folder: Path,
        go_on: Callable[[int], bool] = lambda _done: True,
    ) -> list[list[str]]:
        out = []
        for rank, command in enumerate(commands, 1):
            if self.count >= self.cut:
                raise UnreachableError("Connection closed")
            self.count += 1
            if not go_on(rank):
                raise CutError
            words = re.findall(r'"([^"]*)"|(\S+)', command)
            said, failed = self._do([a or b for a, b in words], folder)
            out.append(said)
            if failed and not command.startswith("-"):
                raise CommandError(command)
        return out

    def _do(self, words: list[str], folder: Path) -> tuple[list[str], bool]:
        verb, args = words[0].lstrip("-"), words[1:]
        there = [self.root / a.lstrip("/") for a in args]
        try:
            if verb == "ls":
                held = sorted(there[1].iterdir())
                return [_row(f"{args[1]}/{p.name}", p) for p in held] + [_row(".", there[1])], False
            if verb == "get":
                shutil.copyfile(there[0], folder / args[1])
            elif verb == "put":
                shutil.copyfile(folder / args[0], there[1])
            elif verb == "rename":
                there[0].replace(there[1])
            elif verb == "chmod":
                assert args[0] == "644" and there[1].is_file()
            else:
                {"mkdir": Path.mkdir, "rm": Path.unlink, "rmdir": Path.rmdir}[verb](there[0])
        except OSError:
            return [], True
        return [], False


def _row(name: str, file: Path) -> str:
    kind = "d" if file.is_dir() else "-"
    return f"{kind}rw-******    ? essai    essai  {file.stat().st_size:>8} Dec 27  2026 {name}"
