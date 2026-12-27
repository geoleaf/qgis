# SPDX-License-Identifier: GPL-2.0-or-later
"""Basemaps and served images in the draft, without QGIS."""

import json

import pytest

from geoleaf_studio.profile.build import ProjectSpec, put_project
from geoleaf_studio.profile.commands import put_basemap_link, put_layer, remove_layer, set_value
from geoleaf_studio.profile.compile import validate_draft
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import Draft, content, empty_draft
from geoleaf_studio.profile.json_text import Json
from geoleaf_studio.profile.paths import BASEMAPS_FILE, layer_config_path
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
    draft = put_basemap_link("a", LayerLink("src", (), format=BASEMAP)).apply(empty_draft("c"))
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
