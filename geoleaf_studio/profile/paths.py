# SPDX-License-Identifier: GPL-2.0-or-later
"""Where a file of a profile may live, and what an identifier may look like.

The structure is a closed list: a path it does not name is not part of a profile, whatever an
archive declares, so nothing a server would run can be written next to the application.

The rules are those of `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from enum import Enum

from .json_text import UNSAFE_KEYS

PROFILE_FILE = "profile.json"
README_FILE = "README.md"
CORE_DIR = "config/core"
PLUGINS_DIR = "config/plugins"
LAYERS_DIR = "layers"
STYLES_DIR = "styles"
LAYERS_FILE = f"{CORE_DIR}/layers.json"
THEMES_FILE = f"{CORE_DIR}/themes.json"
UI_FILE = f"{CORE_DIR}/ui.json"
MENU_FILE = f"{CORE_DIR}/menu.json"
BASEMAPS_FILE = f"{CORE_DIR}/basemaps.json"

_ID_LENGTH = 64
_MAX_PATH = 512
_LAYER_CONFIG_DEPTH = 3
_LAYER_FILE_DEPTH = 4
_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_DEVICE = re.compile(
    "(?:con|prn|aux|nul|conin\\$|conout\\$|clock\\$|(?:com|lpt)[0-9\u00b9\u00b2\u00b3])",
    re.IGNORECASE,
)
_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.([a-z0-9]{1,8})")
_BUNDLE = re.compile(r"profile-bundle(?:\.[0-9a-f]{8,64})?\.json")
_COMPANIONS = frozenset({"md", "txt", "qml"})
_LAYER_IMAGES = frozenset({"svg", "png"})
_DATA = frozenset({"geojson", "json", "fgb", "csv"})


class Kind(Enum):
    """How a file of a profile is held."""

    JSON = "json"
    DATA = "data"
    COMPANION = "companion"
    BUNDLE = "bundle"
    GENERATED = "generated"


def _is_device(name: str) -> bool:
    return bool(_DEVICE.fullmatch(name.split(".", maxsplit=1)[0].rstrip()))


def is_identifier(value: object) -> bool:
    """Whether a text can name a layer, a module or a style, on any server."""
    return isinstance(value, str) and bool(_IDENTIFIER.fullmatch(value)) and not _is_device(value)


def identifier(name: str, taken: Iterable[str] = ()) -> str:
    """A GeoLeaf identifier from any name, distinct from those already taken."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[: _ID_LENGTH - 4].rstrip("_") or "couche"
    base = f"{base}_1" if _is_device(base) or base in UNSAFE_KEYS else base
    used, candidate, rank = set(taken), base, 2
    while candidate in used:
        candidate, rank = f"{base}_{rank}", rank + 1
    return candidate


def is_safe_path(path: str) -> bool:
    """Whether a relative path stays in the profile, on Linux as on Windows."""
    if not path or len(path) > _MAX_PATH or "\\" in path or path.startswith("/"):
        return False
    if re.search(r"[\x00-\x1f\x7f:]", path):
        return False
    return all(
        part not in ("", ".", "..") and part[-1] not in ". " and not _is_device(part)
        for part in path.split("/")
    )


def layer_config_path(layer: str) -> str:
    return f"{LAYERS_DIR}/{layer}/{layer}_config.json"


def layer_data_path(layer: str, folder: object, name: str) -> str:
    """Where a layer's data file sits, by the rule of the map: under the folder of the layer, unless
    `folder` begins with `../`, read once from the PROFILE folder. Several layers share a file so.
    """
    path = f"{folder}/{name}" if isinstance(folder, str) and folder else name
    return path[3:] if path.startswith("../") else f"{LAYERS_DIR}/{layer}/{path}"


def layer_style_path(layer: str, style: str) -> str:
    return f"{LAYERS_DIR}/{layer}/{STYLES_DIR}/{style}.json"


def layer_data_dir(layer: str) -> str:
    return f"{LAYERS_DIR}/{layer}/data"


def module_path(module: str) -> str:
    return f"{PLUGINS_DIR}/{module}.json"


def _root_kind(name: str, extension: str) -> Kind | None:
    if name in (PROFILE_FILE, README_FILE):
        return Kind.JSON if name == PROFILE_FILE else Kind.GENERATED
    return Kind.COMPANION if extension in _COMPANIONS else None


def _layer_kind(parts: list[str], extension: str) -> Kind | None:
    if not is_identifier(parts[1]):
        return None
    if len(parts) == _LAYER_CONFIG_DEPTH:
        folder, companions = "", _COMPANIONS | _LAYER_IMAGES
    elif len(parts) == _LAYER_FILE_DEPTH and parts[2] in (STYLES_DIR, "data"):
        folder, companions = parts[2], _COMPANIONS
    else:
        return None
    if folder == "data":
        return Kind.DATA if extension in _DATA else None
    if extension == "json":
        return Kind.JSON
    return Kind.COMPANION if extension in companions else None


def file_kind(path: str) -> Kind | None:
    """How a file is held, by its (already safe) path; `None` when a profile has no such file."""
    parts = path.split("/")
    name = parts[-1]
    if len(parts) == 1 and _BUNDLE.fullmatch(name):
        return Kind.BUNDLE
    match = _FILE_NAME.fullmatch(name)
    if match is None:
        return None
    extension = match[1]
    if len(parts) == 1:
        return _root_kind(name, extension)
    folder = "/".join(parts[:-1])
    if folder == "icons":
        return Kind.DATA if extension == "svg" else None
    if folder in (CORE_DIR, PLUGINS_DIR):
        known = extension == "json" and is_identifier(name.removesuffix(".json"))
        return Kind.JSON if known else None
    return _layer_kind(parts, extension) if parts[0] == LAYERS_DIR and len(parts) > 1 else None
