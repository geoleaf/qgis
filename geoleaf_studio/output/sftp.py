# SPDX-License-Identifier: GPL-2.0-or-later
"""Talks to a server over SFTP, with the OpenSSH of the computer.

The user's own SSH settings, keys and agent are used as they are; no password goes through here.
The key of a server is always checked: one never seen has to be accepted by the user, one that has
changed is refused, and nothing here can turn that off.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import secrets
import shlex
import shutil
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

_HOST = re.compile(
    r"[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9])?|[0-9A-Fa-f:]*:[0-9A-Fa-f:.]+", re.ASCII
)
_USER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@-]*", re.ASCII)
_HOP = re.compile(r"(?:(?P<user>[^@]+)@)?(?P<host>[^@:\[\]]+|\[[^\]]+\])(?::(?P<port>\d+))?")
_UNFIT = re.compile(r'[\x00-\x1f\x7f"\\*?\[\]]')
_UNWRITABLE = re.compile(r'[\x00-\x1f\x7f"]')
"""What cannot stand in an option; a file of Windows keeps its backslashes until it is used."""
_MAX_PORT = 65535
_PATIENCE = 15
_TICK = 0.2
_CHANGED = "HOST IDENTIFICATION HAS CHANGED"
_UNVERIFIED = "Host key verification failed"
_LISTED = re.compile(r"([-dl])\S+\s+\S+\s+\S+\s+\S+\s+(\d+)\s+\S+\s+\S+\s+\S+\s(.+)")
_RIGHTS = re.compile(r"d([-rwxsStT]{9})\S*\s(?:.*[\s/])?\.")
_ECHO = "sftp> "


class ServerError(Exception):
    """A server could not be used; `reason` is what SSH said last, and `begun` the number of
    commands it had begun."""

    def __init__(self, reason: str = "", begun: int = 0) -> None:
        super().__init__(reason)
        self.reason, self.begun = reason, begun


class ClientMissingError(ServerError):
    """This computer has no OpenSSH."""


class AddressError(ServerError):
    """The address of the server cannot be used; the reason is the name of the field."""


class UnreachableError(ServerError):
    """No answer, or the connection was cut."""


class RefusedError(ServerError):
    """The server does not accept the keys of the user."""


class KeyUnknownError(ServerError):
    """This server was never seen: its key has to be accepted first."""


class KeyChangedError(ServerError):
    """The server does not show the key it had: it may be another one."""


class KeyRevokedError(ServerError):
    """The key of this server is marked as revoked on this computer."""


class WayUnknownError(ServerError):
    """A server that the SSH settings of the user go through was never seen."""


class CommandError(ServerError):
    """The server refused a command: a folder absent, a right missing, a full disk."""


class CutError(ServerError):
    """The user stopped the work."""


@dataclass(frozen=True)
class Hop:
    """One SSH address. Without a port or a user, the SSH settings of the computer decide."""

    host: str
    user: str = ""
    port: int = 0

    def __str__(self) -> str:
        user = f"{self.user}@" if self.user else ""
        return f"{user}{self.host}{f':{self.port}' if self.port else ''}"


@dataclass(frozen=True)
class Server:
    """Where profiles are sent. `folder` holds one folder per profile; `jump` is the server to go
    through, as `user@host:port`; `key` is a file, when the usual ones do not do."""

    name: str
    host: str
    folder: str
    user: str = ""
    port: int = 0
    jump: str = ""
    key: str = ""

    @property
    def hop(self) -> Hop:
        return Hop(self.host, self.user, self.port)

    def through(self) -> Hop | None:
        """The server to go through."""
        if not self.jump:
            return None
        found = _HOP.fullmatch(self.jump)
        if found is None:
            raise AddressError("jump")
        host = found["host"].strip("[]")
        return Hop(host, found["user"] or "", int(found["port"] or 0))

    def check(self) -> None:
        """Refuses what SSH would read as an option, or SFTP as a pattern."""
        for name, hop in (("host", self.hop), ("jump", self.through())):
            if hop is None:
                continue
            if not _HOST.fullmatch(hop.host):
                raise AddressError(name)
            if hop.user and not _USER.fullmatch(hop.user):
                raise AddressError("user" if name == "host" else name)
            if not 0 <= hop.port <= _MAX_PORT:
                raise AddressError("port" if name == "host" else name)
        if self.through() == self.hop:
            raise AddressError("jump")
        if not self.folder.strip("/") or _UNFIT.search(self.folder):
            raise AddressError("folder")
        if _UNWRITABLE.search(self.key) or "${" in self.key:
            raise AddressError("key")

    def place(self, profile: str) -> str:
        """The folder of a profile on the server."""
        return f"{self.folder.removeprefix('~/').rstrip('/')}/{profile}"

    def address(self, profile: str) -> str:
        """A name for that folder, for the memory of this computer."""
        return f"sftp://{self.hop}/{self.place(profile).lstrip('/')}"


@dataclass(frozen=True)
class HostKey:
    """The key a server shows, as `known_hosts` keeps it."""

    hop: Hop
    line: str

    @property
    def fingerprint(self) -> str:
        """What the administrator of the server can read out."""
        kind, blob = self.line.split()[1:3]
        digest = base64.b64encode(hashlib.sha256(base64.b64decode(blob)).digest())
        return f"{kind} SHA256:{digest.decode().rstrip('=')}"


def _program(name: str) -> str:
    """The OpenSSH of Windows first: the one that knows the agent of Windows."""
    if sys.platform == "win32":
        root = Path(os.environ.get("SYSTEMROOT", "C:/Windows"))
        own = root / "System32" / "OpenSSH" / f"{name}.exe"
        if own.is_file():
            return own.as_posix()
    found = shutil.which(name)
    if found is None:
        raise ClientMissingError(name)
    return Path(found).as_posix()


def _quoted(text: str) -> str:
    return f'"{text}"'


def _why(code: int, said: str) -> ServerError | None:
    """What went wrong, from what SSH said: its messages are not translated."""
    if code == 0:
        return None
    # Windows gives the letters it takes for foreign by their number.
    said = re.sub(
        r"\\([23]\d\d)", lambda m: bytes([int(m[1], 8)]).decode("cp1252", "replace"), said
    )
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    last = lines[-1] if lines else ""
    kinds: list[tuple[str, type[ServerError]]] = [
        ("REVOKED HOST KEY", KeyRevokedError),
        (_CHANGED, KeyChangedError),
        ("host key is known for", KeyUnknownError),
        (_UNVERIFIED, KeyUnknownError),
        ("Permission denied (", RefusedError),
        ("Too many authentication failures", RefusedError),
    ]
    for text, kind in kinds:
        found = next((line for line in lines if text in line), None)
        if found is not None:
            return kind(found)
    cut = ("Connection closed", "Could not resolve", "Connection reset", "ssh: ")
    lost = ("timed out", "closed by remote host", "Broken pipe")
    if not last or any(line.startswith(cut) or any(t in line for t in lost) for line in lines):
        told = [line for line in lines if not line.startswith("Connection closed")]
        return UnreachableError(told[-1] if told else last)
    return CommandError(last)


class Client:
    """Runs SFTP commands on a server. `known` is the file of the keys accepted here: the user's
    own list is read too, and never written."""

    def __init__(self, server: Server, known: Path) -> None:
        server.check()
        self.server = server
        self._known = known
        self._ssh, self._sftp = _program("ssh"), _program("sftp")

    def _options(self, *more: str) -> list[str]:
        lists = f'~/.ssh/known_hosts "{self._known.as_posix()}"'.replace("%", "%%")
        options = [
            "BatchMode=yes",
            "StrictHostKeyChecking=yes",
            f"UserKnownHostsFile={lists}",
            "UpdateHostKeys=no",
            "ForwardAgent=no",
            "ClearAllForwardings=yes",
            # A connection shared with another program would skip the check of the key.
            "ControlMaster=no",
            "ControlPath=none",
            f"ConnectTimeout={_PATIENCE}",
            f"ServerAliveInterval={_PATIENCE}",
            "ServerAliveCountMax=3",
            *more,
        ]
        return [f"-o{option}" for option in options]

    def _target(self, hop: Hop) -> list[str]:
        """The options that lead to a server, its port and its user among them."""
        out = [f"-oPort={hop.port}"] if hop.port else []
        out += [f"-oUser={hop.user}"] if hop.user else []
        through = self.server.through()
        if through is not None and hop == self.server.hop:
            # `-J` would leave the first server unchecked by these very options.
            words = [self._ssh, *self._options(), *self._target(through), "-W", "[%h]:%p"]
            line = " ".join([*(_shell(w) for w in words), "--", through.host])
            out.append(f"-oProxyCommand={line}")
        if self.server.key:
            key = Path(self.server.key).as_posix().replace("%", "%%")
            out.append(f"-oIdentityFile={_quoted(key)}")
        return out

    def run(
        self,
        commands: Sequence[str],
        folder: Path,
        go_on: Callable[[int], bool] = lambda _done: True,
    ) -> list[list[str]]:
        """Runs these commands in one connection, from a folder of this computer. Gives what each
        one said. `go_on` gets the number of commands begun, and says whether to go on. The first
        failure stops all, but for a command that starts with a dash."""
        # Several of these may run at once from the same folder.
        batch = folder / f".batch-{secrets.token_hex(4)}"
        batch.write_text("".join(f"{c}\n" for c in commands), encoding="utf-8", newline="\n")
        line = [self._sftp, *self._options(), *self._target(self.server.hop), "-S", self._ssh]
        said: list[list[str]] = []

        def hear(text: str) -> None:
            if text.startswith(_ECHO):
                said.append([])
            elif said:
                said[-1].append(text)

        line += ["-b", batch.name, "--", _bracketed(self.server.host)]
        try:
            code, errors = _run(line, folder, hear, lambda: go_on(len(said)))
        except CutError as error:
            error.begun = len(said)
            raise
        failure = _why(code, errors)
        if failure is not None:
            failure.begun = len(said)
            raise failure
        return said

    def unknown(self, go_on: Callable[[], bool] = lambda: True) -> HostKey | None:
        """The key of the first server on the way that is not known yet."""
        through = self.server.through()
        for hop in (through, self.server.hop) if through else (self.server.hop,):
            with tempfile.TemporaryDirectory(prefix="geoleaf-", ignore_cleanup_errors=True) as near:
                error = self._knock(hop, Path(near), go_on)
                if isinstance(error, KeyUnknownError):
                    if self._is_known(hop, Path(near), go_on):
                        raise KeyChangedError(error.reason)
                    return self._shown(hop, Path(near), go_on)
        return None

    def _is_known(self, hop: Hop, near: Path, go_on: Callable[[], bool]) -> bool:
        """Whether a key of another kind is held for a server: SSH calls the one it shows now
        unknown, where it is another server that may be answering."""
        said: list[str] = []
        line = [self._ssh, *self._options(), *self._target(hop), "-G", "--", hop.host]
        _run(line, near, said.append, go_on)
        told = dict(text.split(" ", 1) for text in reversed(said) if " " in text)
        name, port = told.get("hostkeyalias") or told.get("hostname") or hop.host, told.get("port")
        if port not in (None, "22") and "hostkeyalias" not in told:
            name = f"[{name}]:{port}"
        for file in (Path.home() / ".ssh" / "known_hosts", self._known):
            seek = [_program("ssh-keygen"), "-F", name, "-f", str(file)]
            if file.is_file() and _run(seek, near, lambda _text: None, go_on)[0] == 0:
                return True
        return False

    def _knock(
        self, hop: Hop, near: Path, go_on: Callable[[], bool], *more: str
    ) -> ServerError | None:
        """Goes as far as the key of a server, without showing it who we are."""
        nobody = ["PreferredAuthentications=none", "PubkeyAuthentication=no"]
        line = [self._ssh, *(f"-o{option}" for option in more), *self._options(*nobody)]
        line += [*self._target(hop), "-T", "--", hop.host, "exit"]
        code, errors = _run(line, near, lambda _text: None, go_on)
        return _why(code, errors)

    def _shown(self, hop: Hop, near: Path, go_on: Callable[[], bool]) -> HostKey:
        """The key a server shows, noted in a file of its own."""
        # The first value given to an option is the one SSH keeps.
        noted = near / "shown"
        error = self._knock(
            hop, near, go_on, "StrictHostKeyChecking=accept-new", f"UserKnownHostsFile={noted.name}"
        )
        try:
            line = noted.read_text(encoding="utf-8").splitlines()[0]
            key = HostKey(hop, line)
            if key.fingerprint:
                return key
        except (OSError, IndexError, ValueError, binascii.Error):
            pass
        if isinstance(error, KeyUnknownError):
            raise WayUnknownError(error.reason)
        raise error or UnreachableError()

    def trust(self, key: HostKey) -> None:
        """Keeps the key of a server the user has accepted."""
        self._known.parent.mkdir(parents=True, exist_ok=True)
        with self._known.open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"{key.line}\n")


def _bracketed(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def _shell(word: str) -> str:
    """A word of the command SSH runs to go through a server: with a shell, but on Windows."""
    text = word if word == "[%h]:%p" else word.replace("%", "%%")
    if sys.platform != "win32":
        return shlex.quote(text)
    return _quoted(text.replace('"', '\\"')) if " " in text or '"' in text else text


def _run(
    line: list[str], folder: Path, hear: Callable[[str], None], go_on: Callable[[], bool]
) -> tuple[int, str]:
    """Runs OpenSSH without a window and hears it line by line, until it ends or is stopped."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    errors: list[str] = []
    try:  # a program of the system, and words that `check` has read
        process = subprocess.Popen(  # noqa: S603  # nosec B603
            line,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
    except OSError as error:
        raise ClientMissingError(line[0]) from error

    def listen() -> None:
        for text in process.stdout or ():
            hear(text.rstrip("\r\n"))

    def note() -> None:
        errors.extend(process.stderr or ())

    ears = [Thread(target=ear, daemon=True) for ear in (listen, note)]
    for ear in ears:
        ear.start()
    while True:
        try:
            code = process.wait(_TICK)
            break
        except subprocess.TimeoutExpired:
            if not go_on():
                process.kill()
                process.wait()
                raise CutError from None
    for ear in ears:
        ear.join(_PATIENCE)
    return code, "".join(errors)


def path(text: str) -> str:
    """A path in a command. The characters SFTP would read otherwise are refused."""
    if _UNFIT.search(text):
        raise AddressError("folder")
    return _quoted(text)


def listed(lines: Sequence[str], kind: str = "-") -> dict[str, int] | None:
    """What a folder holds: the size by name of its files, or of its folders with `d`. `None` when
    it is absent."""
    if not lines:
        return None
    rows = [found for line in lines if (found := _LISTED.fullmatch(line))]
    # The folder that comes before a name may be spelled otherwise than it was asked.
    return {r[3].rpartition("/")[2]: int(r[2]) for r in rows if r[1] == kind}


def mode_of(lines: Sequence[str]) -> int | None:
    """The rights of a folder listed with the words of the server; `None` when it hides them."""
    for line in lines:
        found = _RIGHTS.fullmatch(line)
        if found is not None:
            bits = "".join("0" if c in "-ST" else "1" for c in found[1])
            special = (("s", "S"), ("s", "S"), ("t", "T"))
            high = "".join("1" if found[1][3 * n + 2] in s else "0" for n, s in enumerate(special))
            return int(high + bits, 2)
    return None
