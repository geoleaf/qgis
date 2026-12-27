# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes a profile into a folder: beside it first, then in one move.

A failure leaves nothing behind. Nothing here knows QGIS, hence no translation: an error says what
happened by its type and its fields, and the window puts it into words.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from ..profile.build import ProfileSpec, check, documents
from ..profile.schema import Finding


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


class ProfileRefusedError(Exception):
    """The profile does not conform to the GeoLeaf schemas; nothing was written."""

    def __init__(self, path: str, finding: Finding) -> None:
        self.where = f"{path}{finding.pointer}"
        self.reason = f"{finding.keyword} {finding.detail}".rstrip()
        super().__init__(f"{self.where}: {self.reason}")


def export_folder(parent: Path, read: Callable[[Path], ProfileSpec]) -> tuple[Path, ProfileSpec]:
    """Lets `read` write the data in a staging folder, adds the documents, moves it all in place.

    An existing folder of the same name is never replaced.
    """
    if not parent.is_dir():
        raise FolderMissingError(parent)
    staging = Path(tempfile.mkdtemp(prefix=".geoleaf-", dir=parent))
    try:
        spec = read(staging)
        target = parent / spec.id
        if target.exists():
            raise TargetExistsError(target)
        files = documents(spec)
        refused = check(files)
        if refused:
            path, findings = next(iter(refused.items()))
            raise ProfileRefusedError(path, findings[0])
        for name, content in files.items():
            out = staging / name
            out.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(content, ensure_ascii=False, indent=2)
            out.write_text(text + "\n", encoding="utf-8", newline="\n")
        staging.rename(target)
        return target, spec
    finally:
        shutil.rmtree(staging, ignore_errors=True)
