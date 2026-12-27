# SPDX-License-Identifier: GPL-2.0-or-later
"""GeoLeaf Studio for QGIS. Copyright (C) 2026 Mattieu Pottier - GPL-2.0-or-later."""

from __future__ import annotations

from typing import Any


def classFactory(iface: Any) -> Any:
    """Entry point of a QGIS plugin; imported late so the pure modules load without QGIS."""
    from .plugin import GeoLeafStudio  # noqa: PLC0415

    return GeoLeafStudio(iface)
