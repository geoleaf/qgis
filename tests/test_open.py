# SPDX-License-Identifier: GPL-2.0-or-later
"""Opening a profile: nothing lost, nothing trusted."""

import hashlib
import io
import json
import os
import struct
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from geoleaf_studio.output import source
from geoleaf_studio.output.archive import pack
from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.output.memory import Memory, Seen, moved, reopened, see
from geoleaf_studio.output.source import (
    OpenRefusedError,
    OriginChangedError,
    copy_assets,
    documents_at,
    read_profile,
    texts_at,
)
from geoleaf_studio.profile.advice import PRIVATE
from geoleaf_studio.profile.build import ProjectSpec, ThemeSpec, first_draft, put_project
from geoleaf_studio.profile.changes import CHANGED, REMOVED, compare
from geoleaf_studio.profile.commands import put_back, put_layer, remove_layer, set_value
from geoleaf_studio.profile.compile import compile_profile, write_out
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import DataAsset, Draft, content, with_assets
from geoleaf_studio.profile.json_text import Json, source_text
from geoleaf_studio.profile.merge import Merged, Sides, merged_onto
from geoleaf_studio.profile.open_draft import Opened, is_of, opened_draft
from geoleaf_studio.profile.paths import (
    LAYERS_FILE,
    PROFILE_FILE,
    THEMES_FILE,
    layer_config_path,
    layer_style_path,
)
from geoleaf_studio.profile.session import from_snapshot, to_snapshot
from geoleaf_studio.profile.spec import (
    DATA,
    SETTINGS,
    STYLES,
    LayerLink,
    LayerSpec,
    StyleLink,
    StyleSpec,
)
from geoleaf_studio.profile.svg import is_plain_svg

CONFIG, STYLE = layer_config_path("v"), layer_style_path("v", "base")
GEO = json.dumps(
    {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"nom": "a"},
                "geometry": {"type": "Point", "coordinates": [1, 2]},
            }
        ],
    }
).encode()


def _spec(color: str = "#ff0000", label: str = "Villes", style: str = "base") -> LayerSpec:
    look = StyleSpec(style, style.title(), {"style": {"fillColor": color}})
    data = {"data": {"directory": "data", "file": "v.geojson", "attribution": "©"}}
    return LayerSpec("v", label, "point", (look,), data, 4)


def _link(*takes: str) -> LayerLink:
    return LayerLink("src", (StyleLink("Base", "base"),), takes=frozenset(takes))


def _write(root: Path, draft: Draft, texts: dict[str, bytes] | None = None) -> Path:
    folder, name = root / draft.id, "layers/v/data/v.geojson"
    draft = with_assets(draft, [DataAsset(name, len(GEO))])
    write_documents(folder, compile_profile(draft, load_descriptor()), texts)
    data = folder / name
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_bytes(GEO)
    return folder


def _profile(root: Path) -> Path:
    return _write(root, first_draft("Carte", (0.0, 0.0, 5.0, 5.0), [_spec()]))


def _opened(root: Path) -> tuple[Path, Opened, Draft]:
    folder = _profile(root)
    opened = read_profile(folder)
    return folder, opened, opened_draft(opened)


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def test_opening_then_writing_gives_the_same_bytes(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    config = folder / CONFIG
    config.write_text(json.dumps(json.loads(config.read_text("utf-8")), indent=7), "utf-8")
    opened = read_profile(folder)
    draft = from_snapshot(to_snapshot(opened_draft(opened)))
    assert draft == opened_draft(opened)
    profile = compile_profile(draft, load_descriptor())
    out = tmp_path / "copie" / draft.id
    copy_assets(folder, profile.assets, out, lambda: True)
    assert write_documents(out, profile, texts_at(folder))
    assert _files(out) == _files(folder)
    archive = tmp_path / "carte.zip"
    assert pack(tmp_path / "copie", archive, lambda: True)
    again = read_profile(archive)
    assert (again.id, again.documents, again.assets) == (
        opened.id,
        opened.documents,
        opened.assets,
    )


def test_a_file_changed_since_the_opening_is_not_copied(tmp_path: Path) -> None:
    folder, _, draft = _opened(tmp_path)
    (folder / "layers/v/data/v.geojson").write_bytes(GEO + b" ")
    with pytest.raises(OriginChangedError):
        copy_assets(folder, draft.assets, tmp_path / "copie", lambda: True)


def test_what_is_not_of_a_profile_is_set_aside_and_named(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    (folder / "notes.docx").write_bytes(b"x")
    (folder / ".git").mkdir()
    (folder / ".git" / "config").write_bytes(b"x")
    (folder / "icons").mkdir()
    (folder / "icons" / "mauvais.svg").write_text("<svg xmlns='x'><script/></svg>")
    (folder / "layers/v/styles/abime.json").write_text("{")
    aside = {a.path: a.why for a in read_profile(folder).aside}
    assert aside == {
        "notes.docx": "not-in-profile",
        ".git/": "not-in-profile",
        "icons/mauvais.svg": "not-sanitized",
        "layers/v/styles/abime.json": "invalid-json",
    }


# Hostile archives


def _zip(path: Path, entries: dict[str, bytes], how: int = zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", how) as archive:
        for name, held in entries.items():
            archive.writestr(name, held)
    return path


ROOT = source_text({"id": "c", "label": "c", "map": {"center": [0, 0], "zoom": 1}}).encode()


def _why(path: Path) -> str:
    with pytest.raises(OpenRefusedError) as refused:
        read_profile(path)
    return refused.value.why


def test_a_path_out_of_the_profile_is_never_taken(tmp_path: Path) -> None:
    bad = ["../../x.json", "/etc/passwd", "layers/v/../../../x.json", "C:/x.json", "con.json"]
    path = _zip(tmp_path / "a.zip", {PROFILE_FILE: ROOT, **dict.fromkeys(bad, b"{}")})
    opened = read_profile(path)
    assert set(opened.documents) == {PROFILE_FILE} and not opened.assets
    assert {a.path for a in opened.aside} == set(bad)


def test_a_bomb_is_refused_on_what_it_gives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = "layers/v/data/v.geojson"
    held = {PROFILE_FILE: ROOT, data: b" " * (8 << 20)}
    assert _why(_zip(tmp_path / "ratio.zip", held)) == "ratio"
    monkeypatch.setattr(source, "MAX_FILE", 1000)
    assert _why(_zip(tmp_path / "gros.zip", {PROFILE_FILE: ROOT, data: bytes(2000)})) == "too-large"
    monkeypatch.setattr(source, "MAX_TOTAL", 700)
    many = {f"layers/v/data/{i}.csv": bytes(300) for i in range(4)}
    assert _why(_zip(tmp_path / "somme.zip", {PROFILE_FILE: ROOT, **many})) == "too-large"
    monkeypatch.setattr(source, "MAX_ENTRIES", 3)
    assert _why(_zip(tmp_path / "nombre.zip", {PROFILE_FILE: ROOT, **many})) != ""


def test_a_lying_or_broken_archive_is_refused(tmp_path: Path) -> None:
    (tmp_path / "non.zip").write_bytes(b"PK pas un zip")
    assert _why(tmp_path / "non.zip") == "not-a-zip"
    assert _why(tmp_path / "absent.zip") == "missing"
    good = _zip(tmp_path / "bon.zip", {PROFILE_FILE: ROOT}, zipfile.ZIP_STORED).read_bytes()
    broken = good.replace(b'"label": "c"', b'"label": "d"')
    (tmp_path / "abime.zip").write_bytes(broken)
    assert _why(tmp_path / "abime.zip") == "corrupt"
    at = good.rindex(b"PK\x05\x06")
    crowd = bytearray(good)
    struct.pack_into("<HHI", crowd, at + 8, 1, 1, 0x7FFFFFFF)
    (tmp_path / "foule.zip").write_bytes(crowd)
    assert _why(tmp_path / "foule.zip") == "too-many-entries"
    assert _why(_zip(tmp_path / "vide.zip", {"x.txt": b""})) == "no-profile"
    two = {"a/profile.json": ROOT, "b/profile.json": ROOT}
    assert _why(_zip(tmp_path / "deux.zip", two)) == "several-profiles"


def test_a_link_or_a_locked_entry_is_not_followed(tmp_path: Path) -> None:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as archive:
        archive.writestr(PROFILE_FILE, ROOT)
        link = zipfile.ZipInfo("layers/v/v_config.json")
        link.external_attr = 0o120777 << 16
        archive.writestr(link, "/etc/passwd")
    path = tmp_path / "lien.zip"
    path.write_bytes(held.getvalue())
    assert [a.why for a in read_profile(path).aside] == ["link"]
    folder = _profile(tmp_path)
    (folder / "config/core/lien.json").symlink_to("/etc/passwd")
    assert [a.why for a in read_profile(folder).aside] == ["link"]


@pytest.mark.parametrize(
    "inside",
    [
        "<script>a</script>",
        '<path onload="a"/>',
        '<use href="https://x.example/a.svg#b"/>',
        "<foreignObject/>",
        '<path style="fill:url(https://x.example/a)"/>',
        "<style>a{}</style>",
        '<animate attributeName="href"/>',
    ],
)
def test_an_icon_that_does_more_than_draw_is_refused(inside: str) -> None:
    head = '<svg xmlns="http://www.w3.org/2000/svg">'
    assert not is_plain_svg(f"{head}{inside}</svg>".encode())
    assert is_plain_svg(f'{head}<path d="M0 0" fill="url(#a)"/></svg>'.encode())
    assert not is_plain_svg(f"<!DOCTYPE svg [<!ENTITY a 'b'>]>{head}</svg>".encode())
    assert not is_plain_svg(f"<?xml-stylesheet href='a'?>{head}</svg>".encode())


# Updating a layer of an opened profile


def _after(draft: Draft, spec: LayerSpec, *takes: str) -> dict[str, Json]:
    return write_out(put_layer(spec, _link(*takes)).apply(draft), load_descriptor())


def test_a_layer_takes_from_qgis_only_what_is_asked(tmp_path: Path) -> None:
    _, opened, draft = _opened(tmp_path)
    before, fresh = write_out(draft, load_descriptor()), _spec("#00ff00", "Autre nom")
    assert compare(before, _after(draft, fresh)) == []
    assert compare(before, _after(draft, fresh, DATA)) == []
    assert [c.path for c in compare(before, _after(draft, fresh, STYLES))] == [STYLE]
    changes = compare(before, _after(draft, fresh, SETTINGS))
    assert [(c.path, c.keys) for c in changes] == [(CONFIG, ("/label",))]
    taken = put_layer(fresh, _link(STYLES, SETTINGS)).apply(draft)
    assets = {a.path: a for a in opened.assets}
    back = put_layer(fresh, _link()).apply(put_back("v", opened.documents, assets).apply(taken))
    assert compare(before, write_out(back, load_descriptor())) == []


def test_the_styles_of_the_profile_that_qgis_lacks_stay(tmp_path: Path) -> None:
    _, _, draft = _opened(tmp_path)
    after = _after(draft, _spec(style="nuit"), STYLES)
    names = [e["id"] for e in after[CONFIG]["styles"]["available"]]
    assert names == ["nuit", "base"] and STYLE in after
    assert after[THEMES_FILE]["themes"][0]["layers"][0]["style"] == "base"


def test_the_project_takes_nothing_of_an_opened_profile(tmp_path: Path) -> None:
    _, _, draft = _opened(tmp_path)
    spec = ProjectSpec((9, 9, 10, 10), "Autre", "fr", themes=(ThemeSpec("t", "T", ()),))
    assert put_project(spec).apply(draft) == draft


# Taking back what was changed elsewhere


def test_what_the_studio_changed_becomes_settings_of_the_user(tmp_path: Path) -> None:
    link = _link(DATA, STYLES, SETTINGS)
    draft = put_layer(_spec(), link).apply(first_draft("Carte", (0.0, 0.0, 5.0, 5.0), [_spec()]))
    folder = _write(tmp_path, draft)
    style = folder / STYLE
    style.write_text(style.read_text("utf-8").replace("#ff0000", "#123456"), "utf-8")
    config = json.loads((folder / CONFIG).read_text("utf-8"))
    config["popup"] = {"enabled": False}
    (folder / CONFIG).write_text(json.dumps(config), "utf-8")
    opened = read_profile(folder)
    assert is_of(draft, opened)
    held = write_out(draft, load_descriptor())
    moved = put_layer(_spec("#ff0000", "Nom changé"), link).apply(draft)
    fresh = write_out(moved, load_descriptor())
    merged = merged_onto(draft, opened, Sides(held, fresh))
    kept = {(c.path, *c.keys) for c in merged.kept}
    assert kept == {(STYLE, "/style/fillColor"), (CONFIG, "/popup")}
    again = put_layer(_spec("#00ff00", "Nom changé"), link).apply(merged.draft)
    assert content(again, STYLE)["style"]["fillColor"] == "#123456"
    assert content(again, CONFIG)["label"] == "Nom changé"
    assert again.links == draft.links


def test_a_layer_added_elsewhere_comes_with_its_data(tmp_path: Path) -> None:
    whole = first_draft("Carte", (0.0, 0.0, 5.0, 5.0), [_spec()])
    folder = _write(tmp_path, whole)
    new = folder / "layers/w"
    (new / "data").mkdir(parents=True)
    (new / "data" / "w.geojson").write_bytes(GEO)
    config = {"id": "w", "label": "W", "geometry": "point", "data": {"file": "w.geojson"}}
    (new / "w_config.json").write_text(json.dumps(config), "utf-8")
    listed = json.loads((folder / LAYERS_FILE).read_text("utf-8"))
    listed["layers"].append({"id": "w", "configFile": "layers/w/w_config.json"})
    (folder / LAYERS_FILE).write_text(json.dumps(listed), "utf-8")
    draft = put_layer(_spec(), _link(DATA, STYLES, SETTINGS)).apply(whole)
    held = write_out(draft, load_descriptor())
    found = merged_onto(draft, read_profile(folder), Sides(held, held))
    merged = found.draft
    assert merged.layer_ids() == ["v", "w"] and merged.origin == str(folder)
    assert "layers/w/data/w.geojson" in merged.assets
    assert [e["id"] for e in content(merged, LAYERS_FILE)["layers"]] == ["v", "w"]


def _other(draft: Draft, name: str) -> Draft:
    spec = replace(_spec(), id=name, label=name.title())
    return put_layer(spec, replace(_link(DATA, STYLES, SETTINGS), source=name)).apply(draft)


def _merge(draft: Draft, documents: dict[str, Json], before: dict[str, Json] | None) -> Merged:
    held = write_out(draft, load_descriptor())
    return merged_onto(draft, Opened("carte", documents, (), (), "ici"), Sides(held, held, before))


def _names(draft: Draft) -> list[str]:
    return [e["id"] for e in content(draft, LAYERS_FILE)["layers"]]


def test_a_layer_gone_elsewhere_goes_and_one_ticked_since_stays() -> None:
    first = first_draft("Carte", (0.0, 0.0, 5.0, 5.0), [])
    was = _other(_other(first, "a"), "b")
    before = write_out(was, load_descriptor())
    elsewhere = write_out(remove_layer("a").apply(was), load_descriptor())
    draft = _other(was, "c")
    merged = _merge(draft, elsewhere, before)
    assert merged.draft.layer_ids() == ["b", "c"] == _names(merged.draft)
    assert [(c.path, c.kind) for c in merged.kept] == [(layer_config_path("a"), REMOVED)]
    assert merged.here == (layer_config_path("c"),)
    assert not merged.draft.files[LAYERS_FILE].overrides, "la liste suit toujours QGIS"
    unsure = _merge(draft, elsewhere, None)
    assert unsure.draft.layer_ids() == ["a", "b", "c"] and len(unsure.here) == 2, "sans souvenir"
    without = _merge(remove_layer("b").apply(was), before, before)
    assert without.draft.layer_ids() == ["a"] and not without.kept, "décochée ici, elle le reste"


def test_a_list_changed_elsewhere_keeps_the_layers_ticked_since() -> None:
    was = _other(_other(first_draft("Carte", (0.0, 0.0, 5.0, 5.0), []), "a"), "b")
    before = write_out(was, load_descriptor())
    listed = before[LAYERS_FILE]["layers"]
    elsewhere = {**before, LAYERS_FILE: {**before[LAYERS_FILE], "layers": listed[::-1]}}
    merged = _merge(_other(was, "c"), elsewhere, before)
    assert _names(merged.draft) == ["b", "a", "c"]


def test_a_style_gone_elsewhere_and_another_by_default() -> None:
    looks = tuple(StyleSpec(n, n, {"style": {}}) for n in ("jour", "nuit", "soir"))
    link = LayerLink("src", tuple(StyleLink(s.id, s.id) for s in looks))
    spec = replace(_spec(), styles=looks)
    draft = put_layer(spec, link).apply(first_draft("Carte", (0.0, 0.0, 5.0, 5.0), []))
    before = write_out(draft, load_descriptor())
    elsewhere = dict(before)
    del elsewhere[layer_style_path("v", "soir")]
    styles = before[CONFIG]["styles"]
    renamed = {**styles["available"][0], "label": "Le jour"}
    left = {"default": "nuit.json", "available": [renamed, styles["available"][1]]}
    elsewhere[CONFIG] = {**before[CONFIG], "styles": left}
    merged = _merge(draft, elsewhere, before)
    assert [s.id for s in merged.draft.links["v"].styles] == ["nuit", "jour"]
    assert {(c.path, c.kind) for c in merged.kept} == {
        (layer_style_path("v", "soir"), REMOVED),
        (CONFIG, CHANGED),
    }
    assert [c.keys for c in merged.left] == [("/styles/jour.json",)], "le nom vient de QGIS"
    assert content(merged.draft, CONFIG)["styles"] == left


def test_what_moved_elsewhere_is_named(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    memory = Memory(tmp_path / "memoire")
    opened = read_profile(folder)
    memory.put(see(folder, opened.id, "p.qgz", {a.path: a.digest for a in opened.assets}))
    seen = memory.at(folder)
    assert seen is not None and moved(seen, documents_at(folder)) == ()
    assert memory.of(tmp_path / "copie.zip", opened.id, "p.qgz") == seen
    assert memory.of(tmp_path / "copie.zip", opened.id, "") is None
    data = next(a.path for a in opened.assets if a.path.endswith(".geojson"))
    os.utime(folder / data, (1, 1))
    assert moved(seen, documents_at(folder)) == (), "une autre date, le même contenu"
    (folder / data).write_bytes((folder / data).read_bytes().replace(b'"a"', b'"b"'))
    root = json.loads((folder / PROFILE_FILE).read_text("utf-8"))
    (folder / PROFILE_FILE).write_text(json.dumps({**root, "label": "Autre"}), "utf-8")
    assert moved(seen, documents_at(folder)) == (PROFILE_FILE, data)
    assert documents_at(tmp_path / "rien") == {}


def test_memory_keeps_the_last_ones_and_survives_what_it_cannot_read(tmp_path: Path) -> None:
    memory = Memory(tmp_path / "m")
    for i in range(25):
        memory.put(Seen(f"p{i}", "carte", "p", {PROFILE_FILE: {}}))
    files = list((tmp_path / "m").iterdir())
    assert len(files) == 20 and memory.at(Path("p24")) is not None
    for file in files:
        file.write_text('{"path": 1}', "utf-8")
    assert memory.at(Path("p24")) is None and memory.of(Path("x"), "carte", "p") is None


def _live(color: str = "#ff0000", label: str = "Villes") -> Draft:
    first = first_draft("Carte", (0.0, 0.0, 5.0, 5.0), [])
    return put_layer(_spec(color, label), _link(DATA, STYLES, SETTINGS)).apply(first)


def _edited(documents: dict[str, Json], path: str, **keys: object) -> dict[str, Json]:
    return {**documents, path: {**documents[path], **keys}}


def test_what_was_set_here_since_the_last_export_stays() -> None:
    draft = _live()
    before = write_out(draft, load_descriptor())
    draft = set_value(CONFIG, "/label", "Mon nom").apply(draft)
    draft = set_value(CONFIG, "/themeable", False).apply(draft)
    elsewhere = _edited(before, CONFIG, interactiveShape=False)
    for known in (before, None):
        merged = _merge(draft, elsewhere, known)
        config = content(merged.draft, CONFIG)
        assert (config["label"], config["themeable"]) == ("Mon nom", False)
        assert config["interactiveShape"] is False
        assert ("/interactiveShape",) in [c.keys for c in merged.kept]
    assert not _merge(draft, elsewhere, before).mine
    both = _merge(draft, _edited(before, CONFIG, label="Le leur"), before)
    assert content(both.draft, CONFIG)["label"] == "Mon nom"
    assert [c.keys for c in both.mine] == [("/label",)] and not both.kept


def test_what_qgis_changed_since_is_no_change_made_elsewhere() -> None:
    before = write_out(_live("#0000ff"), load_descriptor())
    held, fresh = _live("#ff0000"), write_out(_live("#00ff00"), load_descriptor())
    sides = Sides(write_out(held, load_descriptor()), fresh, before)
    merged = merged_onto(held, Opened("carte", before, (), (), "ici"), sides)
    assert not merged.kept and not merged.draft.files[STYLE].overrides


def test_the_source_of_a_layer_stays_that_of_qgis_and_the_rest_comes() -> None:
    draft = _live()
    before = write_out(draft, load_descriptor())
    data = {**before[CONFIG]["data"], "refresh": 60, "file": "autre.geojson"}
    del data["attribution"]
    merged = _merge(draft, _edited(before, CONFIG, data=data), before)
    held = content(merged.draft, CONFIG)["data"]
    assert held["refresh"] == 60 and held["file"] == "v.geojson" and "attribution" not in held
    assert "/data" not in merged.draft.files[CONFIG].overrides
    assert [c.keys for c in merged.left] == [("/data/file",)]


def test_an_opened_profile_changed_again_is_taken_as_it_is(tmp_path: Path) -> None:
    folder, opened, draft = _opened(tmp_path)
    draft = replace(draft, links={"v": _link()})
    draft = set_value(CONFIG, "/label", "Mon nom").apply(draft)
    data = next(a.path for a in opened.assets if a.path.endswith(".geojson"))
    (folder / data).write_bytes((folder / data).read_bytes() + b" ")
    config = json.loads((folder / CONFIG).read_text("utf-8"))
    config["styles"]["available"][0]["label"] = "Renommé"
    (folder / CONFIG).write_text(json.dumps(config), "utf-8")
    again = read_profile(folder)
    held = write_out(draft, load_descriptor())
    merged = merged_onto(draft, again, Sides(held, held, opened.documents))
    assert merged.draft.assets == {a.path: a for a in again.assets}
    after = content(merged.draft, CONFIG)
    assert after["label"] == "Mon nom" and after["styles"] == config["styles"]


# An archive made to do harm


def test_documents_are_counted_together(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source, "MAX_DOCUMENTS", 1000)
    each = b'{"a": "' + b"x" * 380 + b'"}'
    files = {f"layers/l{n}/l{n}_config.json": each for n in range(3)}
    path = _zip(tmp_path / "a.zip", {PROFILE_FILE: ROOT, **files})
    with pytest.raises(OpenRefusedError, match="too-large"):
        read_profile(path)
    assert documents_at(path) == {}


def test_icons_are_counted_with_the_documents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(source, "MAX_DOCUMENTS", 1000)
    icon = b'<svg xmlns="http://www.w3.org/2000/svg">' + b"<g/>" * 90 + b"</svg>"
    files = {f"icons/i{n}.svg": icon for n in range(3)}
    path = _zip(tmp_path / "a.zip", {PROFILE_FILE: ROOT, **files})
    with pytest.raises(OpenRefusedError, match="too-large"):
        read_profile(path)


@pytest.mark.parametrize("unit", [b"{}", b"[]"])
def test_a_data_file_of_empty_values_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unit: bytes
) -> None:
    monkeypatch.setattr(source, "MAX_WEIGHT", 100)
    dense = b'{"type": "FeatureCollection", "features": [' + (unit + b",") * 100 + unit + b"]}"
    path = _zip(tmp_path / "a.zip", {PROFILE_FILE: ROOT, "layers/v/data/v.geojson": dense})
    with pytest.raises(OpenRefusedError, match="too-large"):
        read_profile(path)


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_an_archive_packed_otherwise_is_refused(tmp_path: Path, method: int) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w", method) as archive:
        archive.writestr(PROFILE_FILE, b'{"id": "a"}' + b" " * 100_000)
    with pytest.raises(OpenRefusedError, match="method"):
        read_profile(path)
    assert documents_at(path) == {}


def test_a_second_list_of_files_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(PROFILE_FILE, "{}")
    held = path.read_bytes()
    at = held.rfind(b"PK\x05\x06")
    path.write_bytes(held[:at] + b"PK\x06\x07" + bytes(16) + held[at:])
    with pytest.raises(OpenRefusedError, match="too-many-entries"):
        read_profile(path)


def test_a_long_comment_hides_no_second_list(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(PROFILE_FILE, "{}")
        archive.comment = b"x" * 65_535
    held = path.read_bytes()
    at = held.rfind(b"PK\x05\x06")
    path.write_bytes(held[:at] + b"PK\x06\x07" + bytes(16) + held[at:])
    with pytest.raises(OpenRefusedError, match="too-many-entries"):
        read_profile(path)


def test_a_name_that_cannot_be_decoded_is_a_broken_archive(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(PROFILE_FILE, "{}")
    held = bytearray(path.read_bytes())
    held[7] |= 0x08  # its name is said to be in UTF-8
    held[30:32] = b"\xff\xff"
    path.write_bytes(held)
    assert documents_at(path) == {}
    with pytest.raises(OpenRefusedError, match="corrupt"):
        read_profile(path)


def test_what_the_data_of_an_opened_profile_gives_away_is_counted(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    data = next(folder.rglob("*.geojson"))
    held = json.loads(data.read_text("utf-8"))
    held["features"][0]["properties"]["photo"] = "C:\\Users\\lea\\a.jpg"
    data.write_text(json.dumps(held), "utf-8")
    beside = data.parent
    (beside / "note.csv").write_text("a;b\n1;/home/lea/x.gpkg\n", "utf-8")
    (beside / "p.fgb").write_bytes(b"fgb\x03\xff\xfeC:\\Users\\lea\x00a:\\\x01\xff")
    (beside / "q.fgb").write_bytes(b"fgb\x03\xff\xfea:\\x\x01\xff /data/x")
    found = {Path(a.path).name: (a.summary or {}).get(PRIVATE) for a in read_profile(folder).assets}
    assert found[data.name] == {"photo": 1}
    assert found["p.fgb"] == {"": 1} and found["q.fgb"] is None
    assert found.get("note.csv", {"": 1}) == {"": 1}


def test_a_note_added_to_the_readme_is_named(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    (folder / "README.md").write_text("du profil", "utf-8")
    seen = see(folder, "carte", "p.qgz", {})
    memory = Memory(tmp_path / "memoire")
    memory.put(
        replace(
            seen,
            digests={**{a.path: a.digest for a in read_profile(folder).assets}, **seen.digests},
        )
    )
    kept = memory.at(folder)
    assert kept is not None and moved(kept, documents_at(folder)) == ()
    (folder / "README.md").write_text("du profil, et mes notes", "utf-8")
    assert moved(kept, documents_at(folder)) == ("README.md",)
    again, edited = reopened(see(folder, "carte", "p.qgz", {}), kept, "")
    memory.put(again)
    held = memory.at(folder)
    assert edited and held is not None and "README.md" in moved(held, documents_at(folder))
    first, edited = reopened(see(folder, "carte", "p.qgz", {}), None, "autre")
    assert edited and "README.md" in moved(first, documents_at(folder)), "jamais vu ici"
    own = hashlib.sha256(b"du profil, et mes notes").hexdigest()
    first, edited = reopened(see(folder, "carte", "p.qgz", {}), None, own)
    assert not edited and moved(first, documents_at(folder)) == (), "celui du plugin"


def test_a_project_saved_late_keeps_its_profiles(tmp_path: Path) -> None:
    memory = Memory(tmp_path)
    memory.put(Seen("/a", "ma_carte", "", {}))
    memory.put(Seen("/b", "ma_carte", "", {}))
    memory.adopt([Path("/a"), Path("/jamais")], "p.qgz")
    found = memory.of(Path("/x"), "ma_carte", "p.qgz")
    assert found is not None and found.path == "/a"


def test_names_apart_by_case_only_and_files_beside_the_folder(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xxxxprofile.json", '{"id": "faux"}')
        archive.writestr("rue/profile.json", '{"id": "rue"}')
        archive.writestr("README.md", "à côté")
        archive.writestr("rue/layers/v/data/x.geojson", GEO)
        archive.writestr("rue/layers/v/data/X.geojson", "{}")
    opened = read_profile(path)
    assert opened.id == "rue"
    assert {(a.path, a.why) for a in opened.aside} == {
        ("xxxxprofile.json", "not-in-profile"),
        ("README.md", "not-in-profile"),
        ("layers/v/data/X.geojson", "duplicate"),
    }
    assert [a.size for a in opened.assets] == [len(GEO)]
