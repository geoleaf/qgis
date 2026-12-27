# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path

import pytest

from geoleaf_studio.profile.schema import Checker, UnknownKeywordError, same

SCHEMAS = Path("geoleaf_studio/contract/schemas")


def refused(schema: dict, value: object) -> list[str]:
    return [f.keyword for f in Checker(schema).check(value)]


def test_every_embedded_schema_is_understood() -> None:
    names = [p for p in SCHEMAS.glob("*.schema.json")]
    assert len(names) >= 9
    for path in names:
        Checker(json.loads(path.read_text(encoding="utf-8")))


def test_an_unknown_keyword_raises_even_deep_down() -> None:
    with pytest.raises(UnknownKeywordError):
        Checker({"properties": {"a": {"items": [{"multipleOf": 2}]}}})


def test_json_equality_tells_true_from_one() -> None:
    assert not same(True, 1) and not same([0], [False]) and same(1, 1.0)
    assert refused({"enum": [1]}, True) == ["enum"]


@pytest.mark.parametrize(
    ("schema", "good", "bad"),
    [
        ({"type": "integer"}, 2.0, True),
        ({"pattern": "^a$"}, "a", "a\n"),
        ({"items": [{"type": "string"}]}, ["a", 3], [3]),
        ({"if": {"required": ["a"]}, "then": {"required": ["b"]}}, {"c": 1}, {"a": 1}),
        ({"additionalProperties": False, "patternProperties": {"^_": {}}}, {"_x": 1}, {"x": 1}),
        ({"oneOf": [{"type": "number"}, {"minimum": 5}]}, 3, 6),
    ],
)
def test_keywords(schema: dict, good: object, bad: object) -> None:
    assert refused(schema, good) == []
    assert refused(schema, bad)
