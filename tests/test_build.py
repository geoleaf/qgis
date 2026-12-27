# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path

from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.profile.build import (
    ProjectSpec,
    Section,
    ThemeSpec,
    first_draft,
    put_project,
)
from geoleaf_studio.profile.commands import remove_module, set_value
from geoleaf_studio.profile.compile import Compiled, compile_profile, validate_draft
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import content, empty_draft
from geoleaf_studio.profile.json_text import parse_object
from geoleaf_studio.profile.paths import PROFILE_FILE, THEMES_FILE, UI_FILE, module_path
from geoleaf_studio.profile.spec import LayerSpec, StyleSpec


def profile() -> Compiled:
    style = StyleSpec("base", "Base", {"style": {"fillColor": "#ff0000"}})
    layer = LayerSpec("v", "Villes", "point", (style,), {})
    draft = first_draft("Carte été", (1.0, 42.0, 5.0, 49.0), [layer])
    assert validate_draft(draft, load_descriptor()).issues == ()
    return compile_profile(draft, load_descriptor())


def test_a_first_profile_has_its_name_its_extent_and_its_theme(tmp_path: Path) -> None:
    write_documents(tmp_path, profile())
    root = parse_object((tmp_path / "profile.json").read_bytes())
    assert (root["id"], root["label"]) == ("carte_ete", "Carte été")
    assert root["map"] == {"bounds": [[42, 1], [49, 5]]}
    bundle = parse_object((tmp_path / root["bundleFile"]).read_bytes())
    assert bundle["themes"]["themes"][0]["layers"][0]["style"] == "base"


def test_the_settings_of_the_user_outlive_a_new_reading() -> None:
    """A list the user has edited is theirs; until then QGIS has the last word."""
    themes = (ThemeSpec("projet", "Carte", (("a", True, "s"),)), ThemeSpec("nuit", "Nuit", ()))
    held = put_project(ProjectSpec(themes=themes, sections=(Section("g", "Groupe"),))).apply(
        empty_draft("carte")
    )
    assert [t["id"] for t in content(held, THEMES_FILE)["themes"]] == ["projet", "nuit"]
    assert content(held, UI_FILE)["layerManagerConfig"]["sections"][0]["label"] == "Groupe"
    bar = module_path("theme-selector")
    assert content(held, bar) == {"enabled": True}, "GeoLeaf n'offre les thèmes que si on le dit"
    without = put_project(ProjectSpec(themes=themes)).apply(
        remove_module("theme-selector").apply(held)
    )
    assert bar not in without.files, "un retrait de l'utilisateur tient"
    fewer = put_project(ProjectSpec(themes=themes[:1])).apply(held)
    assert content(fewer, bar) == {"enabled": False}
    assert [t["id"] for t in content(fewer, THEMES_FILE)["themes"]] == ["projet"]
    mine = [{"id": "moi", "type": "primary", "layers": []}]
    held = set_value(THEMES_FILE, "/themes", mine).apply(held)
    after = content(put_project(ProjectSpec(themes=themes)).apply(held), THEMES_FILE)["themes"]
    assert [t["id"] for t in after] == ["moi"]
    assert after[0]["layers"] == [{"id": "a", "visible": True, "style": "s"}], "couche neuve vue"


def test_a_text_erased_in_qgis_leaves_the_profile() -> None:
    held = put_project(ProjectSpec(description="Ancien")).apply(empty_draft("carte"))
    assert content(held, PROFILE_FILE)["description"] == "Ancien"
    same = put_project(ProjectSpec(bounds=(0, 0, 1, 1))).apply(held)
    assert content(same, PROFILE_FILE)["description"] == "Ancien", "QGIS n'en dit rien ici"
    assert "description" not in content(
        put_project(ProjectSpec(description="")).apply(held), PROFILE_FILE
    )


def test_an_extent_goes_out_without_the_noise_of_floats() -> None:
    held = put_project(ProjectSpec(bounds=(-54.699999999999996, 2.0000000000000004, 1, 5)))
    corners = content(held.apply(empty_draft("carte")), PROFILE_FILE)["map"]["bounds"]
    assert corners == [[2.0, -54.7], [5, 1]]
