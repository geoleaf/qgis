# SPDX-License-Identifier: GPL-2.0-or-later
"""Markers as icons: what GeoLeaf will draw from the sprite, against what QGIS draws."""

from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsMarkerSymbol,
    QgsPathResolver,
    QgsRenderContext,
    QgsSimpleMarkerSymbolLayerBase,
    QgsSvgMarkerSymbolLayer,
    QgsSymbolLayerUtils,
)
from qgis.PyQt.QtCore import QByteArray, QPointF, QRectF
from qgis.PyQt.QtGui import QColor, QPainter
from qgis.PyQt.QtSvg import QSvgRenderer

from geoleaf_studio.reader.icons import drawing_of
from tests_qgis.support import disc, image


def _symbols() -> dict[str, QgsMarkerSymbol]:
    """Each shape of QGIS, and a few of its SVG symbols."""
    shapes = [QgsSimpleMarkerSymbolLayerBase.encodeShape(s) for s in Qgis.MarkerShape]
    symbols = {
        s: disc("230,80,60,200", name=s, size="7", outline_width="0.5", angle="15") for s in shapes
    }
    for path in (
        "amenity/amenity_library.svg",
        "sport/sport_soccer.svg",
        "religion/place_of_worship_christian3.svg",
        "health/health_hospital.svg",
    ):
        symbol = QgsMarkerSymbol()
        full = QgsSymbolLayerUtils.svgSymbolNameToPath(path, QgsPathResolver())
        icon = QgsSvgMarkerSymbolLayer(full, 7)
        icon.setFillColor(QColor("#1f78b4"))
        symbol.changeSymbolLayer(0, icon)
        symbols[path] = symbol
    return symbols


def test_markers_become_icons_that_look_alike() -> None:
    for name, symbol in _symbols().items():
        opacity = 1 if "/" in name else 0.8  # shapes that overlap add up when see-through
        drawing = drawing_of(symbol, opacity)
        assert drawing is not None, name
        size, zoom = 200, 4
        want, got = image(size), image(size)
        painter = QPainter(want)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        context = QgsRenderContext.fromQPainter(painter)
        context.setScaleFactor(zoom * 96 / 25.4)
        symbol.setOpacity(opacity)
        symbol.startRender(context)
        symbol.renderPoint(QPointF(size / 2, size / 2), None, context)
        symbol.stopRender(context)
        painter.end()
        side = drawing.side * zoom
        paths = "".join(
            f'<path fill="{c[:7]}" fill-opacity="{int(c[7:] or "ff", 16) / 255}" '
            f'fill-rule="nonzero" d="{d}"/>'
            for d, c in drawing.shapes
        )
        box = f"0 0 {drawing.side} {drawing.side}"
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">{paths}</svg>'
        painter = QPainter(got)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        corner = (size - side) / 2
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(corner, corner, side, side))
        painter.end()
        a, b = (bytes(i.constBits().asarray(i.sizeInBytes())) for i in (want, got))
        far = sum(abs(x - y) > 70 for x, y in zip(a, b, strict=True))
        inked = sum(x < 250 for x in a) or 1
        limit = 0.15 if "/" in name else 0.06  # thin strokes, a quarter of a pixel apart
        assert far / inked < limit, f"{name} : {far / inked:.0%} de l'encre diffère"
