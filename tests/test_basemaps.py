# SPDX-License-Identifier: GPL-2.0-or-later
"""Basemaps and served images in the draft, without QGIS."""

import json

import pytest

from geoleaf_studio.profile.build import ProjectSpec, Section, put_project
from geoleaf_studio.profile.commands import put_layer, put_link, remove_layer, set_value
from geoleaf_studio.profile.compile import validate_draft
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import Draft, content, empty_draft
from geoleaf_studio.profile.json_text import Json
from geoleaf_studio.profile.paths import BASEMAPS_FILE, UI_FILE, layer_config_path
from geoleaf_studio.profile.session import SnapshotError, from_snapshot, to_snapshot
from geoleaf_studio.profile.spec import BASEMAP, GEOJSON, IMAGE, LayerLink, LayerSpec, StyleLink


def _entry(name: str) -> Json:
    url = f"https://tuiles.example.org/{name}/{{z}}/{{x}}/{{y}}.png"
    return {"id": name, "label": name, "type": "tile", "url": url, "attribution": "©"}


def _held(draft: Draft) -> Json:
    return dict(content(draft, BASEMAPS_FILE)["basemaps"])


def test_the_first_basemap_of_the_project_is_the_default_one() -> None:
    draft = put_project(ProjectSpec(basemaps=(_entry("a"), _entry("b")))).apply(empty_draft("c"))
    assert {k: v.get("defaultBasemap") for k, v in _held(draft).items()} == {"a": True, "b": None}
    again = put_project(ProjectSpec(basemaps=(_entry("b"), _entry("a")))).apply(draft)
    assert _held(again)["b"]["defaultBasemap"], "l'ordre du projet a changé"
    assert not _held(again)["a"].get("defaultBasemap")
    assert not validate_draft(again, load_descriptor()).errors


def test_the_basemaps_the_user_edited_stay_theirs() -> None:
    mine = {"a": {**_entry("a"), "label": "Le mien", "defaultBasemap": True}}
    draft = set_value(BASEMAPS_FILE, "/basemaps", mine).apply(empty_draft("c"))
    held = _held(put_project(ProjectSpec(basemaps=(_entry("a"), _entry("b")))).apply(draft))
    assert held["a"]["label"] == "Le mien" and not held["b"].get("defaultBasemap")


def test_a_basemap_leaves_with_its_layer() -> None:
    draft = put_link("a", LayerLink("src", (), format=BASEMAP)).apply(empty_draft("c"))
    draft = put_project(ProjectSpec(basemaps=(_entry("a"),))).apply(draft)
    gone = remove_layer("a").apply(draft)
    assert not gone.links and "a" not in _held(gone)


def test_an_image_has_neither_style_nor_geometry() -> None:
    raster = {"kind": "xyz", "url": "https://a.example.org/{z}/{x}/{y}.png"}
    spec = LayerSpec("i", "Image", "", (), {"data": {"raster": raster, "attribution": "©"}}, 3)
    link = LayerLink("src", (), format=IMAGE)
    draft = put_layer(spec, link).apply(empty_draft("c"))
    config = content(draft, layer_config_path("i"))
    assert not {"geometry", "styles", "geometryType"} & config.keys()
    assert not validate_draft(draft, load_descriptor()).errors
    assert from_snapshot(to_snapshot(draft)).links == {"i": link}


@pytest.mark.parametrize(("form", "styles"), [(IMAGE, [["s", "s"]]), (GEOJSON, []), ("x", [])])
def test_a_link_that_does_not_hold_together_is_refused(form: str, styles: list[list[str]]) -> None:
    link = LayerLink("src", (StyleLink("s", "s"),))
    draft = Draft("c", empty_draft("c").files, links={"i": link})
    raw = json.loads(to_snapshot(draft))
    raw["links"]["i"] |= {"format": form, "styles": styles}
    with pytest.raises(SnapshotError):
        from_snapshot(json.dumps(raw))


def _listed(draft: Draft) -> list[str]:
    manager = content(draft, UI_FILE).get("layerManagerConfig", {})
    return [s["id"] for s in manager.get("sections", [])]


def test_the_basemap_is_chosen_in_the_layer_list_and_not_over_the_map() -> None:
    """GeoLeaf adds the choice to a list of sections only when the list names it."""
    spec = ProjectSpec(language="fr", sections=(Section("g", "Groupe"),), basemaps=(_entry("a"),))
    draft = put_project(spec).apply(empty_draft("c"))
    ui = content(draft, UI_FILE)
    assert ui["ui"] == {"language": "fr", "showBaseLayerControls": False}
    assert ui["layerManagerConfig"]["sections"][1:] == [
        {"id": "basemap", "label": "Fond de carte", "order": 2, "collapsedByDefault": True}
    ]
    assert validate_draft(draft, load_descriptor()).issues == ()
    assert put_project(spec).apply(draft) == draft, "relire QGIS ne la double pas"
    alone = put_project(ProjectSpec(basemaps=(_entry("a"),))).apply(empty_draft("c"))
    assert _listed(alone) == ["basemap"]
    none = put_project(ProjectSpec(sections=(Section("g", "Groupe"),))).apply(empty_draft("c"))
    assert _listed(none) == ["g"], "rien à choisir"


def test_a_list_the_user_edited_gains_the_basemap_once() -> None:
    held = put_project(ProjectSpec(sections=(Section("g", "Groupe"),))).apply(empty_draft("c"))
    mine = [{"id": "g", "label": "À moi"}]
    held = set_value(UI_FILE, "/layerManagerConfig/sections", mine).apply(held)
    spec = ProjectSpec(sections=(Section("g", "Groupe"),), basemaps=(_entry("a"),))
    after = put_project(spec).apply(held)
    assert _listed(after) == ["g", "basemap"]
    assert content(after, UI_FILE)["layerManagerConfig"]["sections"][0]["label"] == "À moi"
    without = set_value(UI_FILE, "/layerManagerConfig/sections", mine).apply(after)
    assert _listed(put_project(spec).apply(without)) == ["g"], "un retrait de l'utilisateur tient"
