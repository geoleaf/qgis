# SPDX-License-Identifier: GPL-2.0-or-later
"""The icons of a profile: the sprite, the taxonomy that points to it, and what they leave alone."""

import xml.etree.ElementTree as ET
from dataclasses import replace

from geoleaf_studio.profile.commands import set_value
from geoleaf_studio.profile.draft import content, empty_draft
from geoleaf_studio.profile.icons import SPRITE, is_ours, put_icons, sprite_of
from geoleaf_studio.profile.spec import Drawing, Icon, IconSet, LayerSpec

TAXONOMY = "config/plugins/taxonomy.json"
SMALL = Icon("1", "Petit", Drawing(12, (("M0 0L12 0L12 12Z", "#ff0000"),)))
LARGE = Icon("2", "", Drawing(24, (("M0 0L24 0L24 24Z", "#00ff0080"),)))
LAYER = LayerSpec("v", "Villes", "point", (), {}, icons=IconSet("gl_class_base", (SMALL, LARGE)))
PLAIN = replace(LAYER, id="w", icons=None)


def test_each_class_has_its_drawing_centred_in_one_common_square() -> None:
    root = ET.fromstring(sprite_of([LAYER, PLAIN]))  # noqa: S314 — written just above
    small, large = list(root)
    assert [small.get("id"), large.get("id")] == ["qgis-v-1", "qgis-v-2"]
    assert small.get("viewBox") == large.get("viewBox") == "0 0 24 24"
    assert small[0].get("d") == "M6 6L18 6L18 18Z"
    assert large[0].get("d") == "M0 0L24 0L24 24Z"
    assert sprite_of([PLAIN]) == ""


def test_the_taxonomy_names_the_icon_of_each_value() -> None:
    draft = put_icons([LAYER, PLAIN]).apply(empty_draft("carte"))
    held = content(draft, TAXONOMY)
    assert held["icons"] == {
        "spriteUrl": f"../profiles/carte/{SPRITE}",
        "symbolPrefix": "qgis-",
        "iconSize": 1,
    }
    assert held["taxonomies"]["v"]["categoryField"] == "gl_class_base"
    assert held["taxonomies"]["v"]["categories"] == {
        "1": {"svgId": "v-1", "marker": False, "label": "Petit"},
        "2": {"svgId": "v-2", "marker": False},
    }
    assert held["layers"] == {"v": {"use": "v"}}
    assert SPRITE in draft.assets


def test_the_icons_leave_with_their_layer_and_nothing_changes_twice() -> None:
    empty = empty_draft("carte")
    draft = put_icons([LAYER]).apply(empty)
    assert put_icons([LAYER]).apply(draft).files == draft.files
    bare = put_icons([PLAIN]).apply(draft)
    assert TAXONOMY not in bare.files and SPRITE not in bare.assets
    assert put_icons([PLAIN]).apply(empty) is empty


def test_a_taxonomy_the_user_brought_is_left_alone() -> None:
    draft = put_icons([LAYER]).apply(empty_draft("carte"))
    file = draft.files[TAXONOMY]
    theirs = {**file.base, "icons": {"spriteUrl": "../sprites/perso.svg"}}
    draft = replace(draft, files={**draft.files, TAXONOMY: replace(file, base=theirs)})
    assert not is_ours(draft)
    assert put_icons([LAYER]).apply(draft) is draft


def test_a_setting_of_the_user_outlives_new_icons() -> None:
    draft = put_icons([LAYER]).apply(empty_draft("carte"))
    draft = set_value(TAXONOMY, "/icons/iconSize", 2).apply(draft)
    smaller = replace(LAYER, icons=IconSet("gl_class_base", (SMALL,)))
    held = content(put_icons([smaller]).apply(draft), TAXONOMY)
    assert held["icons"]["iconSize"] == 2
    assert list(held["taxonomies"]["v"]["categories"]) == ["1"]
