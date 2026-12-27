# SPDX-License-Identifier: GPL-2.0-or-later
"""Which layer of QGIS a layer of an opened profile goes with."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from qgis.core import QgsRasterLayer

from ..profile.draft import Draft, content
from ..profile.json_text import Json, as_list, as_object
from ..profile.paths import identifier, is_identifier, layer_config_path, layer_data_dir
from ..profile.spec import FLATGEOBUF, GEOJSON, IMAGE, LayerLink, StyleLink
from .layers import geometry_of, style_names

_KINDS = {"line": "polyline", "linestring": "polyline"}


def fits(layer: Any, config: Json) -> bool:
    """Whether a layer of QGIS is of the kind a configuration describes."""
    drawn = "raster" in as_object(config.get("data"))
    if isinstance(layer, QgsRasterLayer) or drawn:
        return isinstance(layer, QgsRasterLayer) and drawn
    said = str(config.get("geometry") or config.get("geometryType") or "").lower()
    return not said or _KINDS.get(said, said) == geometry_of(layer)


def _style_links(layer: Any, config: Json) -> tuple[StyleLink, ...]:
    """The styles that go by the same name on both sides, the default one of the profile first; one
    alone goes with one alone. Without any, the current style of QGIS would come as a new one."""
    held = as_object(config.get("styles"))
    listed = [e for e in as_list(held.get("available")) if isinstance(e, dict) and e.get("id")]
    listed.sort(key=lambda e: e.get("file") != held.get("default"))
    ids = [str(e["id"]) for e in listed]
    # An identifier the plugin would not write itself, or there twice, is left to the profile.
    listed = [e for e, i in zip(listed, ids, strict=True) if is_identifier(i) and ids.count(i) == 1]
    names = style_names(layer)
    if len(listed) == len(names) == 1:
        return (StyleLink(names[0], str(listed[0]["id"])),)
    out: list[StyleLink] = []
    for entry in listed:
        same = (n for n in names if entry.get("label") == n or identifier(n) == entry["id"])
        name = next(same, None)
        if name is not None and name not in {link.name for link in out}:
            out.append(StyleLink(name, str(entry["id"])))
    taken = [i.casefold() for i in ids]
    return tuple(out) or (StyleLink(names[0], identifier(names[0], taken)),)


def tied(layer: Any, layer_id: str, draft: Draft) -> LayerLink:
    """The tie of a layer of an opened profile: it takes nothing of QGIS yet."""
    config = content(draft, layer_config_path(layer_id))
    if isinstance(layer, QgsRasterLayer):
        return LayerLink(layer.id(), (), format=IMAGE, takes=frozenset())
    folder = f"{layer_data_dir(layer_id)}/"
    packed = any(p.startswith(folder) and p.endswith(".fgb") for p in draft.assets)
    styles = _style_links(layer, config)
    return LayerLink(
        layer.id(), styles, format=FLATGEOBUF if packed else GEOJSON, takes=frozenset()
    )


def suggested(
    layers: Iterable[Any], draft: Draft, before: Mapping[str, LayerLink]
) -> dict[str, LayerLink]:
    """The ties that go without saying: the one the layer had, or the only layer of its name."""
    free = {la.id(): la for la in layers}
    out: dict[str, LayerLink] = {}
    for layer_id in draft.layer_ids():
        config = content(draft, layer_config_path(layer_id))
        kin = [la for la in free.values() if fits(la, config)]
        had = before[layer_id].source if layer_id in before else ""
        found = [la for la in kin if la.id() == had]
        found = found or [
            la
            for la in kin
            if la.name() == config.get("label") or identifier(la.name()) == layer_id
        ]
        if len(found) == 1:
            layer = free.pop(found[0].id())
            out[layer_id] = tied(layer, layer_id, draft)
    return out
