# SPDX-License-Identifier: GPL-2.0-or-later
"""Pins the packages the preview downloads: writes `geoleaf_studio/output/engine_lock.py`.

The versions are those of the GeoLeaf-JS commit the contract comes from; one that npm does not
have yet gives way to the latest before it. Each package is downloaded, and its size and digest
are written: the plugin takes nothing else.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from geoleaf_studio.output.engine import CORE, MAPLIBRE, PLUGINS, Package
from geoleaf_studio.output.preview_site import plugins_of_page
from geoleaf_studio.profile.json_text import as_object
from tools.sync_contract import CONTRACT, git

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "geoleaf_studio" / "output" / "engine_lock.py"
HEAD = '''# SPDX-License-Identifier: GPL-2.0-or-later
"""What the preview downloads, pinned. Written by `make engine`, never by hand."""

from .engine import Package

PACKAGES = (
'''


def run(*command: str) -> bytes:
    return subprocess.run(command, check=True, capture_output=True).stdout


def rank(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def pinned(name: str, wanted: str) -> Package | None:
    """The package at the wanted version, or the latest that npm has before it; `None` for one that
    npm does not have at all."""
    answer = subprocess.run(
        ["npm", "view", name, "versions", "--json"], capture_output=True, check=False
    )
    listed = json.loads(answer.stdout)
    if isinstance(listed, dict) and as_object(listed.get("error")).get("code") == "E404":
        return None
    known = [v for v in listed if re.fullmatch(r"[\d.]+", v) and rank(v) <= rank(wanted)]
    version = max(known, key=rank)
    if version != wanted:
        print(f"{name} {wanted} n'est pas sur npm : {version} prise.")
    package = Package(name, version, 0, "")
    data = run("curl", "-sSf", package.address)
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    told = json.loads(run("npm", "view", f"{name}@{version}", "dist.integrity", "--json"))
    if told != f"sha512-{digest}":
        raise SystemExit(f"{name} {version} : le fichier reçu n'est pas celui que npm annonce.")
    return Package(name, version, len(data), digest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    source = parser.parse_args().source
    commit = json.loads((CONTRACT / "contract.json").read_text(encoding="utf-8"))["commit"]

    def held(path: str) -> Any:
        return json.loads(git(source, "show", f"{commit}:{path}"))

    installed = held("package-lock.json")["packages"]
    wanted = {
        CORE: held("packages/core/package.json")["version"],
        MAPLIBRE: installed[f"node_modules/{MAPLIBRE}"]["version"],
    }
    for name in plugins_of_page():
        wanted[f"{PLUGINS}{name}"] = held(f"packages/plugins/{name}/package.json")["version"]
    lines, absent = [], []
    for name, version in wanted.items():
        found = pinned(name, str(version))
        if found is None:
            print(f"{name} n'est pas sur npm : l'aperçu s'en passe et le dit.")
            absent.append(name.removeprefix(PLUGINS))
            continue
        lines.append(
            f'    Package(\n        "{found.name}",\n        "{found.version}",\n'
            f"        {found.size},\n"
            f'        "{found.digest}",  # pragma: allowlist secret\n    ),\n'
        )
    names = "".join(f'"{name}", ' for name in absent).rstrip()
    tail = f')\n\nABSENT: tuple[str, ...] = ({names})\n"""The plugins npm does not have yet."""\n'
    LOCK.write_text(HEAD + "".join(lines) + tail, encoding="utf-8", newline="\n")
    print(f"Moteur figé : {len(lines)} paquets.")


if __name__ == "__main__":
    main()
