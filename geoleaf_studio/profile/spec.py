# SPDX-License-Identifier: GPL-2.0-or-later
"""What the readers of QGIS describe, and the commands put in the draft."""

from __future__ import annotations

from dataclasses import dataclass

from .json_text import Json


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
    """A layer as QGIS gives it. The first style is the default one; `config` completes it."""

    id: str
    label: str
    geometry: str
    styles: tuple[StyleSpec, ...]
    config: Json
    rank: int = 1
