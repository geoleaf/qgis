# SPDX-License-Identifier: GPL-2.0-or-later
"""Settings that GeoLeaf 4 removed: they block no profile, and none goes without a word."""

import pytest

from geoleaf_studio.profile import commands as cmd
from geoleaf_studio.profile.compile import compile_profile, validate_draft, write_out
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import Draft, empty_draft
from geoleaf_studio.profile.json_text import Json
from geoleaf_studio.profile.merge import Sides, merged_onto
from geoleaf_studio.profile.open_draft import Opened, draft_from_files
from geoleaf_studio.profile.paths import PROFILE_FILE, UI_FILE, module_path
from geoleaf_studio.profile.retired import IGNORED, REFUSED
from geoleaf_studio.profile.session import from_snapshot, to_snapshot
from geoleaf_studio.profile.validate import checker

LEGEND = module_path("legend")
SECTIONS = [{"id": "a", "label": "A", "collapsedByDefault": True}]
OLD_UI: Json = {
    "ui": {"theme": "dark", "showPanelThemeToggle": False, "dockPanel": True},
    "layerManagerConfig": {"title": "Couches", "collapsedByDefault": True, "sections": SECTIONS},
}
NEW_UI: Json = {"ui": {"theme": "dark"}, "layerManagerConfig": {"sections": SECTIONS}}


PROFILE: Json = {"id": "carte", "label": "Carte", "map": {"center": [0, 0], "zoom": 2}}


def _opened(path: str = UI_FILE, document: Json = OLD_UI) -> Draft:
    return draft_from_files("carte", {PROFILE_FILE: PROFILE, path: document}, [])


def _said(draft: Draft) -> list[tuple[str, str, str]]:
    found = validate_draft(draft, load_descriptor())
    assert not found.errors, found.errors
    return [(i.key, i.path, i.detail) for i in found.warnings if i.key.startswith("retired")]


def test_a_profile_of_geoleaf_3_goes_out_without_its_former_settings_and_they_are_named() -> None:
    draft = _opened()
    assert compile_profile(draft, load_descriptor()).documents[UI_FILE] == NEW_UI
    assert draft.files[UI_FILE].base == OLD_UI, "le brouillon garde ce qui a été lu"
    assert {(key, detail) for key, _, detail in _said(draft)} == {
        ("retired", "ui.dockPanel"),
        ("retired", "ui.showPanelThemeToggle"),
        ("retired", "layerManagerConfig.title"),
        ("retired", "layerManagerConfig.collapsedByDefault"),
    }


def test_a_draft_kept_in_a_project_by_a_former_version_goes_out() -> None:
    draft = cmd.set_value(UI_FILE, "/layerManagerConfig/title", "Mes couches").apply(
        empty_draft("carte")
    )
    kept = from_snapshot(to_snapshot(draft))
    assert _said(kept) == [("retired", UI_FILE, "layerManagerConfig.title")]
    assert "title" not in write_out(kept, load_descriptor())[UI_FILE].get("layerManagerConfig", {})


def test_a_module_setting_no_longer_read_is_kept_and_named() -> None:
    draft = _opened(LEGEND, {"enabled": True, "title": "Légende"})
    assert write_out(draft, load_descriptor())[LEGEND]["title"] == "Légende"
    assert _said(draft) == [("retired-ignored", LEGEND, "title")]


def test_a_profile_without_them_is_written_as_it_is() -> None:
    draft = _opened(UI_FILE, NEW_UI)
    assert write_out(draft, load_descriptor())[UI_FILE] is draft.files[UI_FILE].base
    assert _said(empty_draft("carte")) == []


def test_a_former_setting_found_in_a_profile_written_here_does_not_come_back() -> None:
    draft = empty_draft("carte")
    held = write_out(draft, load_descriptor())
    there = {**held, UI_FILE: {"layerManagerConfig": {"title": "Couches"}}}
    merged = merged_onto(draft, Opened("carte", there, (), (), "/x"), Sides(held, held))
    assert not any("/layerManagerConfig/title" in c.keys for c in merged.kept)
    assert _said(merged.draft) == []


@pytest.mark.parametrize("odd", [[], "x", None, {"ui": [], "layerManagerConfig": "x"}])
def test_an_odd_file_raises_nothing(odd: object) -> None:
    document = odd if isinstance(odd, dict) else {"ui": odd}
    draft = _opened(UI_FILE, document)
    assert write_out(draft, load_descriptor())[UI_FILE] == document


def test_the_lists_follow_the_contract() -> None:
    """A setting GeoLeaf takes back, or describes again, must leave the lists."""
    judge = checker("ui")
    assert judge is not None
    refused = {f.pointer for f in judge.check(OLD_UI)}
    assert refused == set(REFUSED[UI_FILE])
    known = {(m, p.pointer) for m, held in load_descriptor().modules.items() for p in held.params}
    assert not known & {(m, p) for m, pointers in IGNORED.items() for p in pointers}
    assert IGNORED.keys() <= load_descriptor().modules.keys()
