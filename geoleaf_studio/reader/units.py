# SPDX-License-Identifier: GPL-2.0-or-later
"""Sizes and colours of QGIS as GeoLeaf writes them."""

from __future__ import annotations

import math
from collections.abc import Mapping

from qgis.core import Qgis

from ..profile.spec import Loss

# Screen pixels per unit, at the 96 dpi CSS assumes; the names are those of the QGIS files.
PX = {"MM": 96 / 25.4, "Point": 96 / 72, "Pixel": 1.0, "Inch": 96.0}
_NAMES = {"Millimeters": "MM", "Points": "Point", "Pixels": "Pixel", "Inches": "Inch"}
_SHORTEST_COLOR = 3


def tidy(value: float, digits: int = 2) -> float:
    """Rounds half up as JavaScript does, and writes a whole number as one."""
    scale = 10**digits
    rounded = math.floor(value * scale + 0.5) / scale
    return int(rounded) if rounded == int(rounded) else rounded


def color_of(value: str, alpha: float) -> tuple[str, float] | None:
    """A colour of a QGIS property as `#rrggbb` and an opacity."""
    parts = value.split(",")[:4]
    if len(parts) < _SHORTEST_COLOR or not all(p.strip().isdigit() for p in parts):
        return None
    red, green, blue, *rest = (int(p) for p in parts)
    own = rest[0] / 255 if rest else 1.0
    return f"#{red:02x}{green:02x}{blue:02x}", tidy(own * alpha, 3)


def pixels(size: float, unit: str, lost: list[Loss]) -> float | None:
    """A size on screen; `None`, and a loss, for one that follows the map."""
    if unit not in PX:
        lost.append(Loss("unit", unit))
        return None
    return size * PX[unit]


def pixels_of(size: float, unit: Qgis.RenderUnit, lost: list[Loss]) -> float | None:
    """The same, for the units of the QGIS objects."""
    return pixels(size, _NAMES.get(unit.name, unit.name), lost)


def property_pixels(
    props: Mapping[str, str], key: str, lost: list[Loss], unit_key: str = ""
) -> float | None:
    """The size a property holds, in pixels; its unit is the property next to it."""
    if key not in props:
        return None
    return pixels(float(props[key] or 0), props.get(unit_key or f"{key}_unit", "MM"), lost)
