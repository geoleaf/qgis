# SPDX-License-Identifier: GPL-2.0-or-later
"""The engine of GeoLeaf, for the preview: taken from npm once, at pinned versions, and kept.

Nothing is unpacked before its digest is the pinned one. The files are read one by one and only
those a page loads are written, under names this module makes out itself.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import re
import secrets
import shutil
import tarfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

CORE = "@geoleaf/core"
MAPLIBRE = "maplibre-gl"
PLUGINS = "@geoleaf-plugins/"
_REGISTRY = "https://registry.npmjs.org"
_NAME = re.compile(r"package/dist/((?:chunks/)?[\w.-]+\.(?:js|mjs|css))", re.ASCII)
_UNUSED = re.compile(r"-dev\.|^sw-")
_MAX_UNPACKED = 32 << 20
_DONE = "complete"


@dataclass(frozen=True)
class Package:
    """A package of npm: `size` in bytes and `digest` (SHA-512) are those of its archive."""

    name: str
    version: str
    size: int
    digest: str

    @property
    def address(self) -> str:
        short = self.name.rsplit("/", 1)[-1]
        return f"{_REGISTRY}/{self.name}/-/{short}-{self.version}.tgz"


Fetch = Callable[[Package, Callable[[int], bool]], bytes]
"""Downloads a package; the function it is given takes the bytes received, and says whether to
go on."""


class EngineError(Exception):
    """The engine could not be put in place; `package` says which part."""

    def __init__(self, package: str) -> None:
        super().__init__(package)
        self.package = package


class EngineAlteredError(EngineError):
    """What was received is not what was pinned."""


class EngineWriteError(EngineError):
    """The engine could not be written on this computer."""


def _files(package: Package, data: bytes) -> dict[str, bytes]:
    """The files of an archive that a page loads, by path under `dist/`."""
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if len(data) != package.size or not hmac.compare_digest(digest, package.digest):
        raise EngineAlteredError(package.name)
    out: dict[str, bytes] = {}
    left = _MAX_UNPACKED
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive:
                name = _NAME.fullmatch(member.name)
                if not member.isreg() or name is None or _UNUSED.search(name[1]):
                    continue
                left -= member.size
                file = archive.extractfile(member)
                if left < 0 or file is None:
                    raise EngineAlteredError(package.name)
                out[name[1]] = file.read()
    except tarfile.TarError as error:
        raise EngineAlteredError(package.name) from error
    return out


class Engine:
    """The engine on this computer, in a folder of its own named after its content."""

    def __init__(self, home: Path, packages: Iterable[Package]) -> None:
        self.packages = tuple(packages)
        key = hashlib.sha256("".join(p.digest for p in self.packages).encode()).hexdigest()
        self._home = home
        self.folder = home / key[:16]

    @property
    def size(self) -> int:
        """What there is to download, in bytes."""
        return sum(p.size for p in self.packages)

    @property
    def version(self) -> str:
        """The version of GeoLeaf."""
        return next((p.version for p in self.packages if p.name == CORE), "")

    def is_ready(self) -> bool:
        return (self.folder / _DONE).is_file()

    def install(self, fetch: Fetch, report: Callable[[float], bool]) -> None:
        """Downloads and unpacks every package, all or nothing. `report` gets a share, 0 to 100."""
        if self.is_ready():
            return
        stage = self._home / f".{secrets.token_hex(6)}"
        before = 0
        try:
            for package in self.packages:
                data = fetch(package, _share(report, before, self.size))
                self._unpack(package, data, stage)
                before += package.size
            self._settle(stage)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def _unpack(self, package: Package, data: bytes, stage: Path) -> None:
        folder = stage / ("vendor" if package.name == MAPLIBRE else "dist")
        files = _files(package, data)
        try:
            for name, content in files.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(content)
        except OSError as error:
            raise EngineWriteError(package.name) from error

    def _settle(self, stage: Path) -> None:
        """Puts the engine in its place; the former ones go."""
        try:
            (stage / _DONE).touch()
            shutil.rmtree(self.folder, ignore_errors=True)
            stage.rename(self.folder)
        except OSError as error:
            raise EngineWriteError(CORE) from error
        for other in self._home.iterdir():
            if other.is_dir() and other != self.folder:
                shutil.rmtree(other, ignore_errors=True)


def _share(report: Callable[[float], bool], before: int, whole: int) -> Callable[[int], bool]:
    return lambda done: report(min((before + done) / whole, 1) * 100)
