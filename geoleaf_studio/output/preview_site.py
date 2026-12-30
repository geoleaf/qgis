# SPDX-License-Identifier: GPL-2.0-or-later
"""What the preview serves: the page of GeoLeaf, its engine, and one profile.

The page is the one GeoLeaf deploys, but for what has no place on this computer: the studio, the
service worker, the manifest, the start-up of a workstation. It gains one script, that tells the
plugin what goes wrong and loads the page again when the profile changes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..profile.json_text import Json, stringify
from ..profile.paths import is_safe_path

_HERE = Path(__file__).resolve().parent
_APP = _HERE.parent / "contract" / "app"
_PLUGIN = re.compile(r"dist/geoleaf-([a-z-]+)\.plugin\.js")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_STUDIO = re.compile(
    r"^[^\n]*GEOLEAF-DEPLOY:GATED-BLOCK studio[^\n]*START.*?GATED-BLOCK studio[^\n]*END[^\n]*\n",
    re.S | re.M,
)
_WORKSTATION = re.compile(r'\s*<script[^>]*src="connector\.local\.js"[^>]*></script>')
_MANIFEST = re.compile(r'\s*<link[^>]*rel="(?:manifest|apple-touch-icon)"[^>]*/>')
_GUARD = '<script src="boot-guard.js"></script>'
_GLOBAL = 'import * as maplibregl from "./maplibre-gl.mjs";\nglobalThis.maplibregl = maplibregl;\n'
KINDS = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".geojson": "application/geo+json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".fgb": "application/octet-stream",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".md": "text/plain; charset=utf-8",
}
"""The files served, by suffix; no other goes out."""


class PageError(Exception):
    """The page of GeoLeaf no longer has the parts the preview changes."""


def _text(name: str) -> str:
    return (_APP / name).read_text(encoding="utf-8")


def _changed(pattern: re.Pattern[str], text: str, by: str = "") -> str:
    out, count = pattern.subn(by, text)
    if not count:
        raise PageError(pattern.pattern)
    return out


def page() -> str:
    """The page, as the preview serves it."""
    text = _changed(_WORKSTATION, _changed(_MANIFEST, _COMMENT.sub("", _text("index.html"))))
    text = text.replace("src/assets/icons/", "icons/")
    # The preview is not served over https: the browser would ask for every file there.
    text = _changed(re.compile(r"\s*upgrade-insecure-requests;"), text)
    return _changed(
        re.compile(re.escape(_GUARD)), text, f'<script src="preview.js"></script>{_GUARD}'
    )


def start() -> str:
    """The script that starts GeoLeaf, without the studio."""
    return _changed(_STUDIO, _text("init.js"))


def plugins_of_page() -> list[str]:
    """The plugins this page may load."""
    return sorted(set(_PLUGIN.findall(page() + start())))


def _settings(profile: str, label: str) -> Json:
    """The settings of the site around the profile: the plainest ones."""
    return {
        "debug": False,
        "data": {
            "activeProfile": profile,
            "profilesBasePath": "./profiles",
            "availableProfiles": [{"id": profile, "displayLabel": label}],
        },
        "modules": {
            "branding": {"enabled": True, "position": "bottomleft"},
            "pwa": {"enabled": False},
        },
    }


@dataclass(frozen=True)
class Shown:
    """The profile on show: its folder, and a number that grows each time it is written."""

    folder: Path
    id: str
    label: str
    turn: int


class Site:
    """Finds what a path of the preview stands for. Anything not foreseen is nothing."""

    def __init__(self, engine: Path) -> None:
        self._engine = engine
        self._written = {
            "": page().encode(),
            "init.js": start().encode(),
            **{f"dist/chunks/{f.name}": f.read_bytes() for f in (_APP / "lang").glob("*.js")},
            "boot-guard.js": _text("boot-guard.js").encode(),
            "preview.js": (_HERE / "preview.js").read_bytes(),
            "icons/fav.png": (_APP / "fav.png").read_bytes(),
            "vendor/maplibre-gl/global.mjs": _GLOBAL.encode(),
        }
        self.shown: Shown | None = None

    def find(self, path: str) -> tuple[bytes | Path, str] | None:
        """The content of a path and its kind."""
        shown = self.shown
        if shown is None:
            return None
        kind = KINDS.get(Path(path).suffix.lower()) if path else KINDS[".html"]
        if path in self._written and kind:
            return self._written[path], kind
        if path == "state":
            return stringify({"turn": shown.turn}).encode(), KINDS[".json"]
        if path == "profiles/geoleaf.config.json":
            return stringify(_settings(shown.id, shown.label)).encode(), KINDS[".json"]
        file = self._file(path, shown)
        return (file, kind) if file is not None and kind else None

    def _file(self, path: str, shown: Shown) -> Path | None:
        """A file of the engine or of the profile; never one a path would reach outside them."""
        roots = {
            "dist/": self._engine / "dist",
            "vendor/maplibre-gl/": self._engine / "vendor",
            f"profiles/{shown.id}/": shown.folder,
        }
        for prefix, root in roots.items():
            rest = path.removeprefix(prefix)
            if rest == path or not is_safe_path(rest):
                continue
            file = (root / rest).resolve()
            if file.is_relative_to(root.resolve()) and file.is_file():
                return file
        return None
