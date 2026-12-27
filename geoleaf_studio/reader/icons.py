# SPDX-License-Identifier: GPL-2.0-or-later
"""A marker of QGIS as an icon of the profile: outlines filled with colours, nothing else.

GeoLeaf draws the icons of a sprite on a square, one stroke width for each, and knows neither
transforms nor gradients. So QGIS draws its own symbol as vectors, and each outline is taken from
there, placed, its strokes turned into areas. What does not reduce to that is not an icon.
"""

from __future__ import annotations

import re
from base64 import b64decode, b64encode
from collections.abc import Iterator
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from qgis.core import Qgis, QgsReadWriteContext, QgsRenderContext, QgsSymbol, QgsSymbolLayerUtils
from qgis.PyQt.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QTransform
from qgis.PyQt.QtSvg import QSvgGenerator
from qgis.PyQt.QtXml import QDomDocument, QDomElement

from ..profile.spec import Drawing
from .units import tidy

_SCENE = 400  # pixels: the marker is drawn at its centre
_LARGEST = 96  # pixels: beyond, GeoLeaf would blur it
_DPI = 96
_TOKEN = re.compile(r"[MLCZ]|-?[\d.]+(?:e[+-]?\d+)?")
_CAPS = {
    "butt": Qt.PenCapStyle.FlatCap,
    "square": Qt.PenCapStyle.SquareCap,
    "round": Qt.PenCapStyle.RoundCap,
}
_JOINS = {
    "miter": Qt.PenJoinStyle.MiterJoin,
    "bevel": Qt.PenJoinStyle.BevelJoin,
    "round": Qt.PenJoinStyle.RoundJoin,
}
# Qt writes a black stroke on the paths of an SVG file that have none. So the true blacks of the
# file are made a shade lighter first, and what is still black is not there.
_BLACK, _ALMOST = "#000000", "#000001"
_BLACK_STROKE = re.compile(
    r"""(stroke\s*[:=]\s*["']?\s*(?:param\([\w-]+\)\s*)?)"""
    r"""(?:black\b|#000000\b|#000\b|rgb\(0, *0, *0\))"""
)
_FILE_MITER = "4"  # the miter limit of SVG, by which its paths are told
_EMBEDDED = "base64:"
_CURVE = 3
_CLOSED = 6
_CROSSINGS = 400  # of an outline with itself: beyond, untangling it takes seconds
_POINTS = 4000


def _marked(symbol: QgsSymbol) -> None:
    """Makes the black strokes of the SVG files of a symbol ones that can be told."""
    for rank, layer in enumerate(symbol.symbolLayers()):
        if layer.layerType() != "SvgMarker" or not layer.enabled():
            continue
        name, copy = layer.path(), layer.clone()
        embedded = name.startswith(_EMBEDDED)
        held = b64decode(name[len(_EMBEDDED) :]) if embedded else Path(name).read_bytes()
        try:
            text = held.decode("utf-8")
        except UnicodeDecodeError as error:
            raise _NotVectorError("encoding") from error
        if "currentColor" in text:
            raise _NotVectorError("currentColor")
        text = _BLACK_STROKE.sub(rf"\g<1>{_ALMOST}", text)
        copy.setPath(_EMBEDDED + b64encode(text.encode()).decode())
        if copy.strokeColor().name() == _BLACK:
            shade = QColor(_ALMOST)
            shade.setAlphaF(copy.strokeColor().alphaF())
            copy.setStrokeColor(shade)
        symbol.changeSymbolLayer(rank, copy)


class _NotVectorError(Exception):
    """The symbol holds something that is not a plain filled outline: an image, a gradient, a
    tangle of lines."""


def _vectors(symbol: QgsSymbol) -> QDomDocument:
    """What QGIS draws of a symbol, as vectors."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    device = QSvgGenerator()
    device.setOutputDevice(buffer)
    device.setResolution(_DPI)
    device.setSize(QSize(_SCENE, _SCENE))
    device.setViewBox(QRectF(0, 0, _SCENE, _SCENE))
    painter = QPainter(device)
    context = QgsRenderContext.fromQPainter(painter)
    context.setScaleFactor(_DPI / 25.4)
    context.setRasterizedRenderingPolicy(Qgis.RasterizedRenderingPolicy.ForceVector)
    drawn = symbol.clone()
    drawn.setOpacity(1)
    _marked(drawn)
    drawn.startRender(context)
    drawn.renderPoint(QPointF(_SCENE / 2, _SCENE / 2), None, context)
    drawn.stopRender(context)
    painter.end()
    document = QDomDocument()
    document.setContent(buffer.data())
    return document


def _children(element: QDomElement) -> Iterator[QDomElement]:
    child = element.firstChildElement()
    while not child.isNull():
        yield child
        child = child.nextSiblingElement()


def _numbers(text: str) -> list[float]:
    return [float(n) for n in re.split(r"[\s,]+", text.strip()) if n]


def _outline(element: QDomElement) -> QPainterPath:
    """One shape of the output of Qt, which writes absolute moves, lines and cubics only."""
    path, tag = QPainterPath(), element.tagName()

    def at(name: str) -> float:
        return float(element.attribute(name, "0") or 0)

    if tag == "path":
        _trace(path, _TOKEN.findall(element.attribute("d")))
    elif tag in ("polygon", "polyline"):
        numbers = _numbers(element.attribute("points"))
        points = [QPointF(x, y) for x, y in zip(numbers[::2], numbers[1::2], strict=False)]
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)
        if tag == "polygon":
            path.closeSubpath()
    elif tag == "rect":
        path.addRect(QRectF(at("x"), at("y"), at("width"), at("height")))
    elif tag in ("circle", "ellipse"):
        wide, high = at("rx") or at("r"), at("ry") or at("r")
        path.addEllipse(QPointF(at("cx"), at("cy")), wide, high)
    elif tag == "line":
        path.moveTo(at("x1"), at("y1"))
        path.lineTo(at("x2"), at("y2"))
    else:
        raise _NotVectorError(tag)
    return path


def _trace(path: QPainterPath, tokens: list[str]) -> None:
    command, held = "", []
    for part in tokens:
        if part == "Z":
            path.closeSubpath()
        elif part.isalpha():
            command = part
        else:
            held.append(float(part))
            size = 2 * (_CURVE if command == "C" else 1)
            if len(held) < size:
                continue
            points = [QPointF(x, y) for x, y in zip(held[::2], held[1::2], strict=True)]
            {"M": path.moveTo, "L": path.lineTo, "C": path.cubicTo}[command](*points)
            held.clear()


def _paint(group: QDomElement, key: str, alpha: float) -> str:
    """A colour with its opacity, nothing for one that does not show."""
    name = group.attribute(key, "none")
    if name == "none":
        return ""
    color = QColor(name)
    if not color.isValid():
        raise _NotVectorError(name)
    opacity = float(group.attribute(f"{key}-opacity", "1")) * alpha
    code = f"{round(opacity * 255):02x}"
    return "" if code == "00" else color.name() + ("" if code == "ff" else code)


def _stroked(path: QPainterPath, group: QDomElement) -> QPainterPath:
    pen = QPainterPathStroker()
    pen.setWidth(float(group.attribute("stroke-width", "1")))
    pen.setCapStyle(_CAPS.get(group.attribute("stroke-linecap"), Qt.PenCapStyle.FlatCap))
    pen.setJoinStyle(_JOINS.get(group.attribute("stroke-linejoin"), Qt.PenJoinStyle.MiterJoin))
    dashes = group.attribute("stroke-dasharray", "none")
    if dashes != "none":
        pen.setDashPattern([n / pen.width() for n in _numbers(dashes)])
    return pen.createStroke(path)


def _refuse_a_tangle(path: QPainterPath) -> None:
    """Refuses an outline that Qt would take seconds to turn into areas."""
    if path.elementCount() > _POINTS:
        raise _NotVectorError("points")
    sides = [
        (a, b) if a.x() <= b.x() else (b, a)
        for part in path.toSubpathPolygons()
        for a, b in pairwise(part)
    ]
    sides.sort(key=lambda side: side[0].x())
    crossings = 0
    for i, (a, b) in enumerate(sides):
        for c, d in sides[i + 1 :]:
            if c.x() >= b.x():
                break
            crossings += _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0
        if crossings > _CROSSINGS:
            raise _NotVectorError("crossings")


def _side(a: QPointF, b: QPointF, c: QPointF) -> float:
    """On which side of the line from `a` to `b` a point is, by the sign."""
    return float((b.x() - a.x()) * (c.y() - a.y()) - (b.y() - a.y()) * (c.x() - a.x()))


Area = tuple[QPainterPath, str]


def _areas(group: QDomElement, alpha: float) -> Iterator[Area]:
    """The filled areas of a group, in the order they are drawn."""
    matrix = _numbers(group.attribute("transform", "matrix(1,0,0,1,0,0)")[len("matrix(") : -1])
    if len(matrix) != _CLOSED:
        raise _NotVectorError("transform")
    place = QTransform(*matrix)
    alpha *= float(group.attribute("opacity", "1") or 1)
    fill, stroke = _paint(group, "fill", alpha), _paint(group, "stroke", alpha)
    if group.attribute("stroke") == _BLACK and group.attribute("stroke-miterlimit") == _FILE_MITER:
        stroke = ""
    for element in _children(group):
        if element.tagName() == "g":
            yield from _areas(element, alpha)
            continue
        path = _outline(element)
        _refuse_a_tangle(path)
        odd = element.attribute("fill-rule", "evenodd") == "evenodd"
        path.setFillRule(Qt.FillRule.OddEvenFill if odd else Qt.FillRule.WindingFill)
        if fill:
            yield place.map(path.simplified() if odd else path), fill
        if stroke:
            yield place.map(_stroked(path, group).simplified()), stroke


def _written(path: QPainterPath, shift: float) -> str:
    """The outline as SVG writes it, its corner moved to the origin."""
    out, i, count = [], 0, path.elementCount()
    while i < count:
        first = path.elementAt(i)
        size = _CURVE if first.type == QPainterPath.ElementType.CurveToElement else 1
        points = [path.elementAt(i + k) for k in range(size)]
        letter = "C" if size == _CURVE else "M" if first.isMoveTo() else "L"
        out.append(letter + " ".join(f"{tidy(p.x - shift)} {tidy(p.y - shift)}" for p in points))
        i += size
    return "".join(out) + "Z"


def _files(symbol: QgsSymbol) -> tuple[tuple[str, float], ...] | None:
    """The files a symbol draws and their dates, `None` when one is not on this computer: QGIS
    would draw its placeholder."""
    out = []
    for layer in symbol.symbolLayers():
        name = layer.path() if layer.enabled() and hasattr(layer, "path") else ""
        if not name or name.startswith(_EMBEDDED):
            continue
        file = Path(name)
        if not file.is_file():
            return None
        out.append((name, file.stat().st_mtime))
    return tuple(out)


def drawing_of(symbol: QgsSymbol, opacity: float) -> Drawing | None:
    """The symbol as a square of filled outlines, centred on its point; `None` when it is not
    made of these, or too large for GeoLeaf to draw it sharp."""
    files = _files(symbol)
    if files is None:
        return None
    document = QDomDocument()
    node = QgsSymbolLayerUtils.saveSymbol("", symbol, document, QgsReadWriteContext())
    document.appendChild(node)
    return _drawn(document.toString(), opacity, files)


@lru_cache(maxsize=1024)
def _drawn(text: str, opacity: float, files: tuple[tuple[str, float], ...]) -> Drawing | None:
    """The same, from the text of the symbol: it is asked again each time a layer is shown."""
    document = QDomDocument()
    document.setContent(text)
    symbol = QgsSymbolLayerUtils.loadSymbol(document.documentElement(), QgsReadWriteContext())
    try:
        root = _vectors(symbol).documentElement()
        groups = [g for g in _children(root) if g.tagName() == "g"]
        areas = [a for g in groups for a in _areas(g, symbol.opacity() * opacity)]
    except _NotVectorError:
        return None
    areas = [(p, c) for p, c in areas if not p.isEmpty()]
    if not areas:
        return None
    middle = _SCENE / 2
    reach = 0.0
    for path, _ in areas:
        box = path.boundingRect()
        edges = (box.left(), box.right(), box.top(), box.bottom())
        reach = max(reach, *(abs(edge - middle) for edge in edges))
    if reach * 2 > _LARGEST:
        return None
    shapes = tuple((_written(path, middle - reach), color) for path, color in areas)
    blends = bool(files) and len(shapes) > 1 and symbol.opacity() * opacity < 1
    return Drawing(tidy(reach * 2), shapes, blends)
