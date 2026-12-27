# SPDX-License-Identifier: GPL-2.0-or-later
"""Opening a profile: nothing lost, nothing trusted."""

import io
import json
import struct
import zipfile
from pathlib import Path

import pytest

from geoleaf_studio.output import source
from geoleaf_studio.output.archive import pack
from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.output.source import (
    OpenRefusedError,
    OriginChangedError,
    copy_assets,
    documents_at,
    mark_of,
    read_profile,
    texts_at,
)
from geoleaf_studio.profile.build import ProjectSpec, ThemeSpec, first_draft, put_project
from geoleaf_studio.profile.changes import compare
from geoleaf_studio.profile.commands import put_back, put_layer
from geoleaf_studio.profile.compile import compile_profile, write_out
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import DataAsset, Draft, content, with_assets
from geoleaf_studio.profile.json_text import Json, source_text
from geoleaf_studio.profile.open_draft import Opened, is_of, merged_onto, opened_draft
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
    merged, kept = merged_onto(draft, opened, held, fresh)
    assert set(kept) == {(STYLE, "/style/fillColor"), (CONFIG, "/popup")}
    again = put_layer(_spec("#00ff00", "Nom changé"), link).apply(merged)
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
    merged, _ = merged_onto(draft, read_profile(folder), held, held)
    assert merged.layer_ids() == ["v", "w"] and merged.origin == str(folder)
    assert "layers/w/data/w.geojson" in merged.assets
    assert [e["id"] for e in content(merged, LAYERS_FILE)["layers"]] == ["v", "w"]


def test_a_mark_tells_a_profile_that_moved(tmp_path: Path) -> None:
    folder = _profile(tmp_path)
    before = mark_of(documents_at(folder))
    assert before == json.loads((folder / PROFILE_FILE).read_text("utf-8"))["bundleFile"]
    style = folder / STYLE
    style.write_text(style.read_text("utf-8").replace("#ff0000", "#123456"), "utf-8")
    assert mark_of(documents_at(folder)) != before
    assert documents_at(tmp_path / "rien") == {} and mark_of({}) == ""
