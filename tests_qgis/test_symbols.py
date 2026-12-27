# SPDX-License-Identifier: GPL-2.0-or-later
"""One symbol at a time: the flat style has the ink QGIS puts on paper, or a loss says why not."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsSvgMarkerSymbolLayer,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

from geoleaf_studio.profile.spec import StyleLink
from geoleaf_studio.reader.icons import drawing_of
from geoleaf_studio.reader.layers import read_styles
from geoleaf_studio.reader.symbols import look_of
from tests_qgis.support import disc
from tests_qgis.test_styles import points

HOLLOW = {"fillOpacity": 0, "opacity": 0}


def ink(symbol: QgsSymbol) -> float:
    """The mean darkness of a symbol QGIS draws in a box, black on white being 1."""
    seen = symbol.asImage(QSize(64, 64))
    total = 0.0
    for x in range(16, 48):
        for y in range(16, 48):
            color = seen.pixelColor(x, y)
            total += color.alphaF() * (1 - color.lightnessF())
    return total / 32**2


def fill(style: str, **more: str) -> QgsFillSymbol:
    look = {"color": "0,0,0,255", "style": style, "outline_style": "no", **more}
    return QgsFillSymbol.createSimple(look)


def test_an_area_has_the_ink_of_qgis() -> None:
    names = ["solid", "no", *(f"dense{i}" for i in range(1, 8))]
    for name in names:
        symbol = fill(name)
        symbol.setOpacity(0.8)
        look = look_of(symbol, 0.5)
        want = ink(symbol) * 0.5
        assert abs(look.style["fillOpacity"] - want) < 0.03, (name, look.style, want)
        assert bool(look.lost) == name.startswith("dense"), name


def test_a_symbol_with_nothing_ticked_draws_nothing() -> None:
    for make in (QgsMarkerSymbol, QgsLineSymbol, QgsFillSymbol):
        symbol = make.createSimple({})
        layer = symbol.symbolLayer(0).clone()
        layer.setEnabled(False)
        symbol.changeSymbolLayer(0, layer)
        style = look_of(symbol, 1).style
        assert {k: style[k] for k in HOLLOW} == HOLLOW, style
        assert not style.get("radius") and not style.get("weight"), style


def hatched(change: Callable[[QgsLinePatternFillSymbolLayer], object] | None = None) -> Any:
    pattern = QgsLinePatternFillSymbolLayer()
    pattern.setSubSymbol(QgsLineSymbol.createSimple({"line_color": "0,0,0,255"}))
    if change:
        change(pattern)
    symbol = QgsFillSymbol()
    symbol.changeSymbolLayer(0, pattern)
    return look_of(symbol, 1)


def test_a_hatch_says_what_its_lines_lose() -> None:
    def lines(**look: str) -> Callable[[QgsLinePatternFillSymbolLayer], object]:
        return lambda pattern: pattern.setSubSymbol(QgsLineSymbol.createSimple(look))

    def off(pattern: QgsLinePatternFillSymbolLayer) -> None:
        sub = pattern.subSymbol()
        layer = sub.symbolLayer(0).clone()
        layer.setEnabled(False)
        sub.changeSymbolLayer(0, layer)

    def twice(pattern: QgsLinePatternFillSymbolLayer) -> None:
        sub = pattern.subSymbol()
        sub.appendSymbolLayer(sub.symbolLayer(0).clone())

    plain = {loss.kind for loss in hatched().lost}
    cases = {
        "hatch-dash": lines(line_style="dash"),
        "offset": lambda pattern: pattern.setOffset(2),
        "extra-layers": twice,
    }
    for kind, change in cases.items():
        assert {loss.kind for loss in hatched(change).lost} - plain == {kind}, kind
    assert "hatch" not in hatched(off).style


def test_a_line_drawn_in_part_says_so() -> None:
    for key, kind in (
        ("trim_distance_start", "line-trim"),
        ("draw_inside_polygon", "line-inside"),
        ("ring_filter", "line-rings"),
    ):
        look = look_of(QgsLineSymbol.createSimple({key: "1"}), 1)
        assert [loss.kind for loss in look.lost] == [kind]


def test_a_hair_line_keeps_its_dashes() -> None:
    look = {"line_width": "0.001", "use_custom_dash": "1", "customdash": "5;2"}
    assert look_of(QgsLineSymbol.createSimple(look), 1).style["weight"] == 1


def test_a_size_that_follows_the_map_is_said_and_makes_no_icon() -> None:
    symbol = svg(shape('fill="#ff0000"'))
    symbol.setSizeUnit(Qgis.RenderUnit.MapUnits)
    look = look_of(symbol, 1)
    assert look.icon is None and "unit" in {loss.kind for loss in look.lost}


KEEP: list[Any] = []


def shape(attributes: str, body: str = "M2 2H18V18H2Z") -> str:
    path = f'<path {attributes} d="{body}"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">{path}</svg>'


def svg(text: str) -> QgsMarkerSymbol:
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    KEEP.append(folder)
    path = Path(folder.name) / "forme.svg"
    path.write_text(text, "utf-8")
    symbol = QgsMarkerSymbol()
    symbol.changeSymbolLayer(0, QgsSvgMarkerSymbolLayer(str(path), 7))
    return symbol


def test_an_icon_keeps_the_opacity_of_its_file() -> None:
    for attribute in ("opacity", "fill-opacity"):
        drawing = drawing_of(svg(shape(f'fill="#ff0000" {attribute}="0.3"')), 1)
        assert drawing is not None
        assert [c[:8] for _, c in drawing.shapes] == ["#ff00004"], drawing.shapes


def test_an_icon_has_the_strokes_of_its_file_and_no_other() -> None:
    for attribute, strokes in (
        ("", 0),
        ('stroke="none"', 0),
        ('stroke="#000"', 1),
        ('style="stroke: black"', 1),
        ('stroke="param(outline)"', 1),
        ('stroke="#00ff00"', 1),
    ):
        symbol = svg(shape(f'fill="#ff0000" {attribute}'))
        layer = symbol.symbolLayer(0).clone()
        layer.setStrokeColor(QColor("black"))
        symbol.changeSymbolLayer(0, layer)
        drawing = drawing_of(symbol, 1)
        assert drawing is not None and len(drawing.shapes) == 1 + strokes, attribute


def test_a_tangle_or_a_far_file_makes_no_icon() -> None:
    corners = [((i * 7919) % 200 / 10, (i * 104729) % 199 / 10) for i in range(300)]
    body = "M" + "L".join(f"{x} {y}" for x, y in corners) + "Z"
    start = time.monotonic()
    assert drawing_of(svg(shape('fill="#ff0000"', body)), 1) is None
    assert time.monotonic() - start < 1
    symbol = QgsMarkerSymbol()
    symbol.changeSymbolLayer(0, QgsSvgMarkerSymbolLayer("http://127.0.0.1:9/x.svg", 7))
    assert drawing_of(symbol, 1) is None


def test_icons_of_categories_that_share_a_value() -> None:
    category = QgsRendererCategory

    def star() -> QgsMarkerSymbol:
        return disc("#ff0000", name="star")

    def square() -> QgsMarkerSymbol:
        return disc("#0000ff", name="square")

    layer = points([["A"], ["B"], [None]], "field=nom:string")
    for cases in (
        [category("A", star(), "1"), category("A", square(), "2")],
        [category("", star(), "autres"), category(None, square(), "nul")],
        [category(["A", ""], star(), "A et autres"), category("B", square(), "B")],
    ):
        layer.setRenderer(QgsCategorizedSymbolRenderer("nom", cases))
        links = [StyleLink(layer.styleManager().currentStyle(), "s")]
        _, reading = read_styles(layer, links)[0]
        assert reading.icons is not None
        rules = reading.content.get("styleRules", [{"when": {"value": 1}}])
        ranks = {rule["when"]["value"] for rule in rules}
        assert {int(i.value) for i in reading.icons.icons} <= ranks


def test_a_profile_with_its_own_icons_keeps_the_discs_seen() -> None:
    layer: QgsVectorLayer = points([["A"]], "field=nom:string")
    layer.setRenderer(QgsSingleSymbolRenderer(disc("#ff0000", name="star")))
    links = [StyleLink(layer.styleManager().currentStyle(), "s")]
    _, reading = read_styles(layer, links, icons=False)[0]
    assert reading.icons is None and reading.content["style"]["fillOpacity"] == 1
    assert "icons-taxonomy" in {loss.kind for loss in reading.lost}
