# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes a profile into a folder: beside it first, then in one move.

A failure leaves nothing behind. Nothing here knows QGIS, hence no translation: an error says what
happened by its type and its fields, and the window puts it into words.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ..profile.compile import Compiled
from ..profile.json_text import source_text


class FolderMissingError(Exception):
    """The chosen folder does not exist."""

    def __init__(self, path: Path) -> None:
        super().__init__(str(path))
        self.path = path


class TargetExistsError(Exception):
    """The profile has the name of a folder already there; it was left alone."""

    def __init__(self, path: Path) -> None:
        super().__init__(str(path))
        self.path = path


@contextmanager
def staging(parent: Path) -> Iterator[Path]:
    """A hidden folder next to the target, gone at the end whatever happens."""
    if not parent.is_dir():
        raise FolderMissingError(parent)
    folder = Path(tempfile.mkdtemp(prefix=".geoleaf-", dir=parent))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_documents(root: Path, profile: Compiled) -> None:
    """Adds the documents and the bundle to a folder that already holds the data."""
    for name, document in profile.documents.items():
        write_text(root / name, source_text(document))
    write_text(root / profile.bundle_file, profile.bundle_text)


def settle(folder: Path, target: Path) -> None:
    """Moves a finished folder to its place; one already there is never replaced."""
    if target.exists():
        raise TargetExistsError(target)
    folder.rename(target)
