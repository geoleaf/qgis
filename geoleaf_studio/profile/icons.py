# SPDX-License-Identifier: GPL-2.0-or-later
"""The icons QGIS gives, as GeoLeaf takes them: one sprite, and a taxonomy that says which value of
which attribute shows which icon.

GeoLeaf gives all icons one size, so each drawing is centred in a square as large as the largest.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from .commands import Command
from .draft import DataAsset, Draft, DraftFile, alike, with_assets, with_files
from .json_text import Json, as_object
from .paths import module_path
from .spec import Drawing, IconSet, LayerSpec

SPRITE = "icons/qgis.svg"
_PREFIX = "qgis-"  # the legend of GeoLeaf looks for another name without one
_TAXONOMY = module_path("taxonomy")
_RASTER = 24  # pixels: the size GeoLeaf draws an icon at, for an `iconSize` of 1
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _moved(outline: str, by: float) -> str:
    """An outline moved along both axes: it holds absolute coordinates only."""
    return _NUMBER.sub(lambda n: f"{round(float(n[0]) + by, 2):g}", outline)


def _symbol(name: str, drawing: Drawing, side: float) -> str:
    gap = (side - drawing.side) / 2
    shapes = "".join(f'<path fill="{c}" d="{_moved(d, gap)}"/>' for d, c in drawing.shapes)
    # GeoLeaf strokes a shape that does not say it has no stroke; it knows no « none ».
    look = f'viewBox="0 0 {side:g} {side:g}" stroke="#00000000" fill="none"'
    return f'<symbol id="{_PREFIX}{name}" {look}>{shapes}</symbol>'


def _sets(specs: Sequence[LayerSpec]) -> dict[str, IconSet]:
    return {s.id: s.icons for s in specs if s.icons}


def _side(sets: dict[str, IconSet]) -> float:
    return max(i.drawing.side for held in sets.values() for i in held.icons)


def sprite_of(specs: Sequence[LayerSpec]) -> str:
    """The sprite of the profile, empty without icons."""
    sets = _sets(specs)
    if not sets:
        return ""
    symbols = [
        _symbol(f"{layer}-{icon.value}", icon.drawing, _side(sets))
        for layer, held in sets.items()
        for icon in held.icons
    ]
    return "\n".join(['<svg xmlns="http://www.w3.org/2000/svg">', *symbols, "</svg>", ""])


def _taxonomy(profile: str, sets: dict[str, IconSet]) -> Json:
    def categories(layer: str, held: IconSet) -> Json:
        return {
            icon.value: {
                "svgId": f"{layer}-{icon.value}",
                "marker": False,
                **({"label": icon.label} if icon.label else {}),
            }
            for icon in held.icons
        }

    return {
        "enabled": True,
        "icons": {
            "spriteUrl": f"../profiles/{profile}/{SPRITE}",
            "symbolPrefix": _PREFIX,
            "iconSize": round(_side(sets) / _RASTER, 4),
        },
        "taxonomies": {
            layer: {"categoryField": held.field, "categories": categories(layer, held)}
            for layer, held in sets.items()
        },
        "layers": {layer: {"use": layer} for layer in sets},
    }


def is_ours(draft: Draft) -> bool:
    """Whether the taxonomy of a profile is the one written here, or there is none."""
    file = draft.files.get(_TAXONOMY)
    if file is not None and file.opened:
        return False
    address = as_object(file.base.get("icons")).get("spriteUrl", "") if file else ""
    return file is None or str(address).endswith(f"/{SPRITE}")


def put_icons(specs: Sequence[LayerSpec]) -> Command:
    """Makes the taxonomy hold the icons of these layers. One the user brought is left alone."""

    def apply(draft: Draft) -> Draft:
        if not is_ours(draft):
            return draft
        sets, held = _sets(specs), draft.files.get(_TAXONOMY)
        if not sets:
            if held is None:
                return draft
            return with_assets(with_files(draft, [], [_TAXONOMY]), [], [SPRITE])
        base = _taxonomy(draft.id, sets)
        after = replace(held, base=base) if held else DraftFile(_TAXONOMY, base)
        size = len(sprite_of(specs).encode())
        out = draft if held and alike(held, after) else with_files(draft, [after])
        return with_assets(out, [DataAsset(SPRITE, size)])

    return Command("icons", apply)
