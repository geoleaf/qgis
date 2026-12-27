# SPDX-License-Identifier: GPL-2.0-or-later
"""What the readers of QGIS describe, and the commands put in the draft."""

from __future__ import annotations

from dataclasses import dataclass

from .json_text import Json

GEOJSON = "geojson"
FLATGEOBUF = "flatgeobuf"
SERVED = "served"
"""The features are read at the address of their service, not copied."""
IMAGE = "image"
BASEMAP = "basemap"
FORMATS = frozenset({GEOJSON, FLATGEOBUF, SERVED, IMAGE, BASEMAP})
PICTURES = frozenset({IMAGE, BASEMAP})
"""How a served image goes out, as a layer or as a basemap: it has no style and no attribute."""


DATA, STYLES, SETTINGS = "data", "styles", "settings"
EVERYTHING = frozenset({DATA, STYLES, SETTINGS})
"""What a layer takes from QGIS. A layer of an opened profile takes only what the user asks for."""


@dataclass(frozen=True)
class Loss:
    """Something of the QGIS style that GeoLeaf does not receive: a kind, and its QGIS name."""

    kind: str
    detail: str = ""


@dataclass(frozen=True)
class Drawing:
    """An icon: a square of this side in pixels, and its filled outlines, bottom first.

    `blends` says that its see-through outlines overlap: they get darker there, not in QGIS."""

    side: float
    shapes: tuple[tuple[str, str], ...]
    blends: bool = False


@dataclass(frozen=True)
class Icon:
    """The icon of a class: the value that names it, its label, its drawing."""

    value: str
    label: str
    drawing: Drawing


@dataclass(frozen=True)
class IconSet:
    """The icons of a layer, by the values of an attribute."""

    field: str
    icons: tuple[Icon, ...]


@dataclass(frozen=True)
class StyleSpec:
    """A style file: its identifier, its name, its content without `id`."""

    id: str
    label: str
    content: Json
    lost: tuple[Loss, ...] = ()


@dataclass(frozen=True)
class StyleLink:
    """A named style of QGIS, and the identifier it keeps in the profile."""

    name: str
    id: str


@dataclass(frozen=True)
class LayerLink:
    """What ties a layer of the profile to a layer of QGIS, and how its data is written.

    `source` is the identifier QGIS gives the layer, never its address. The first style is the
    default one, an image has none; `fields` is `None` when every attribute goes out; `takes` is
    what QGIS gives, all of it but for a layer of an opened profile.
    """

    source: str
    styles: tuple[StyleLink, ...]
    fields: tuple[str, ...] | None = None
    precision: int = 6
    format: str = GEOJSON
    takes: frozenset[str] = EVERYTHING


@dataclass(frozen=True)
class LayerSpec:
    """A layer as QGIS gives it. The first style is the default one; `config` completes it.

    An image has no geometry and no style. `section` is its group in the list of layers; `lost`
    is what no style is to blame for."""

    id: str
    label: str
    geometry: str
    styles: tuple[StyleSpec, ...]
    config: Json
    rank: int = 1
    icons: IconSet | None = None
    section: str = ""
    lost: tuple[Loss, ...] = ()
