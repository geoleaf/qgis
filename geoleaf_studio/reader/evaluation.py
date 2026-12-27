# SPDX-License-Identifier: GPL-2.0-or-later
"""Expressions and rules of QGIS asked feature by feature, away from the project."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from qgis.core import (
    QgsExpression,
    QgsExpressionContext,
    QgsFeature,
    QgsFields,
    QgsRenderContext,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsVariantUtils,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QLocale, Qt, QTime

_PLAIN, _SHORTEST = QLocale.c(), -128  # `QLocale::FloatingPointShortest`
_ISO = Qt.DateFormat.ISODateWithMs


def is_nothing(value: Any) -> bool:
    return value is None or bool(QgsVariantUtils.isNull(value))


def text_of(value: Any) -> str:
    """A value as QGIS turns it into text; nothing for a null, a list or a geometry."""
    if is_nothing(value):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(_PLAIN.toString(value, "g", _SHORTEST))
    if isinstance(value, QDate | QDateTime | QTime):
        return str(value.toString(_ISO))
    return str(value) if isinstance(value, str | int) else ""


def is_true(value: Any) -> bool:
    """What a filter lets through, as Qt reads a value."""
    if isinstance(value, str):
        return value.lower() not in ("", "0", "false")
    return isinstance(value, bool | int | float) and bool(value)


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


type Rule = QgsRuleBasedRenderer.Rule | QgsRuleBasedLabeling.Rule


@dataclass
class RuleNode:
    """A rule ready to be asked. `gives` is what it has for a feature, `None` when nothing."""

    test: QgsExpression | None
    otherwise: bool
    active: bool
    gives: Any
    under: list[RuleNode]


def prepared(rule: Rule, world: Evaluation, gives: Callable[[Rule], Any]) -> RuleNode:
    where = "" if rule.isElse() else rule.filterExpression()
    return RuleNode(
        world.ready(where) if where else None,
        rule.isElse(),
        rule.active(),
        gives(rule),
        [prepared(child, world, gives) for child in rule.children()],
    )


def picked(node: RuleNode, world: Evaluation) -> tuple[bool, list[Any]]:
    """What the rules give the feature, in their order, and whether one took it.

    As in QGIS: a rule switched off gives nothing yet takes the feature, so that the ELSE rules
    beside it do not; and all the ELSE rules of a level have their say."""
    if node.test is not None and not is_true(world.of(node.test)):
        return False, []
    if not node.active:
        return True, []
    own = [] if node.gives is None else [node.gives]
    taken = False
    found: list[Any] = []
    for otherwise in (False, True):
        if otherwise and taken:
            break
        for child in node.under:
            if child.otherwise == otherwise:
                took, more = picked(child, world)
                taken = taken or took
                found += more
    return bool(own) or taken, own + found
