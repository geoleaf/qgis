# SPDX-License-Identifier: GPL-2.0-or-later
"""Every key of the descriptor has a field, or a reason for having none."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import replace

import pytest

from geoleaf_studio.profile.descriptor import Descriptor, Param, load_descriptor, read_descriptor
from geoleaf_studio.profile.draft import DraftFile
from geoleaf_studio.profile.forms import (
    Filter,
    Role,
    elements,
    first_value,
    inner_key,
    is_scale,
    matches,
    names_for,
    number,
    role_of,
    title_of,
    top_level,
    widget_for,
    with_blocks,
)
from geoleaf_studio.profile.paths import module_path
from geoleaf_studio.profile.pointer import MISSING

CONFIG = "layers/v/v_config.json"
STYLE = "layers/v/styles/s.json"
FIELDS = {"text", "url", "color", "number", "checkbox", "dropdown", "tags", "json", "collection"}


def files(held: Descriptor) -> Iterator[tuple[str, tuple[Param, ...]]]:
    for name, params in held.files.items():
        yield name.replace("<id>", "v").replace("<style>", "s"), params
    for name, module in held.modules.items():
        yield module_path(name), module.params


def drawn(params: tuple[Param, ...], level: list[Param]) -> Iterator[Param]:
    for param in level:
        yield param
        if param.widget == "collection":
            yield from drawn(params, elements(param, params))


def test_every_key_is_drawn_or_stands_for_the_keys_under_it() -> None:
    held = load_descriptor()
    for path, params in files(held):
        assert held.params(path) == params, path
        shown = with_blocks(params)
        seen = [p.key for p in drawn(shown, top_level(shown))]
        assert [k for k, n in Counter(seen).items() if n > 1] == [], path
        for param in params:
            above = any(k.startswith((f"{param.key}.", f"{param.key}[]")) for k in seen)
            assert param.key in seen or above, f"{path}: {param.key}"
            assert param.widget in FIELDS, f"{path}: {param.key} demande {param.widget}"


def test_what_has_no_field_has_its_reason() -> None:
    """The list is short, and written here: a key that joins it is a decision."""
    without: dict[Role, set[str]] = {}
    for path, params in files(load_descriptor()):
        for param in top_level(params):
            role = role_of(param, DraftFile(path, {}), params)
            if role is not Role.EDIT:
                without.setdefault(role, set()).add(param.key)
    assert without[Role.NAMED] == {"id", "label"}
    assert without[Role.WRITTEN] >= {"id", "bundleFile", "Files.modules", "styles.available"}
    assert all(
        k.startswith(("Files.", "styles.")) or k in {"id", "bundleFile"}
        for k in without[Role.WRITTEN]
    )
    assert all(
        k.startswith(("data.", "inlineData.")) or k == "plugin" for k in without[Role.SOURCE]
    )
    assert all(k.startswith("data.raster.") for k in without[Role.UNFIT])
    assert not {"data.attribution", "data.licence"} & without[Role.SOURCE]
    assert Role.BARRED not in without


def test_a_key_added_to_the_descriptor_shows_without_code() -> None:
    raw = {
        "format": 1,
        "files": {
            "config/core/ui.json": [
                {
                    "key": "neuve.cle",
                    "type": "number",
                    "widget": "number",
                    "help": "",
                    "status": "used",
                }
            ]
        },
        "modules": {},
    }
    assert [p.key for p in top_level(read_descriptor(raw).params("config/core/ui.json"))] == [
        "neuve.cle"
    ]


def test_a_style_bars_what_its_content_excludes() -> None:
    params = load_descriptor().params(STYLE)
    held = {p.key: p for p in top_level(params)}
    ruled = DraftFile(STYLE, {"styleRules": [{}], "label": "Nom"})
    assert role_of(held["classes.field"], ruled, params) is Role.BARRED
    assert role_of(held["label.field"], ruled, params) is Role.BARRED
    assert role_of(held["styleRules"], ruled, params) is Role.EDIT
    classed = DraftFile(STYLE, {"classes": {"field": "a"}})
    assert role_of(held["styleRules"], classed, params) is Role.BARRED


def test_a_value_of_another_kind_falls_back_to_json() -> None:
    params = {p.key: p for p in load_descriptor().params(STYLE)}
    assert widget_for(params["style.color"], "#fff") == "color"
    assert widget_for(params["style.weight"], ["get", "x"]) == "json"
    assert widget_for(params["style.weight"], True) == "json"
    assert widget_for(params["styleRules"], [{}]) == "collection"
    assert widget_for(params["styleRules"], [1]) == "json"
    assert widget_for(params["style.lineCap"], "zut") == "json"
    assert widget_for(params["style.weight"], MISSING) == "number"
    assert widget_for(params["scaleConfig.maxScale"], None) == "number"
    assert is_scale(params["scaleConfig.maxScale"]) and not is_scale(params["style.weight"])


@pytest.mark.parametrize(
    "path, params", list(files(load_descriptor())), ids=lambda v: v if isinstance(v, str) else ""
)
def test_a_key_switched_on_starts_with_a_value_its_field_shows(
    path: str, params: tuple[Param, ...]
) -> None:
    for param in drawn(params, top_level(params)):
        if param.widget != "json":
            assert widget_for(param, first_value(param)) == param.widget, f"{path}: {param.key}"


def test_the_filters() -> None:
    plain = Param("map.zoom", "number", "number", "Échelle de départ", "used")
    assert matches(plain, False, Filter("echelle MAP")) and not matches(
        plain, False, Filter("rien")
    )
    assert not matches(plain, False, Filter(modified=True)) and matches(
        plain, True, Filter(modified=True)
    )
    old = replace(plain, status="legacy")
    assert not matches(old, False, Filter()) and matches(old, False, Filter(deprecated=True))
    assert matches(old, True, Filter()), "une clé réglée ne se cache pas"
    rare = replace(plain, advanced=True)
    assert not matches(rare, False, Filter()) and matches(rare, False, Filter(advanced=True))


def test_numbers_names_and_titles() -> None:
    bound = Param("a", "number", "number", "", "used", min=0, max=1)
    assert (number("0,5", bound), number("1.0", bound)) == (0.5, 1)
    assert isinstance(number("1.0", bound), int)
    assert [number(t, bound) for t in ("2", "-1", "x", "", "nan", "inf")] == [None] * 6
    assert names_for("attributes.titleField", ["nom", "a.b"]) == ["properties.nom"]
    assert names_for("label.field", ["nom", "a.b"]) == ["nom", "a.b"]
    assert names_for("label.color", ["nom"]) is None
    assert title_of({"legend": {"label": "Rang 1"}}, "x") == "Rang 1" and title_of({}, "x") == "x"
    params = load_descriptor().params(CONFIG)
    fields = next(p for p in params if p.key == "attributes.fields")
    assert "label" in {inner_key(fields, p) for p in elements(fields, params)}


def test_the_style_of_a_rule_has_the_fields_of_a_style() -> None:
    params = with_blocks(load_descriptor().params(STYLE))
    rules = next(p for p in params if p.key == "styleRules")
    inside = {inner_key(rules, p): p for p in elements(rules, params)}
    assert inside["style.fillColor"].widget == "color" and "style" not in inside
    own = {p.key for p in top_level(params) if p.key.startswith("style.")}
    assert own <= inside.keys()
    assert inside["style.fillColor"].default is MISSING
