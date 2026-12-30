# SPDX-License-Identifier: GPL-2.0-or-later
"""The menu made here: the one GeoLeaf would show, then the user's."""

import re
from pathlib import Path

import pytest

from geoleaf_studio.profile.commands import add_file, remove_file
from geoleaf_studio.profile.compile import validate_draft
from geoleaf_studio.profile.descriptor import Param, load_descriptor
from geoleaf_studio.profile.draft import DraftError, content, empty_draft
from geoleaf_studio.profile.forms import elements, first_element, inner_key, with_blocks
from geoleaf_studio.profile.menu import menu_functions, start_menu
from geoleaf_studio.profile.paths import MENU_FILE

PLUGIN = Path(__file__).resolve().parent.parent / "geoleaf_studio"


def _params() -> tuple[Param, ...]:
    return with_blocks(load_descriptor().params(MENU_FILE))


def _param(key: str) -> Param:
    return next(p for p in _params() if p.key == key)


def test_the_first_menu_is_valid_and_places_every_function_once() -> None:
    menu = start_menu()
    areas = [t["items"] for t in menu["tabs"]] + [menu[a] for a in ("main", "bottom", "settings")]
    placed = [item["function"] for items in areas for item in items]
    assert sorted(placed) == sorted(f.id for f in menu_functions())
    assert [t["id"] for t in menu["tabs"]] == ["explore", "analyze", "edit", "share"]
    held = add_file(MENU_FILE, menu).apply(empty_draft("x"))
    issues = validate_draft(held, load_descriptor()).issues
    assert [i for i in issues if i.path == MENU_FILE] == []


def test_a_menu_goes_away_and_only_a_file_of_the_core_does() -> None:
    held = add_file(MENU_FILE, start_menu()).apply(empty_draft("x"))
    assert content(held, MENU_FILE)["defaultTab"] == "explore"
    without = remove_file(MENU_FILE).apply(held)
    assert MENU_FILE not in without.files
    assert remove_file(MENU_FILE).apply(without) is without
    with pytest.raises(DraftError):
        remove_file("profile.json")


@pytest.mark.parametrize("area", ["bottom", "settings"])
def test_the_entries_of_every_area_have_their_fields(area: str) -> None:
    """The descriptor describes those of the tabs only."""
    held = _param(area)
    keys = {inner_key(held, p) for p in elements(held, _params())}
    assert keys == {"function", "label", "icon", "separator"}


def test_a_new_element_holds_what_the_menu_requires() -> None:
    assert first_element(_param("bottom"), _params()) == {"function": ""}
    assert first_element(_param("tabs"), _params()) == {"items": []}
    sections = load_descriptor().params("config/core/ui.json")
    held = next(p for p in sections if p.key == "layerManagerConfig.sections")
    assert first_element(held, sections) == {}


def test_every_function_has_its_name_in_the_window() -> None:
    words = (PLUGIN / "ui" / "menu.py").read_text("utf-8")
    named = dict(re.findall(r'^            "([a-z.-]+)": self\.tr\("(.*?)"\)', words, re.MULTILINE))
    assert named == {f.id: f.name for f in menu_functions()}
