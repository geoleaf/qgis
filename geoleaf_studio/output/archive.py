# SPDX-License-Identifier: GPL-2.0-or-later
"""Packs a finished folder into one zip."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path

_EPOCH = (1980, 1, 1, 0, 0, 0)
"""The same profile gives the same archive, whenever it is written."""
_PACKED = frozenset({".fgb", ".png", ".jpg", ".jpeg", ".webp"})
"""Files that hold no slack: packing them again would only take time."""
_BLOCK = 1 << 20


def pack(folder: Path, target: Path, go_on: Callable[[], bool]) -> bool:
    """Writes what `folder` holds in the archive `target`. False when `go_on` stopped it."""
    with zipfile.ZipFile(target, "w") as archive:
        return all(
            _add(archive, path, path.relative_to(folder).as_posix(), go_on)
            for path in sorted(p for p in folder.rglob("*") if p.is_file())
        )


def _add(archive: zipfile.ZipFile, path: Path, name: str, go_on: Callable[[], bool]) -> bool:
    entry = zipfile.ZipInfo(name, _EPOCH)
    packed = path.suffix.lower() in _PACKED
    entry.compress_type = zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED
    entry.external_attr = 0o644 << 16
    entry.file_size = path.stat().st_size
    with path.open("rb") as source, archive.open(entry, "w") as out:
        while block := source.read(_BLOCK):
            if not go_on():
                return False
            out.write(block)
    return True
