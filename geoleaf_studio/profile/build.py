# SPDX-License-Identifier: GPL-2.0-or-later
"""Assembles the documents of a GeoLeaf profile, and checks them against the embedded schemas.

Pure: nothing here knows QGIS. The readers describe what they found with the classes below.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .schema import Checker, Finding

Json = dict[str, Any]
CONTRACT = Path(__file__).resolve().parent.parent / "contract"
_ID_LENGTH = 64


@dataclass(frozen=True)
class Loss:
    """Something of the QGIS style that GeoLeaf does not receive: a kind, and its QGIS name."""

    kind: str
    detail: str = ""


@dataclass(frozen=True)
class StyleSpec:
    """A style file: its identifier, its name, its content without `id`."""

    id: str
    label: str
    content: Json
    lost: tuple[Loss, ...] = ()


@dataclass(frozen=True)
class LayerSpec:
    """A layer of the profile. The first style is the default one."""

    id: str
    label: str
    geometry: str
    data_file: str
    styles: tuple[StyleSpec, ...]


@dataclass(frozen=True)
class ProfileSpec:
    """A profile. `bounds` is west, south, east, north, in degrees; layers go top first."""

    id: str
    label: str
    bounds: tuple[float, float, float, float]
    layers: tuple[LayerSpec, ...] = field(default=())


def identifier(name: str, taken: Iterable[str] = ()) -> str:
    """A GeoLeaf identifier from any name, distinct from those already taken."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[: _ID_LENGTH - 4] or "couche"
    used, candidate, rank = set(taken), base, 2
    while candidate in used:
        candidate, rank = f"{base}_{rank}", rank + 1
    return candidate


def layer_documents(layer: LayerSpec, rank: int) -> dict[str, Json]:
    """The configuration of a layer and its style files, by path."""
    root = f"layers/{layer.id}"
    config: Json = {
        "id": layer.id,
        "label": layer.label,
        "zIndex": rank,
        "geometry": layer.geometry,
        "data": {"directory": "data", "file": layer.data_file},
        "styles": {
            "directory": "styles",
            "default": f"{layer.styles[0].id}.json",
            "available": [
                {"id": s.id, "label": s.label, "file": f"{s.id}.json"} for s in layer.styles
            ],
        },
    }
    documents = {f"{root}/{layer.id}_config.json": config}
    for style in layer.styles:
        documents[f"{root}/styles/{style.id}.json"] = {"id": style.id, **style.content}
    return documents


def documents(spec: ProfileSpec) -> dict[str, Json]:
    """Every JSON file of the profile, by path relative to its folder."""
    west, south, east, north = spec.bounds
    out: dict[str, Json] = {
        "profile.json": {
            "id": spec.id,
            "label": spec.label,
            "map": {"bounds": [[south, west], [north, east]]},
            "Files": {
                "themesFile": "config/core/themes.json",
                "layersFile": "config/core/layers.json",
                "basemapsFile": "config/core/basemaps.json",
            },
        },
        "config/core/themes.json": {
            "defaultTheme": "projet",
            "themes": [
                {
                    "id": "projet",
                    "label": spec.label,
                    "type": "primary",
                    "layers": [
                        {"id": la.id, "visible": True, "style": la.styles[0].id}
                        for la in spec.layers
                    ],
                }
            ],
        },
        "config/core/layers.json": {
            "layers": [
                {"id": la.id, "configFile": f"layers/{la.id}/{la.id}_config.json"}
                for la in spec.layers
            ]
        },
        "config/core/basemaps.json": {"basemaps": {}},
    }
    for index, layer in enumerate(spec.layers):
        out.update(layer_documents(layer, len(spec.layers) - index))
    return out


def schema_of(path: str) -> str:
    """The name of the schema that judges a file of a profile."""
    parts = path.split("/")
    if path == "profile.json":
        return "profile"
    if parts[0] == "config":
        return parts[-1].removesuffix(".json")
    return "style" if parts[2] == "styles" else "layer-config"


def check(files: Mapping[str, Json]) -> dict[str, list[Finding]]:
    """The refusals of the GeoLeaf schemas, by file; empty when the profile conforms."""
    checkers: dict[str, Checker] = {}
    refused: dict[str, list[Finding]] = {}
    for path, document in files.items():
        name = schema_of(path)
        if name not in checkers:
            schema = CONTRACT / "schemas" / f"{name}.schema.json"
            checkers[name] = Checker(json.loads(schema.read_text(encoding="utf-8")))
        findings = checkers[name].check(document)
        if findings:
            refused[path] = findings
    return refused
