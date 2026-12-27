"""Writes a profile into a folder: beside it first, then in one move.

A failure leaves nothing behind.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from ..profile.build import ProfileSpec, check, documents


class ProfileRefused(ValueError):
    """The profile does not conform to the GeoLeaf schemas; nothing was written."""


def export_folder(parent: Path, read: Callable[[Path], ProfileSpec]) -> tuple[Path, ProfileSpec]:
    """Lets `read` write the data in a staging folder, adds the documents, moves it all in place.

    An existing folder of the same name is never replaced.
    """
    if not parent.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {parent}")
    staging = Path(tempfile.mkdtemp(prefix=".geoleaf-", dir=parent))
    try:
        spec = read(staging)
        target = parent / spec.id
        if target.exists():
            raise FileExistsError(f"Le dossier existe déjà : {target}")
        files = documents(spec)
        refused = check(files)
        if refused:
            path, findings = next(iter(refused.items()))
            first = findings[0]
            raise ProfileRefused(f"{path}{first.pointer} : {first.keyword} {first.detail}")
        for name, content in files.items():
            out = staging / name
            out.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(content, ensure_ascii=False, indent=2)
            out.write_text(text + "\n", encoding="utf-8", newline="\n")
        staging.rename(target)
        return target, spec
    finally:
        shutil.rmtree(staging, ignore_errors=True)
