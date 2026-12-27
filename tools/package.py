# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the zip QGIS installs, and holds it to the rules of plugins.qgis.org.

The content is what git tracks under `geoleaf_studio/`, plus the compiled translations. The
changelog of the version is copied into `metadata.txt`. `--release` also refuses what is only
tolerated while developing. Rules: `.claude/rules/qgis-plugin.md`.
"""

from __future__ import annotations

import argparse
import configparser
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "geoleaf_studio"
PLUGIN = ROOT / NAME
MAX_BYTES = 25 * 1024 * 1024
REQUIRED = {"LICENSE", "metadata.txt", "__init__.py", "icon.png"}
# What a plugin may hold here; anything else (binary, script, archive) is refused.
SUFFIXES = {".py", ".txt", ".json", ".png", ".svg", ".ts", ".qm", ".html", ".js"}
BARE = {"LICENSE", "LICENSE-GEOLEAF-JS"}
# Where the contract comes from: of use here only, and its commit hash reads as a secret to the
# scanner of the official repository, which would block the version.
KEPT_HOME = {"contract/contract.json"}

Content = dict[str, bytes]


def run(*command: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


def changelog(version: str) -> tuple[str, bool]:
    """The entry of a version, and whether it is its own (else what is not released yet)."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entries = dict(re.findall(r"^## \[([^\]]+)\][^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S))
    entry = entries.get(version) or entries.get("Unreleased", "")
    lines = [line.removeprefix("### ") for line in entry.splitlines() if line.strip()]
    return "\n".join(lines), version in entries


def content(notes: str) -> Content:
    """The files of the package, by path inside the plugin folder."""
    tracked = run("git", "ls-files", NAME).stdout.splitlines()
    out = {str(Path(n).relative_to(NAME)): (ROOT / n).read_bytes() for n in tracked}
    for name in KEPT_HOME:
        del out[name]
    for source in PLUGIN.glob("i18n/*.ts"):
        compiled = source.with_suffix(".qm")
        out[str(compiled.relative_to(PLUGIN))] = compiled.read_bytes()
    indented = notes.replace("\n", "\n    ")
    metadata = out["metadata.txt"].decode().rstrip("\n")
    out["metadata.txt"] = f"{metadata}\nchangelog={indented}\n".encode()
    return dict(sorted(out.items()))


def misplaced(files: Content) -> list[str]:
    """The files the official repository does not want, or misses."""
    out = [f"manquant : {name}" for name in sorted(REQUIRED - files.keys())]
    for name in files:
        path = Path(name)
        if any(part.startswith(".") or part == "__pycache__" for part in path.parts):
            out.append(f"caché : {name}")
        elif path.suffix not in SUFFIXES and path.name not in BARE:
            out.append(f"type refusé : {name}")
    return out


def scanned(files: Content) -> list[str]:
    """What the scanners of the official repository would block, on the very files of the zip."""
    out: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        for name, data in files.items():
            target = Path(folder) / NAME / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        bandit = run("bandit", "-q", "-r", folder)
        if bandit.returncode:
            out.append(f"bandit :\n{bandit.stdout}{bandit.stderr}")
        flake = run("ruff", "check", "--isolated", "--select", "E9,F82", folder)
        if flake.returncode:
            out.append(f"syntaxe ou nom inconnu :\n{flake.stdout}{flake.stderr}")
        # It skips, without a word, any file outside its working directory.
        secrets = run("detect-secrets", "scan", "--all-files", ".", cwd=Path(folder))
        if secrets.returncode:
            return [*out, f"detect-secrets n'a pas tourné :\n{secrets.stderr}"]
        for name, found in json.loads(secrets.stdout)["results"].items():
            kinds = ", ".join(f"{f['type']} ligne {f['line_number']}" for f in found)
            out.append(f"secret possible : {Path(name).name} ({kinds})")
    return out


def unreleasable(general: configparser.SectionProxy, has_entry: bool) -> list[str]:
    """What stands between this version and its publication."""
    keys = ("email", "repository", "tracker", "homepage")
    out = [f"metadata.txt : {key} vide" for key in keys if not general.get(key, "").strip()]
    if not has_entry:
        out.append(f"CHANGELOG.md : pas d'entrée [{general['version']}]")
    if run("git", "status", "--porcelain").stdout:
        out.append("git : des changements ne sont pas committés")
    return out


def write(files: Content, target: Path) -> None:
    """The same content always gives the same bytes: dates and modes are fixed."""
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w") as archive:
        for name, data in files.items():
            entry = zipfile.ZipInfo(f"{NAME}/{name}", (1980, 1, 1, 0, 0, 0))
            entry.external_attr = 0o644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="refuse what blocks a publication")
    args = parser.parse_args()
    reader = configparser.ConfigParser(interpolation=None)
    reader.read(PLUGIN / "metadata.txt", encoding="utf-8")
    general = reader["general"]
    notes, has_entry = changelog(general["version"])
    files = content(notes)
    refused = misplaced(files) + scanned(files)
    if args.release:
        refused += unreleasable(general, has_entry)
    if refused:
        raise SystemExit("\n".join(["Paquet refusé :", *refused]))
    target = ROOT / "dist" / f"{NAME}-{general['version']}.zip"
    write(files, target)
    size = target.stat().st_size
    if size > MAX_BYTES:
        target.unlink()
        raise SystemExit(f"Paquet refusé : {size / 1024 / 1024:.1f} Mo, 25 au plus")
    print(f"{target.relative_to(ROOT)} : {len(files)} fichiers, {size / 1024:.0f} Ko")


if __name__ == "__main__":
    main()
