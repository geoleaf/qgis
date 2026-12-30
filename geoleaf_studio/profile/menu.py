# SPDX-License-Identifier: GPL-2.0-or-later
"""The menu file of a profile: the functions it can place, and the one to start from.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from .descriptor import CONTRACT
from .json_text import Json

_TAB_ICONS = {"explore": "map", "analyze": "measure", "edit": "draw", "share": "share"}
"""The tabs of the default menu, in order. GeoLeaf names them itself, in the language shown."""


@dataclass(frozen=True)
class MenuFunction:
    """A function a menu can place, its English name, and where the default menu puts it."""

    id: str
    name: str
    zone: str


@lru_cache(maxsize=1)
def menu_functions() -> tuple[MenuFunction, ...]:
    """The functions of the contract, in the order of the default menu."""
    raw = json.loads((CONTRACT / "menu-functions.json").read_text(encoding="utf-8"))
    return tuple(MenuFunction(f["id"], f["name"], f["zone"]) for f in raw)


def start_menu() -> Json:
    """The menu a map shows without a file: every function, one that is off staying absent."""

    def items(zone: str) -> list[Json]:
        return [{"function": f.id} for f in menu_functions() if f.zone == zone]

    return {
        "defaultTab": next(iter(_TAB_ICONS)),
        "tabs": [{"id": t, "icon": icon, "items": items(t)} for t, icon in _TAB_ICONS.items()],
        **{zone: items(zone) for zone in ("main", "bottom", "settings")},
    }
