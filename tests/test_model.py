# SPDX-License-Identifier: GPL-2.0-or-later
"""The profile model: JSON as JavaScript writes it, the draft, its commands and its history."""

import pytest

from geoleaf_studio.profile import commands as cmd
from geoleaf_studio.profile.checks import (
    check_addresses,
    check_layer,
    check_menu,
    check_names,
)
from geoleaf_studio.profile.compile import ProfileInvalidError, compile_profile, write_out
from geoleaf_studio.profile.descriptor import load_descriptor, read_descriptor
from geoleaf_studio.profile.draft import (
    DataAsset,
    Draft,
    DraftError,
    DraftFile,
    content,
    empty_draft,
    key_state,
    materialize,
    without_key,
)
from geoleaf_studio.profile.inspect_data import field_names, summarize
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


def test_a_password_is_refused_and_never_shown() -> None:
    word = "Secret" + "123"
    for scheme in ("http", "https"):
        found = check_addresses({"p": {"u": f"{scheme}://bob:{word}@srv.org/wfs?key=abc"}})
        assert [i.key for i in found] == ["credentials"] and found[0].severity.value == "error"
        assert word not in found[0].detail and "bob" not in found[0].detail
        assert "abc" not in found[0].detail


def test_an_odd_address_neither_crashes_nor_hides_its_key() -> None:
    for odd in ("https://ex\u2100mple.org/x", "https://[x@host/a"):
        assert check_url(odd).refusal and not carries_key(odd)
        check_addresses({"p": {"u": odd}})
    for host in ("/tiles.org/x", "[2001:db8::1]/x", "tiles.org\\x", "a%2eb.org/x"):
        assert carries_key(f"https://{host}?apikey=abc"), host


def test_removed_entries_go_in_the_order_they_were_removed() -> None:
    file = DraftFile(UI, {"l": ["a", "b", "c"]})
    assert materialize(without_key(without_key(file, "/l/0"), "/l/1")) == {"l": ["b"]}


def test_a_name_of_javascript_never_loses_a_layer() -> None:
    assert (identifier("Prototype"), identifier("Constructor")) == ("prototype_1", "constructor_1")
    paths = ("layers/prototype/prototype_config.json", "layers/v/styles/constructor.json")
    assert [i.detail for i in check_names({p: {} for p in paths})] == ["prototype", "constructor"]


def test_a_damaged_snapshot_is_refused_whole() -> None:
    good = parse(to_snapshot(with_layer()))
    first, asset = good["files"][0], good["assets"][0]
    for change in (
        {"files": [{**first, "overrides": {"/a": 1}}]},
        {"files": [{**first, "removed": "/a"}]},
        {"files": [{**first, "base": []}]},
        {"files": [{**first, "overrides": [["/a" * 1500, 1]]}]},
        {"files": [first, first]},
        {"files": None},
        {"assets": [{**asset, "size": -5}]},
        {"assets": [{**asset, "path": "profile.json"}]},
        {"id": 5},
        {"version": True},
    ):
        with pytest.raises(SnapshotError):
            from_snapshot(stringify({**good, **change}))


def test_a_forged_summary_or_index_raises_nothing() -> None:
    for fields in ([1], [{"x": 1}], [{"name": []}]):
        assert field_names({"count": 1, "fields": fields}) == set()
    assert get_at([1], ["9" * 5000]) is MISSING


def test_a_deep_document_survives_its_own_snapshot() -> None:
    deep = parse('{"a":' * 199 + "1" + "}" * 199)
    draft = empty_draft("carte")
    draft = Draft("carte", {**draft.files, UI: DraftFile(UI, deep)})
    assert from_snapshot(to_snapshot(draft)) == draft


def test_a_value_set_whole_replaces_what_was_set_inside_and_can_lose_a_key() -> None:
    theme = {"id": "t", "label": "A", "layers": []}
    path = "config/core/themes.json"
    draft = cmd.put_themes([theme], "t").apply(empty_draft("carte"))
    renamed = cmd.set_value(path, "/themes/0/label", "B").apply(draft)
    again = cmd.put_themes([theme], "t").apply(renamed)
    assert content(again, path)["themes"][0]["label"] == "A"
    bare = cmd.switch_off(path, "/themes/0/label").apply(renamed)
    assert content(bare, path)["themes"] == [{"id": "t", "layers": []}]


def test_a_dead_default_style_is_repaired_and_an_unknown_key_outlives_qgis() -> None:
    path = "layers/v/v_config.json"
    draft = with_layer("base", "autre")
    held = draft.files[path]
    draft = Draft(
        "carte",
        {**draft.files, path: DraftFile(path, {**held.base, "clustering": {"a": 1}})},
        draft.assets,
    )
    draft = cmd.set_value(path, "/styles/default", "autre.json").apply(draft)
    after = content(cmd.put_layer(layer("base")).apply(draft), path)
    assert after["styles"]["default"] == "base.json" and after["clustering"] == {"a": 1}


def test_reading_qgis_again_without_change_keeps_the_redo() -> None:
    session = Session.start(with_layer("base")).execute(cmd.add_module("measure")).undo()
    assert session.execute(cmd.put_layer(layer("base"))) is session and session.future


def test_the_history_does_not_follow_the_object_of_the_caller() -> None:
    mine = [1]
    draft = cmd.set_value(UI, "/ui/b", mine).apply(empty_draft("carte"))
    mine.append(2)
    assert content(draft, UI)["ui"]["b"] == [1]
    session = Session.start(draft).execute(cmd.set_value(UI, "/ui/b", [True]))
    assert UI in session.modified()


def test_a_summary_tells_true_from_one_and_stays_quick() -> None:
    rows = [{"properties": {"a": v}} for v in (1, True, 1.0, "1", None, 1)]
    assert summarize({"features": rows})["fields"] == [{"name": "a", "values": [1, True, "1"]}]


def test_a_menu_places_a_function_once_and_opens_a_tab_it_has() -> None:
    twice = [{"function": "core.layers"}, {"separator": True}, {"function": "core.layers"}]
    menu = {
        "defaultTab": "gone",
        "tabs": [{"id": "a", "items": twice}, {"id": "a", "items": twice}],
        "main": [{"function": "core.layers"}],
        "settings": [{"function": "core.layers"}],
    }
    found = check_menu({"config/core/menu.json": menu})
    assert [(i.key, i.pointer) for i in found] == [
        ("menu-duplicate", "/tabs/0/items/2/function"),
        ("duplicate-id", "/tabs/1/id"),
        ("menu-duplicate", "/main/0/function"),
        ("menu-default", "/defaultTab"),
    ]


@pytest.mark.parametrize(
    ("folder", "expected"),
    [("data", "layers/b/data/x.geojson"), ("../layers/a/data", "layers/a/data/x.geojson")],
)
def test_a_layer_may_read_the_file_of_another(folder: str, expected: str) -> None:
    files = {"layers/b/b_config.json": {"data": {"directory": folder, "file": "x.geojson"}}}
    missing = [i for i in check_layer("b", files, {}) if i.key == "missing"]
    assert [i.detail for i in missing] == [expected]
