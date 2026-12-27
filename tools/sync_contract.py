"""Copies the contract of GeoLeaf-JS into the plugin: schemas, descriptor, reference styles.

Reads a COMMIT, never the working tree: a contract taken from unfinished work could not be
rebuilt. The files are copied byte for byte and never edited here; `contract.json` says which
commit and which core version they come from.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "geoleaf_studio" / "contract"
ORACLE = ROOT / "tests" / "fixtures" / "qml-oracle"
SCHEMAS = "profiles/schemas"
DESCRIPTOR = "packages/libs/profile-kit/src/generated/descriptor.json"
QML = "packages/plugins/studio/fixtures/qml-oracle"
APP_ONLY = "geoleaf-config.schema.json"


def git(source: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True).stdout


def copy_tree(source: Path, ref: str, prefix: str, target: Path, suffixes: tuple[str, ...]) -> int:
    shutil.rmtree(target, ignore_errors=True)
    names = git(source, "ls-tree", "-r", "--name-only", ref, f"{prefix}/").decode().splitlines()
    kept = [n for n in names if n.endswith(suffixes) and Path(n).name != APP_ONLY]
    if not kept:
        raise SystemExit(f"Rien sous {prefix} à {ref} : le contrat a changé de place.")
    for name in kept:
        out = target / Path(name).relative_to(prefix)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(git(source, "show", f"{ref}:{name}"))
    return len(kept)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    commit = git(args.source, "rev-parse", args.ref).decode().strip()
    core = json.loads(git(args.source, "show", f"{commit}:packages/core/package.json"))
    schemas = copy_tree(args.source, commit, SCHEMAS, CONTRACT / "schemas", (".schema.json",))
    pairs = copy_tree(args.source, commit, QML, ORACLE, (".qml", ".json"))
    (CONTRACT / "descriptor.json").write_bytes(git(args.source, "show", f"{commit}:{DESCRIPTOR}"))
    (CONTRACT / "LICENSE-GEOLEAF-JS").write_bytes(git(args.source, "show", f"{commit}:LICENSE"))
    (CONTRACT / "contract.json").write_text(
        json.dumps({"core": core["version"], "commit": commit}, indent=4) + "\n", encoding="utf-8"
    )
    print(f"Contrat de GeoLeaf-JS {core['version']} : {schemas} schémas, {pairs} fichiers témoins.")


if __name__ == "__main__":
    main()
