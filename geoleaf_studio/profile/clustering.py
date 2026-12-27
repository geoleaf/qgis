# SPDX-License-Identifier: GPL-2.0-or-later
"""How the map resolves a cluster style over the profile's, to warn about one hard to read.

After `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from itertools import pairwise
from typing import Any

from .findings import Issue, Severity
from .json_text import Json, as_list, as_object
from .paths import layer_config_path, module_path

_DEFAULT: Json = {
    "steps": [
        {"from": 0, "fillColor": "#51bbd6", "radius": 18},
        {"from": 100, "fillColor": "#f1f075", "radius": 24},
        {"from": 750, "fillColor": "#f28cb1", "radius": 32},
    ],
    "label": {"color": "#333333"},
}
_MIN_CONTRAST = 4.5  # WCAG 1.4.3, for text of this size
_HEX = re.compile(r"#([0-9a-f]{3}|[0-9a-f]{6})", re.IGNORECASE)
_LINEAR_BELOW = 0.04045


def _over(base: Json, block: Json) -> Json:
    out = dict(base)
    for key, value in block.items():
        below = base.get(key)
        if isinstance(value, dict) and isinstance(below, dict):
            out[key] = _over(below, value)
        else:
            out[key] = value
    return out


def _merge(declared: Any, base: Json) -> Json:
    block = as_object(declared)
    out = _over(base, block)
    if "color" in block and "steps" not in block and isinstance(out.get("steps"), list):
        color = block["color"]
        out["steps"] = [{**s, "color": color} if isinstance(s, dict) else s for s in out["steps"]]
    return out


def _luminance(color: Any) -> float | None:
    found = _HEX.fullmatch(color) if isinstance(color, str) else None
    if found is None:
        return None
    digits = found[1] if len(found[1]) == 6 else "".join(c * 2 for c in found[1])  # noqa: PLR2004
    channels = [int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = (
        c / 12.92 if c <= _LINEAR_BELOW else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return float(0.2126 * red + 0.7152 * green + 0.0722 * blue)


def _contrast(a: Any, b: Any) -> float | None:
    one, two = _luminance(a), _luminance(b)
    if one is None or two is None:
        return None
    return (max(one, two) + 0.05) / (min(one, two) + 0.05)


def _in_order(steps: list[Any]) -> bool:
    starts: list[Any] = [as_object(s).get("from") for s in steps]
    if not starts or any(isinstance(v, bool) or not isinstance(v, int | float) for v in starts):
        return False
    rises = all(b > a for a, b in pairwise(starts))
    return bool(starts[0] == 0 and rises)


def _check(path: str, at: str, declared: Json, resolved: Json) -> list[Issue]:
    own = declared.get("steps")
    if isinstance(own, list) and not _in_order(own):
        return [Issue(Severity.WARNING, "cluster-steps", path, f"{at}/steps")]
    label = as_object(declared.get("label")).get("color")
    if "steps" not in declared and label is None:
        return []
    ink = as_object(resolved.get("label")).get("color")
    fills = [as_object(s).get("fillColor") for s in as_list(resolved.get("steps"))]
    ratios = [(r, f) for f in fills if (r := _contrast(ink, f)) is not None]
    if not ratios or min(ratios)[0] >= _MIN_CONTRAST:
        return []
    worst, fill = min(ratios, key=lambda pair: pair[0])
    where = f"{at}/steps" if label is None else f"{at}/label/color"
    detail = f"{ink} / {fill}, {math.floor(worst * 10) / 10:.1f}:1"
    return [Issue(Severity.WARNING, "cluster-contrast", path, where, detail)]


def check_clusters(layers: Iterable[str], files: Mapping[str, Json]) -> list[Issue]:
    """The cluster styles the map would ignore, or whose number is hard to read."""
    path = module_path("cluster")
    declared = as_object(as_object(files.get(path)).get("style"))
    base = _merge(declared, _DEFAULT)
    out = _check(path, "/style", declared, base)
    for layer in layers:
        config = layer_config_path(layer)
        block = as_object(as_object(files.get(config)).get("clustering")).get("style")
        style = as_object(block)
        out += _check(config, "/clustering/style", style, _merge(style, base))
    return out
