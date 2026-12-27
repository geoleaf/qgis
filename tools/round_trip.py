# SPDX-License-Identifier: GPL-2.0-or-later
"""Opens every profile of GeoLeaf-JS and writes it again, folder and zip: nothing may be lost.

`_reference` lists keys and is no valid profile. `profile.json` alone may change, by the name of
its bundle and the list of its files. Usage: `round_trip.py <GeoLeaf-JS>`; part of `make parity`.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geoleaf_studio.output.archive import pack
from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.output.source import copy_assets, read_profile, texts_at
from geoleaf_studio.profile.changes import compare
from geoleaf_studio.profile.compile import bundle_of, compile_profile
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.json_text import parse_object
from geoleaf_studio.profile.open_draft import opened_draft
from geoleaf_studio.profile.paths import PROFILE_FILE


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def _write(source: Path, folder: Path) -> None:
    draft = opened_draft(read_profile(source))
    profile = compile_profile(draft, load_descriptor())
    copy_assets(source, profile.assets, folder, lambda: True)
    write_documents(folder, profile, texts_at(source))


def _wrong(folder: Path, work: Path) -> list[str]:
    once, again, archive = work / "un" / folder.name, work / "deux", work / "profil.zip"
    _write(folder, once)
    pack(once.parent, archive, lambda: True)
    _write(archive, again)
    before, after = _files(folder), _files(once)
    aside = {a.path for a in read_profile(folder).aside}
    out = [f"{p} écarté" for p in aside]
    out += [
        f"{p} différent"
        for p, held in before.items()
        if p not in aside and p != PROFILE_FILE and after.get(p) != held
    ]
    roots = [parse_object(d[PROFILE_FILE]) for d in (before, after)]
    out += [f"{c.path} {c.keys}" for c in compare(*({PROFILE_FILE: r} for r in roots))]
    extra = after.keys() - before.keys()
    name = str(roots[1]["bundleFile"])
    if extra - {name} or name not in after:
        out.append(f"en trop : {sorted(extra)}")
    if _files(again) != after:
        out.append("le zip ne rend pas les mêmes octets")
    documents = read_profile(once).documents
    if bundle_of(folder.name, documents) != (name, after[name].decode()):
        out.append("bundle différent")
    return out


def main(root: Path) -> int:
    folders = sorted(p.parent for p in (root / "profiles").glob(f"[!_]*/{PROFILE_FILE}"))
    failed = 0
    for folder in folders:
        with tempfile.TemporaryDirectory() as work:
            wrong = _wrong(folder, Path(work))
        failed += bool(wrong)
        print(f"{'ÉCART' if wrong else 'ok'} {folder.name}", *wrong[:10], sep="\n    ")
    print(f"{len(folders)} profils ouverts puis réécrits, {failed} en écart")
    return 1 if failed or not folders else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
