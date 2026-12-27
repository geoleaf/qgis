# SPDX-License-Identifier: GPL-2.0-or-later
"""The profile model: JSON as JavaScript writes it, the draft, its commands and its history."""

import pytest

from geoleaf_studio.profile import commands as cmd
from geoleaf_studio.profile.compile import ProfileInvalidError, compile_profile, write_out
from geoleaf_studio.profile.descriptor import load_descriptor, read_descriptor
from geoleaf_studio.profile.draft import (
    DataAsset,
    Draft,
    DraftError,
    content,
    empty_draft,
    key_state,
)
from geoleaf_studio.profile.json_text import JsonError, parse, stringify
from geoleaf_studio.profile.paths import Kind, file_kind, identifier, is_safe_path
from geoleaf_studio.profile.pointer import MISSING, PointerError, get_at, remove_at, set_at
from geoleaf_studio.profile.session import Session, SnapshotError, from_snapshot, to_snapshot
from geoleaf_studio.profile.spec import LayerSpec, StyleSpec
from geoleaf_studio.profile.url_policy import carries_key, check_url, mask_url

UI = "config/core/ui.json"
DATA = DataAsset(
    "layers/v/data/v.geojson",
    10,
    "",
    {"count": 1, "bbox": [1, 42, 5, 49], "fields": [{"name": "nom", "values": ["a"]}]},
)


def layer(*styles: str, label: str = "Villes") -> LayerSpec:
    made = tuple(StyleSpec(s, s, {"style": {"fillColor": "#ff0000"}}) for s in styles)
    config = {"data": {"directory": "data", "file": "v.geojson"}}
    return LayerSpec("v", label, "point", made, config)


def with_layer(*styles: str) -> Draft:
    draft = cmd.put_layer(layer(*(styles or ("base",)))).apply(empty_draft("carte"))
    return cmd.put_data("v", DATA).apply(draft)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1.0, "1"),
        (-0.0, "0"),
        (0.1 + 0.2, "0.30000000000000004"),
        (1e21, "1e+21"),
        (123456789012345680000.0, "123456789012345680000"),
        (1e-6, "0.000001"),
        (1.5e-7, "1.5e-7"),
        (-12.25, "-12.25"),
        ("é\u2028\x07\ud800", '"é\u2028\\u0007\\ud800"'),
        ({"b": 1, "10": 2, "9": 3, "01": 4}, '{\n  "9": 3,\n  "10": 2,\n  "b": 1,\n  "01": 4\n}'),
        ([{}, []], "[\n  {},\n  []\n]"),
    ],
)
def test_json_is_written_as_javascript_writes_it(value: object, text: str) -> None:
    assert stringify(value) == text


def test_untrusted_json_loses_its_prototype_keys_and_oddities() -> None:
    assert parse(b'\xef\xbb\xbf{"a":{"__proto__":{"x":1},"b":9007199254740993}}') == {
        "a": {"b": 9007199254740992.0}
    }
    for text in ("NaN", "[1e999]", "[" * 5000, "{", b"\xff"):
        with pytest.raises(JsonError):
            parse(text)


def test_pointers_copy_their_path_and_refuse_a_prototype() -> None:
    root = {"a": {"b": [1, 2]}, "c": {}}
    assert set_at(root, ["a", "b", "1"], 5) == {"a": {"b": [1, 5]}, "c": {}}
    assert (
        set_at(root, ["a", "b", "7"], 5) is root and set_at(root, ["a", "b", "0", "x"], 5) is root
    )
    assert remove_at({"a": {"b": 1}, "c": {}}, ["a", "b"]) == {"c": {}}
    assert root == {"a": {"b": [1, 2]}, "c": {}} and get_at(root, ["z"]) is MISSING
    with pytest.raises(PointerError):
        cmd.set_value(UI, "/__proto__/x", 1)


@pytest.mark.parametrize(
    "path", ["../a", "/a", "a//b", "a\\b", "C:x", "nul/a", "a.", "a/com1.json", ""]
)
def test_a_path_never_leaves_the_profile(path: str) -> None:
    assert not is_safe_path(path)


def test_the_structure_is_a_closed_list() -> None:
    assert file_kind("layers/v/data/v.geojson") is Kind.DATA
    assert file_kind("profile-bundle.0123456789abcdef.json") is Kind.BUNDLE
    for path in (
        ".htaccess",
        "a.php",
        "layers/v/data/x.php.json",
        "layers/v/x/y.json",
        "icons/a.js",
    ):
        assert file_kind(path) is None, path


def test_identifiers_are_plain_distinct_and_no_device() -> None:
    assert identifier("Départements (2024)") == "departements_2024"
    assert identifier("défaut", ["defaut"]) == "defaut_2"
    assert (identifier("***"), identifier("NUL")) == ("couche", "nul_1")


def test_a_key_at_its_default_is_not_written_and_an_unknown_key_is_kept() -> None:
    ui = next(p for p in load_descriptor().params(UI) if p.default is True)
    draft = empty_draft("carte")
    base = {"_mine": [1]}
    file = draft.files[UI]
    draft = Draft("carte", {**draft.files, UI: type(file)(UI, base)})
    on = cmd.set_value(UI, ui.pointer, True).apply(draft)
    assert write_out(on, load_descriptor())[UI] == base
    off = cmd.set_value(UI, ui.pointer, False).apply(draft)
    assert write_out(off, load_descriptor())[UI] != base
    assert key_state(off.files[UI], ui.pointer).touched


def test_undo_and_redo_give_the_exact_state_back() -> None:
    session = Session.start(empty_draft("carte"))
    after = session.execute(cmd.put_layer(layer("base"))).execute(cmd.add_module("measure"))
    assert after.undo().undo().draft is session.draft and after.undo().redo().draft == after.draft
    assert after.execute(cmd.add_module("measure")) is after, "un geste sans effet ne compte pas"
    assert "config/plugins/measure.json" in after.modified() and not session.modified()


def test_a_layer_taken_again_keeps_what_the_user_set() -> None:
    path = "layers/v/v_config.json"
    draft = cmd.set_value(path, "/label", "Mes villes").apply(with_layer("base", "autre"))
    theme = {"id": "t", "label": "T", "layers": [{"id": "v", "visible": True, "style": "autre"}]}
    draft = cmd.put_themes([theme], "t").apply(draft)
    again = cmd.put_layer(layer("base", label="Villes 2")).apply(draft)
    assert content(again, path)["label"] == "Mes villes"
    assert "layers/v/styles/autre.json" not in again.files
    assert content(again, "config/core/themes.json")["themes"][0]["layers"][0]["style"] == "base"


def test_a_removed_layer_leaves_neither_file_nor_reference() -> None:
    theme = {"id": "t", "label": "T", "layers": [{"id": "v", "visible": True}]}
    draft = cmd.remove_layer("v").apply(cmd.put_themes([theme], "t").apply(with_layer()))
    files = write_out(draft, load_descriptor())
    assert not draft.assets and not [p for p in files if p.startswith("layers/")]
    assert '"v"' not in stringify(files)


def test_a_kept_draft_comes_back_whole_and_a_forged_one_is_refused() -> None:
    draft = cmd.switch_off(UI, "/ui/a").apply(cmd.set_value(UI, "/ui/b", [1]).apply(with_layer()))
    assert from_snapshot(to_snapshot(draft)) == draft
    text = to_snapshot(draft)
    for forged in (
        text.replace("layers/v/data/v.geojson", "../../v.geojson"),
        text.replace('"/ui/a"', '"/constructor"'),
        text.replace('"version": 1', '"version": 9'),
        text[:-5],
    ):
        with pytest.raises(SnapshotError):
            from_snapshot(forged)


def test_a_compiled_profile_names_its_bundle_and_an_invalid_one_stops() -> None:
    theme = {"id": "t", "label": "T", "type": "primary", "layers": [{"id": "v", "visible": True}]}
    draft = cmd.put_themes([theme], "t").apply(with_layer())
    done = compile_profile(draft, load_descriptor())
    assert done.documents["profile.json"]["bundleFile"] == done.bundle_file
    assert parse(done.bundle_text)["layerConfigs"]["v"]["label"] == "Villes"
    bad = cmd.set_value("layers/v/styles/base.json", "/label", {"enabled": True, "field": "zz"})
    with pytest.raises(ProfileInvalidError) as refused:
        compile_profile(bad.apply(draft), load_descriptor())
    assert ("field", "zz") in {(i.key, i.detail) for i in refused.value.validation.errors}


def test_a_key_added_to_the_descriptor_needs_no_code() -> None:
    extra = {
        "key": "ui.neuf",
        "type": "boolean",
        "widget": "checkbox",
        "help": "",
        "status": "used",
    }
    raw = {"format": 1, "files": {UI: [{**extra, "default": True, "unknown": 1}]}, "modules": {}}
    descriptor = read_descriptor(raw)
    assert descriptor.params(UI)[0].pointer == "/ui/neuf"
    assert descriptor.defaults(UI)("/ui/neuf") is True


def test_addresses_are_judged_and_their_keys_masked() -> None:
    signed = "https://{}:{}@a.org/x".format("someone", "word")  # made here: scanners refuse one
    assert check_url(signed).refusal == "credentials"
    assert check_url("http://a.org").refusal == "scheme" and check_url("a/b").refusal == "relative"
    keyed = "https://tiles.a.org/{z}/{x}/{y}.png?apikey=abc&lang=fr#t=1"
    assert check_url(keyed).key_names == ("apikey",) and carries_key(keyed)
    assert mask_url(keyed) == "https://tiles.a.org/{z}/{x}/{y}.png?apikey=•••&lang=fr#t=1"
    assert not carries_key("https://a.org/x?sort_key=1&page_token=2")


def test_an_unusable_identifier_is_refused() -> None:
    for wrong in ("../x", "Nul", ""):
        with pytest.raises(DraftError):
            cmd.add_module(wrong)
