# SPDX-License-Identifier: GPL-2.0-or-later
"""Attributes QGIS works out for each feature when the data goes out: its class, its label.

GeoLeaf reads attributes, not expressions. So QGIS says which class draws a feature and what its
label shows, with its own engine, and the profile only holds the answer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from qgis.core import (
    QgsExpression,
    QgsFeature,
    QgsPalLayerSettings,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsStringUtils,
)
from qgis.PyQt.QtCore import QLocale

from ..profile.spec import Loss
from .evaluation import Evaluation, picked, prepared, text_of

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
        rules = prepared(
            self._renderer.rootRule(), world, lambda rule: self._ranks.get(rule.ruleKey())
        )

        def rank(_feature: QgsFeature) -> int | None:
            _, found = picked(rules, world)
            self.several += len(found) > 1
            return max(found, default=None)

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


IsDrawn = Callable[[QgsPalLayerSettings], bool]


class LabelText(Computed):
    """The label of a feature; the first one when several rules give it one."""

    whole = False

    def __init__(self, slot: Slot, root: QgsRuleBasedLabeling.Rule, drawn: IsDrawn) -> None:
        super().__init__(slot)
        self._root = root.clone()
        self._drawn = drawn

    def reader(self, world: Evaluation) -> Reader:
        def gives(rule: QgsRuleBasedLabeling.Rule) -> Any:
            held = rule.settings()
            return None if held is None else (held, world.ready(label_expression(held)))

        root = prepared(self._root, world, gives)

        def text(_feature: QgsFeature) -> str | None:
            _, rules = picked(root, world)
            shown = [(held, value) for held, value in rules if self._drawn(held)]
            found = [t for held, value in shown if (t := label_text(held, world.of(value)))]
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


def label_expression(settings: QgsPalLayerSettings) -> str:
    """What the labels show, as an expression."""
    if settings.isExpression:
        return str(settings.fieldName)
    return str(QgsExpression.quotedColumnRef(settings.fieldName))


def follows(name: str) -> bool:
    """Whether a variable belongs to the map being drawn."""
    return name.startswith("map_") or name in ("zoom_level", "animation_time")


def follows_the_map(expressions: Sequence[str]) -> list[Loss]:
    """What an attribute cannot hold: a value that changes with the view."""
    used = {v for text in expressions if text for v in QgsExpression(text).referencedVariables()}
    return [Loss("map-variable", f"@{name}") for name in sorted(used) if follows(name)]
