# SPDX-License-Identifier: GPL-2.0-or-later
"""The attributes GeoLeaf reads by itself: they go out with the data, ticked or not."""

from __future__ import annotations

from .checks import style_fields
from .draft import Draft, content
from .json_text import as_object
from .paths import layer_config_path


def fields_needed(draft: Draft, layer: str) -> set[str]:
    """The attributes the styles and the dates of a layer read."""
    styles = [p for p in draft.files if p.startswith(f"layers/{layer}/styles/")]
    found = {name for p in styles for name, _ in style_fields(content(draft, p))}
    config = layer_config_path(layer)
    dated = as_object(content(draft, config).get("time")) if config in draft.files else {}
    named = [dated.get(k) for k in ("field", "start", "end")]
    named += as_object(dated.get("columns")).values()
    return found | {name for name in named if isinstance(name, str) and name}
