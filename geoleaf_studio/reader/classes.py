# SPDX-License-Identifier: GPL-2.0-or-later
"""The classes a QGIS renderer draws, each with its symbol and the condition that selects it.

A class on a plain attribute keeps it in its condition; any other is worked out by QGIS for each
feature, in an attribute of its own.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsExpression,
    QgsFeatureRenderer,
    QgsField,
    QgsFields,
    QgsGraduatedSymbolRenderer,
    QgsRuleBasedRenderer,
    QgsSymbol,
)

from ..profile.json_text import Json
from ..profile.spec import Loss
from .computed import ClassByRule, ClassByValue, Computed, Slot, follows_the_map
from .evaluation import is_nothing, text_of

Scales = tuple[float, float]
"""The widest and the closest scale, by their denominators; zero means no limit."""


@dataclass(frozen=True)
class Drawn:
    """A class of the legend. `when` is its condition on a plain attribute, if it has one.

    The symbol is a copy: the one QGIS gives dies with the category or the range that holds it."""

    label: str
    symbol: QgsSymbol
    when: Json | None = None
    scales: Scales = (0, 0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", self.symbol.clone())


@dataclass
class Classes:
    """What a renderer draws. `guards` are conditions that draw nothing, read before the classes;
    `whole` says that every feature has a class."""

    drawn: list[Drawn] = field(default_factory=list)
    computed: Computed | None = None
    guards: list[Json] = field(default_factory=list)
    whole: bool = False
    lost: list[Loss] = field(default_factory=list)


def plain_field(text: str, fields: QgsFields) -> QgsField | None:
    """The attribute an expression is nothing more than, `None` for any other. One with a dot in
    its name does not count: GeoLeaf would look for an attribute inside another."""
    if fields.indexOf(text) >= 0:
        return None if "." in text else fields.at(fields.indexOf(text))
    expression = QgsExpression(text)
    if not expression.isField():
        return None
    index = fields.indexOf(next(iter(expression.referencedColumns()), ""))
    return fields.at(index) if index >= 0 and "." not in fields.at(index).name() else None


def classes_of(
    renderer: QgsFeatureRenderer, fields: QgsFields, slot: Slot, ranked: bool = False
) -> Classes | None:
    """The classes of a renderer, `None` for one that has none. `slot` takes a class
    QGIS works out; `ranked` asks for that even where a plain attribute would do."""
    fields = QgsFields() if ranked else fields
    if isinstance(renderer, QgsCategorizedSymbolRenderer):
        return _categorized(renderer, fields, slot)
    if isinstance(renderer, QgsGraduatedSymbolRenderer):
        return _graduated(renderer, fields, slot)
    if isinstance(renderer, QgsRuleBasedRenderer):
        return _ruled(renderer, slot)
    return None


# --- Categories


def _value(text: str, kind: QgsField) -> str | float | bool | None:
    """A category as the data writes it; `None` when it cannot be told."""
    if kind.typeName().lower() in ("bool", "boolean"):
        return {"true": True, "false": False}.get(text)
    if not kind.isNumeric():
        return text
    try:
        number = float(text)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _is_simple(kind: QgsField | None) -> bool:
    """Whether an attribute goes out as the text or the number QGIS compares."""
    if kind is None:
        return False
    return bool(kind.isNumeric()) or kind.friendlyTypeString().startswith(("Text", "Boolean"))


def _condition(name: str, values: Sequence[Any], inside: bool) -> Json:
    if len(values) == 1:
        return {"field": name, "operator": "==" if inside else "!=", "value": values[0]}
    return {"field": name, "operator": "in" if inside else "notIn", "value": list(values)}


def _categorized(renderer: QgsCategorizedSymbolRenderer, fields: QgsFields, slot: Slot) -> Classes:
    """QGIS compares texts, the last category of a value wins, and one without a value draws all
    that no other names, nulls included."""
    categories = renderer.categories()
    owner: dict[str, int] = {}
    for rank, category in enumerate(categories):
        values = category.value()
        for value in values if isinstance(values, list) else [values]:
            owner[text_of(value)] = rank
    others = owner.pop("", None)
    shown = [rank for rank, c in enumerate(categories) if c.renderState() and c.symbol()]
    out = Classes(whole=others in shown, lost=follows_the_map([renderer.classAttribute()]))
    kind = plain_field(renderer.classAttribute(), fields)
    typed = {text: _value(text, kind) for text in owner} if _is_simple(kind) else {"": None}
    if None not in typed.values() and kind is not None:
        for rank in shown:
            label, symbol = categories[rank].label(), categories[rank].symbol()
            mine = [typed[text] for text, r in owner.items() if r == rank]
            if mine:
                out.drawn.append(Drawn(label, symbol, _condition(kind.name(), mine, True)))
            if rank == others:
                rest = _condition(kind.name(), list(typed.values()), False) if typed else None
                out.drawn.append(Drawn("" if mine else label, symbol, rest))
        return out
    ranks, nobody = {rank: place for place, rank in enumerate(shown, 1)}, -1
    out.drawn = [Drawn(categories[r].label(), categories[r].symbol()) for r in shown]
    out.computed = ClassByValue(
        slot,
        renderer.classAttribute(),
        lambda value: ranks.get(owner.get(text_of(value), nobody if others is None else others)),
    )
    return out


# --- Ranges


def _graduated(renderer: QgsGraduatedSymbolRenderer, fields: QgsFields, slot: Slot) -> Classes:
    """Both bounds belong to a range, and the first range that holds a value wins."""
    ranges = renderer.ranges()
    kind = plain_field(renderer.classAttribute(), fields)
    out = Classes(lost=follows_the_map([renderer.classAttribute()]))
    told = all(r.renderState() and isfinite(r.lowerValue() + r.upperValue()) for r in ranges)
    if kind is not None and kind.isNumeric() and told:
        # GeoLeaf cannot compare a null with a number: it would paint the feature black.
        out.guards.append({"field": kind.name(), "operator": "==", "value": None})
        for r in ranges:
            bounds = [r.lowerValue(), r.upperValue()]
            when = {"field": kind.name(), "operator": "between", "value": bounds}
            out.drawn.append(Drawn(r.label(), r.symbol(), when))
        return out
    shown = [r for r in ranges if r.renderState()]
    out.drawn = [Drawn(r.label(), r.symbol()) for r in shown]
    bounds = [(r.lowerValue(), r.upperValue(), r.renderState()) for r in ranges]

    def rank_of(value: Any) -> int | None:
        if is_nothing(value):
            return None
        try:
            number = float(text_of(value))
        except ValueError:
            number = 0  # so does QGIS
        rank = 0
        for low, high, on in bounds:
            rank += on
            if low <= number <= high:
                return rank if on else None
        return None

    out.computed = ClassByValue(slot, renderer.classAttribute(), rank_of)
    return out


# --- Rules


def narrowed(outer: Scales, inner: Scales) -> Scales:
    """The scales both allow."""
    widest = min((s for s in (outer[0], inner[0]) if s), default=0)
    return widest, max(outer[1], inner[1])


def _ruled(renderer: QgsRuleBasedRenderer, slot: Slot) -> Classes:
    """The rules that draw, from the one below to the one on top."""
    out = Classes()
    ranks: dict[str, int] = {}
    filters: list[str] = []

    def walk(rule: QgsRuleBasedRenderer.Rule, titles: tuple[str, ...], scales: Scales) -> None:
        for child in rule.children():
            if not child.active():
                continue
            filters.append("ELSE" if child.isElse() else child.filterExpression())
            title = child.label() or child.filterExpression()
            names = (*titles, title) if title else titles
            limits = narrowed(scales, (child.minimumScale(), child.maximumScale()))
            if child.symbol() is not None:
                ranks[child.ruleKey()] = len(ranks) + 1
                out.drawn.append(Drawn(" · ".join(names), child.symbol(), None, limits))
            walk(child, names, limits)

    walk(renderer.rootRule(), (), (0, 0))
    out.lost = follows_the_map([text for text in filters if text != "ELSE"])
    out.whole = len(out.drawn) == 1 and not any(filters)
    if not out.whole:
        out.computed = ClassByRule(slot, renderer, ranks)
    return out
