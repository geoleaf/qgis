# SPDX-License-Identifier: GPL-2.0-or-later
"""Attributes QGIS works out for each feature when the data goes out: its class, its label.

GeoLeaf reads attributes, not expressions. So QGIS says which class draws a feature and what its
label shows, with its own engine, and the profile only holds the answer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from qgis.core import (
    QgsExpression,
    QgsExpressionContext,
    QgsFeature,
    QgsFields,
    QgsPalLayerSettings,
    QgsRenderContext,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsStringUtils,
    QgsVariantUtils,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QLocale, Qt, QTime

from ..profile.spec import Loss

_PLAIN, _SHORTEST = QLocale.c(), -128  # `QLocale::FloatingPointShortest`
_ISO = Qt.DateFormat.ISODateWithMs


def text_of(value: Any) -> str:
    """A value as QGIS turns it into text; nothing for a null."""
    if value is None or QgsVariantUtils.isNull(value):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(_PLAIN.toString(value, "g", _SHORTEST))
    if isinstance(value, QDate | QDateTime | QTime):
        return str(value.toString(_ISO))
    return str(value)


@dataclass
class Evaluation:
    """What QGIS needs to evaluate an expression on a feature, away from the project."""

    expressions: QgsExpressionContext
    fields: QgsFields
    render: QgsRenderContext = field(default_factory=QgsRenderContext)

    def __post_init__(self) -> None:
        self.expressions.setFields(self.fields)
        self.render.setExpressionContext(self.expressions)

    def on(self, feature: QgsFeature) -> None:
        self.render.expressionContext().setFeature(feature)

    def ready(self, text: str) -> QgsExpression:
        expression = QgsExpression(text)
        expression.prepare(self.render.expressionContext())
        return expression

    def of(self, expression: QgsExpression) -> Any:
        return expression.evaluate(self.render.expressionContext())


Reader = Callable[[QgsFeature], Any]


@dataclass(frozen=True)
class Slot:
    """Where a worked out value goes: a name free in the data, and the style that reads it."""

    name: str
    style: str


class Computed:
    """An attribute to work out. `several` counts the features that had more than one answer, of
    which one went out."""

    whole = True
    """Whether the values are whole numbers; texts otherwise."""

    def __init__(self, slot: Slot) -> None:
        self.name = slot.name
        self.style = slot.style
        self.several = 0

    def reader(self, world: Evaluation) -> Reader:
        """The function that gives the value of a feature, set on it by `world.on` before."""
        raise NotImplementedError

    def lost(self) -> tuple[Loss, ...]:
        """What only the features could tell, once all are read."""
        return ()


class ClassByValue(Computed):
    """The rank of the class of an expression, from 1; `None` for a feature no class draws."""

    def __init__(self, slot: Slot, expression: str, rank_of: Callable[[Any], int | None]) -> None:
        super().__init__(slot)
        self._expression = expression
        self._rank_of = rank_of

    def reader(self, world: Evaluation) -> Reader:
        expression = world.ready(self._expression)
        return lambda _feature: self._rank_of(world.of(expression))


class ClassByRule(Computed):
    """The rank of the rule that draws a feature, from 1; the one on top when several do."""

    def __init__(
        self, slot: Slot, renderer: QgsRuleBasedRenderer, ranks: Mapping[str, int]
    ) -> None:
        super().__init__(slot)
        self._renderer = renderer.clone()
        self._ranks = ranks

    def reader(self, world: Evaluation) -> Reader:
        renderer = self._renderer
        renderer.startRender(world.render, world.fields)  # at no scale: every rule takes part

        def rank(feature: QgsFeature) -> int | None:
            keys = renderer.legendKeysForFeature(feature, world.render)
            found = sorted(self._ranks[k] for k in keys if k in self._ranks)
            self.several += len(found) > 1
            return found[-1] if found else None

        return rank

    def lost(self) -> tuple[Loss, ...]:
        return (Loss("several-rules", str(self.several)),) if self.several else ()


class Constant(Computed):
    """The same class for all: what an icon needs on a layer with a single symbol."""

    def reader(self, _world: Evaluation) -> Reader:
        return lambda _feature: 1


def label_text(settings: QgsPalLayerSettings, value: Any) -> str:
    """The text QGIS writes for a value, its lines cut where QGIS cuts them. Its spaces do not
    break: GeoLeaf would cut a long line elsewhere."""
    text = text_of(value)
    if settings.useSubstitutions:
        text = settings.substitutions.process(text)
    text = QgsStringUtils.capitalize(text, settings.format().capitalization())
    if settings.formatNumbers:
        text = _number(settings, text)
    if settings.wrapChar:
        text = text.replace(settings.wrapChar, "\n")
    if settings.autoWrapLength > 0:
        longest = settings.useMaxLineLengthForAutoWrap
        text = QgsStringUtils.wordWrap(text, settings.autoWrapLength, longest)
    return str(text).replace(" ", "\u00a0")


def _number(settings: QgsPalLayerSettings, text: str) -> str:
    try:
        number = float(text)
    except ValueError:
        return text
    sign = "+" if settings.plusSign and number > 0 else ""
    return sign + str(QLocale().toString(number, "f", settings.decimals))


@dataclass
class _Rule:
    """A labelling rule, ready to be asked."""

    test: QgsExpression | None
    otherwise: bool
    settings: QgsPalLayerSettings | None
    value: QgsExpression | None
    under: list[_Rule]


class LabelText(Computed):
    """The label of a feature; the first one when several rules give it one."""

    whole = False

    def __init__(self, slot: Slot, root: QgsRuleBasedLabeling.Rule) -> None:
        super().__init__(slot)
        self._root = root.clone()

    def reader(self, world: Evaluation) -> Reader:
        root = _prepared(self._root, world)

        def text(_feature: QgsFeature) -> str | None:
            found = [t for t in _texts(root, world) if t]
            self.several += len(found) > 1
            return found[0] if found else None

        return text

    def lost(self) -> tuple[Loss, ...]:
        return (Loss("several-labels", str(self.several)),) if self.several else ()


def single_rule(settings: QgsPalLayerSettings) -> QgsRuleBasedLabeling.Rule:
    """Simple labels, as the one rule of rule-based ones."""
    root = QgsRuleBasedLabeling.Rule(None)
    root.appendChild(QgsRuleBasedLabeling.Rule(QgsPalLayerSettings(settings)))
    return root


def _prepared(rule: QgsRuleBasedLabeling.Rule, world: Evaluation) -> _Rule:
    settings = rule.settings()
    where = "" if rule.isElse() else rule.filterExpression()
    return _Rule(
        world.ready(where) if where else None,
        rule.isElse(),
        settings,
        world.ready(label_expression(settings)) if settings else None,
        [_prepared(child, world) for child in rule.children() if child.active()],
    )


def label_expression(settings: QgsPalLayerSettings) -> str:
    """What the labels show, as an expression."""
    if settings.isExpression:
        return str(settings.fieldName)
    return str(QgsExpression.quotedColumnRef(settings.fieldName))


def _texts(rule: _Rule, world: Evaluation) -> list[str]:
    if rule.test is not None and not world.of(rule.test):
        return []
    out = []
    if rule.settings is not None and rule.value is not None:
        out.append(label_text(rule.settings, world.of(rule.value)))
    under = [t for child in rule.under if not child.otherwise for t in _texts(child, world)]
    if not under:
        under = [t for child in rule.under if child.otherwise for t in _texts(child, world)]
    return out + under


_ON_MAP = frozenset(
    {"map_scale", "zoom_level", "map_extent", "map_extent_center", "map_rotation", "map_id"}
)


def follows_the_map(expressions: Sequence[str]) -> list[Loss]:
    """What an attribute cannot hold: a value that changes with the view."""
    used = {v for text in expressions if text for v in QgsExpression(text).referencedVariables()}
    return [Loss("map-variable", f"@{name}") for name in sorted(used & _ON_MAP)]
