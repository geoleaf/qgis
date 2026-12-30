# SPDX-License-Identifier: GPL-2.0-or-later
"""The settings GeoLeaf 4 removed, that a former profile or a draft kept in a project still holds.

The schema refuses those of `ui.json`: they are left out of what is written, or the profile could
never go out. GeoLeaf ignores those of the modules: they stay, as any key the plugin does not
know. Either way the user is told.
"""

from __future__ import annotations

from collections.abc import Mapping

from .findings import Issue, warning
from .json_text import Json
from .paths import UI_FILE, module_path
from .pointer import MISSING, get_at, key_path, remove_at

REFUSED: Mapping[str, tuple[str, ...]] = {
    UI_FILE: (
        "/ui/dockPanel",
        "/ui/showPanelThemeToggle",
        "/layerManagerConfig/title",
        "/layerManagerConfig/collapsedByDefault",
    )
}
"""By file, the keys its schema no longer takes."""

IGNORED: Mapping[str, tuple[str, ...]] = {
    "editor": ("/showAddPoi", "/menuPosition"),
    "filter": ("/title", "/actions/applyLabel", "/actions/resetLabel"),
    "geocoding": ("/position",),
    "language-switcher": ("/display",),
    "legend": ("/title", "/position", "/collapsedByDefault"),
    "measure": ("/menuPosition",),
    "table": ("/docked", "/defaultHeight", "/minHeight", "/maxHeight", "/resizable"),
    "theme-toggle": ("/position",),
}
"""By module, the keys nothing reads any more."""


def without_retired(path: str, document: Json) -> Json:
    """A document as GeoLeaf 4 takes it; itself when it holds no removed key."""
    for pointer in REFUSED.get(path, ()):
        document = remove_at(document, key_path(pointer))
    return document


def _held(documents: Mapping[str, Json], path: str, pointers: tuple[str, ...]) -> list[list[str]]:
    document = documents.get(path, {})
    return [k for k in map(key_path, pointers) if get_at(document, k) is not MISSING]


def check_retired(documents: Mapping[str, Json]) -> list[Issue]:
    """The removed settings that documents hold, before they are left out."""
    refused = [
        warning("retired", path, keys, ".".join(keys))
        for path, pointers in REFUSED.items()
        for keys in _held(documents, path, pointers)
    ]
    ignored = [
        warning("retired-ignored", module_path(module), keys, ".".join(keys))
        for module, pointers in IGNORED.items()
        for keys in _held(documents, module_path(module), pointers)
    ]
    return [*refused, *ignored]
