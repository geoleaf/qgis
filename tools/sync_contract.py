# SPDX-License-Identifier: GPL-2.0-or-later
"""Copies the contract of GeoLeaf-JS into the plugin: schemas, descriptor, page, reference styles.

Reads a COMMIT, never the working tree: a contract taken from unfinished work could not be
rebuilt. The files are copied byte for byte and never edited here, but for `init.js`: GeoLeaf-JS
writes the names of its buttons in it when it is built, and its own script does so here too.
`contract.json` says which commit and which core version they come from. `--check` compares the
copies with that commit.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "geoleaf_studio" / "contract"
ORACLE = ROOT / "tests" / "fixtures" / "qml-oracle"
SCHEMAS = "profiles/schemas"
DESCRIPTOR = "packages/libs/profile-kit/src/generated/descriptor.json"
MENU = "packages/libs/profile-kit/src/generated/menu-functions.json"
QML = "packages/plugins/studio/fixtures/qml-oracle"
APP_ONLY = "geoleaf-config.schema.json"
PAGE = "apps/geoleaf-app"
PAGE_FILES = ("index.html", "init.js", "boot-guard.js", "src/assets/icons/fav.png")
"""The page that starts GeoLeaf: no npm package holds it, and the preview serves it."""
NAMES = ("package.json", "scripts/lib", ":(glob)**/package.json", ":(glob)**/src/lang/*.ts")
"""What GeoLeaf-JS needs to name the buttons of `init.js`, besides the file itself."""
STAMP = """
const { buildAppLangs, stampAppLangs } = require("./scripts/lib/app-langs.cjs");
const js = require("node:fs").readFileSync("apps/geoleaf-app/init.js", "utf8");
process.stdout.write(JSON.stringify(stampAppLangs(js, buildAppLangs(js))));
"""

Files = dict[Path, bytes]


def git(source: Path, *args: str) -> bytes:
    # A hook run in a worktree is given GIT_DIR, which would win over the folder asked for.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    command = ["git", "-C", str(source), *args]
    return subprocess.run(command, check=True, capture_output=True, env=env).stdout


def tree(source: Path, prefix: str, suffixes: tuple[str, ...]) -> dict[str, bytes]:
    """The files under `<commit>:<folder>`, by path relative to it."""
    commit, folder = prefix.split(":")
    names = git(source, "ls-tree", "-r", "--name-only", commit, f"{folder}/").decode().splitlines()
    kept = [n for n in names if n.endswith(suffixes) and Path(n).name != APP_ONLY]
    if not kept:
        raise SystemExit(f"Rien sous {folder} à {commit} : le contrat a changé de place.")
    return {n.removeprefix(f"{folder}/"): git(source, "show", f"{commit}:{n}") for n in kept}


def named(source: Path, commit: str) -> dict[str, bytes]:
    """`init.js` with the names of its buttons, and the file of each language, by place in `app`."""
    packed = git(source, "archive", commit, "--", *NAMES, f"{PAGE}/init.js")
    env = {**os.environ, "NODE_PATH": str(source / "node_modules")}
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=BytesIO(packed)) as tar:
            tar.extractall(folder, filter="data")
        done = subprocess.run(
            ["node", "-e", STAMP], cwd=folder, env=env, check=True, capture_output=True
        )
    out = json.loads(done.stdout)
    langs = {f"lang/{Path(f['rel']).name}": f["code"].encode() for f in out["files"]}
    return {"init.js": out["js"].encode(), **langs}


def contract(source: Path, commit: str) -> Files:
    """Every file of the contract at a commit, by its place in this repository."""
    core = json.loads(git(source, "show", f"{commit}:packages/core/package.json"))
    origin = json.dumps({"core": core["version"], "commit": commit}, indent=4) + "\n"
    schemas = tree(source, f"{commit}:{SCHEMAS}", (".schema.json",))
    pairs = tree(source, f"{commit}:{QML}", (".qml", ".json"))
    page = {Path(n).name: git(source, "show", f"{commit}:{PAGE}/{n}") for n in PAGE_FILES}
    page |= named(source, commit)
    return {
        **{CONTRACT / "app" / name: content for name, content in page.items()},
        **{CONTRACT / "schemas" / name: content for name, content in schemas.items()},
        **{ORACLE / name: content for name, content in pairs.items()},
        CONTRACT / "descriptor.json": git(source, "show", f"{commit}:{DESCRIPTOR}"),
        CONTRACT / "menu-functions.json": git(source, "show", f"{commit}:{MENU}"),
        CONTRACT / "LICENSE-GEOLEAF-JS": git(source, "show", f"{commit}:LICENSE"),
        CONTRACT / "contract.json": origin.encode(),
    }


def write(files: Files) -> None:
    for folder in (CONTRACT / "app", CONTRACT / "schemas", ORACLE):
        shutil.rmtree(folder, ignore_errors=True)
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def drift(files: Files) -> list[str]:
    """The copies that differ from the contract, one line each."""
    here = {p for folder in (CONTRACT, ORACLE) for p in folder.rglob("*") if p.is_file()}
    out = [f"en trop : {p.relative_to(ROOT)}" for p in here - files.keys()]
    out += [f"absent : {p.relative_to(ROOT)}" for p in files.keys() - here]
    out += [
        f"modifié : {p.relative_to(ROOT)}"
        for p in here & files.keys()
        if p.read_bytes() != files[p]
    ]
    return sorted(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--check", action="store_true", help="compare only, exit 1 on a drift")
    args = parser.parse_args()
    if args.check:
        if not (args.source / ".git").exists():
            print(f"GeoLeaf-JS absent ({args.source}) : contrat non comparé.")
            return
        commit = json.loads((CONTRACT / "contract.json").read_text(encoding="utf-8"))["commit"]
        found = drift(contract(args.source, commit))
        if found:
            raise SystemExit("\n".join([*found, "Le contrat se refait par `make contract`."]))
        return
    commit = git(args.source, "rev-parse", args.ref).decode().strip()
    files = contract(args.source, commit)
    write(files)
    print(f"Contrat copié depuis GeoLeaf-JS {commit[:9]} : {len(files)} fichiers.")


if __name__ == "__main__":
    main()
