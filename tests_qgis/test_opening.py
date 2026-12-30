# SPDX-License-Identifier: GPL-2.0-or-later
"""Opening a profile: untouched until asked, then updated part by part."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

from qgis.core import QgsCategorizedSymbolRenderer, QgsProject, QgsRendererCategory
from qgis.PyQt.QtCore import QCoreApplication, Qt

from geoleaf_studio.output.folder import look_at
from geoleaf_studio.profile.draft import content
from geoleaf_studio.profile.paths import UI_FILE, layer_config_path, layer_style_path
from geoleaf_studio.profile.session import from_snapshot, to_snapshot
from geoleaf_studio.profile.spec import DATA, FLATGEOBUF, SETTINGS, STYLES
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.opening import OpeningText, Welcome, open_profile
from geoleaf_studio.ui.studio import Studio
from tests_qgis.support import cities, disc, export, studio_of, wait

ID = "villes_a_voir"
CONFIG = layer_config_path(ID)
DATA_FILE = f"layers/{ID}/data/{ID}.geojson"


def _open(studio: Studio, path: Path) -> tuple[Welcome | None, Exception | None]:
    out: list[Any] = []
    open_profile(studio, path, "essai", lambda *found: out.extend(found))
    wait(lambda: bool(out))
    return out[0], out[1]


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


@contextmanager
def _exported() -> Iterator[tuple[QgsProject, Any, Studio, Path]]:
    """A project, its studio, and the profile it exported."""
    with tempfile.TemporaryDirectory() as folder:
        project = QgsProject()
        layer = cities(project)
        studio = studio_of(project, [layer], "Carte")
        result, error = export(studio, Path(folder))
        assert error is None, error
        yield project, layer, studio, result.path


def _elsewhere(path: Path) -> tuple[QgsProject, Any, Studio, Welcome]:
    """Another project that has the same layer, where the profile is opened."""
    project = QgsProject()
    layer = cities(project)
    studio = Studio(project)
    found, error = _open(studio, path)
    assert found is not None, error
    return project, layer, studio, found


def _edit(path: Path, change: Any) -> None:
    document = json.loads(path.read_text("utf-8"))
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), "utf-8")


def test_a_profile_opened_then_written_is_the_same_to_the_byte() -> None:
    with _exported() as (_, _, _, path):
        before = _files(path)
        _, layer, studio, found = _elsewhere(path)
        assert (found.merged, found.layers, found.tied) == (None, 1, 1)
        assert studio.linked(layer.id())[1].takes == frozenset()
        assert not studio.foresee(path).changes and not studio.foresee(path).moved
        result, error = export(studio, path.parent)
        assert error is None, error
        assert result.path == path and _files(path) == before
        studio.undo()
        assert not studio.draft.layer_ids(), "ouvrir s'annule"


def test_data_styles_and_settings_come_apart() -> None:
    with _exported() as (_, _, _, path):
        before = _files(path)
        _, layer, studio, _ = _elsewhere(path)
        layer.setName("Autre nom")
        layer.setSubsetString("")
        style = studio.linked(layer.id())[1].styles[0].id
        look = layer_style_path(ID, style)
        layer.renderer().updateCategorySymbol(0, disc("0,255,0,255"))
        studio.take([ID], frozenset({DATA}))
        assert export(studio, path.parent)[1] is None
        after = _files(path)
        moved = {p for p in before if after.get(p) != before[p]}
        assert DATA_FILE in moved and look not in moved and CONFIG not in moved
        assert len(json.loads(after[DATA_FILE])["features"]) == 3
        studio.take([ID], frozenset({DATA, STYLES}))
        held = content(studio.draft, look)
        assert "#00ff00" in json.dumps(held), held
        assert content(studio.draft, CONFIG)["label"] == "Villes à voir"
        studio.take([ID], frozenset({SETTINGS}))
        assert content(studio.draft, CONFIG)["label"] == "Autre nom"
        assert content(studio.draft, look) == json.loads(before[look]), "le style revient"


def test_classes_that_moved_in_qgis_are_pointed_out() -> None:
    with _exported() as (_, _, _, path):
        _, layer, studio, _ = _elsewhere(path)
        studio.take([ID], frozenset({DATA}))
        renderer = QgsCategorizedSymbolRenderer(
            '"rang" + 1', [QgsRendererCategory(3, disc("1,2,3,255"), "Autre")]
        )
        layer.setRenderer(renderer)
        found = {i.key for i in studio.check().issues}
        assert found & {"style-behind", "field"}, found


def test_what_the_studio_changed_meanwhile_survives_an_update() -> None:
    with _exported() as (_, layer, studio, path):
        style = studio.linked(layer.id())[1].styles[0].id
        look = path / layer_style_path(ID, style)

        def repaint(document: Any) -> None:
            document["styleRules"][0]["style"]["fillColor"] = "#123456"

        _edit(look, repaint)
        _edit(path / CONFIG, lambda d: d.update(interactiveShape=False))
        layer.setSubsetString("")
        foreseen = studio.foresee(path)
        assert foreseen.moved and {c.path for c in foreseen.changes} >= {CONFIG}
        found, error = _open(studio, path)
        assert found is not None and found.merged, error
        assert {c.path for c in found.merged.kept} == {CONFIG, layer_style_path(ID, style)}
        assert OpeningText().welcome(found)
        assert not studio.foresee(path).moved
        _, error = export(studio, path.parent)
        assert error is None, getattr(error, "validation", error)
        after = _files(path)
        assert b"#123456" in after[layer_style_path(ID, style)]
        assert json.loads(after[CONFIG])["interactiveShape"] is False
        assert len(json.loads(after[DATA_FILE])["features"]) == 3


def test_a_lost_layer_is_tied_to_another_one() -> None:
    with _exported() as (project, layer, studio, path):
        project.removeMapLayer(layer.id())
        assert list(studio.missing()) == [ID]
        other = cities(project)
        assert [la.id() for la in studio.candidates(ID)] == [other.id()]
        studio.tie(ID, other.id())
        assert not studio.missing() and export(studio, path.parent)[1] is None


def test_a_refused_profile_changes_nothing() -> None:
    project = QgsProject()
    studio = studio_of(project, [cities(project)], "Carte")
    before = studio.draft
    with tempfile.TemporaryDirectory() as folder:
        found, error = _open(studio, Path(folder))
    assert found is None and studio.draft is before
    assert "profile.json" in OpeningText().refused(error)
    assert not studio.is_busy()


def test_the_window_opens_ties_and_updates() -> None:
    with _exported() as (_, _, _, path):
        project = QgsProject()
        dock = StudioDock(project)
        dock.show()
        dock.open_profile(path)
        wait(lambda: not dock.studio.is_busy() and bool(dock.studio.untied()))
        for _ in range(20):
            QCoreApplication.processEvents()
        tree, tab = dock.layers_tab.tree, dock.layers_tab
        tree.setCurrentItem(tree.findItems("Villes à voir", Qt.MatchFlag.MatchRecursive)[0])
        assert tab.ties.isVisible() and not tab.panel.isVisible() and tab.ties.source.count() == 1
        layer = cities(project)
        for _ in range(20):
            QCoreApplication.processEvents()
        ties = tab.ties
        ties.show_layer(ID)
        assert ties.source.count() == 2 and not ties.boxes[DATA].isEnabled()
        ties.source.setCurrentIndex(1)
        ties.source.activated.emit(1)
        for _ in range(20):
            QCoreApplication.processEvents()
        assert dock.studio.linked(layer.id()) and not dock.studio.untied()
        tab.select(layer.id())
        assert ties.isVisible() and ties.boxes[DATA].isEnabled()
        ties.boxes[DATA].click()
        assert dock.studio.linked(layer.id())[1].takes == {DATA}
        assert "profil" in tab.panel.lost.toPlainText()
        saved = Studio(project)
        assert saved.draft == dock.studio.draft, "gardé avec le projet"
        saved.take([ID], frozenset())
        assert saved.linked(layer.id())[1].takes == frozenset()
        dock.release()


def test_an_export_over_the_opened_profile_leaves_a_state_that_goes_out() -> None:
    with _exported() as (_, _, _, path):
        _, layer, studio, _ = _elsewhere(path)
        layer.setSubsetString("")
        studio.take([ID], frozenset({DATA}))
        assert studio.foresee(path).final
        assert export(studio, path.parent)[1] is None
        assert not studio.session.past, "les données d'avant n'existent plus"
        studio.take([ID], frozenset())
        assert export(studio, path.parent)[1] is None
        assert len(json.loads(_files(path)[DATA_FILE])["features"]) == 3
        assert not studio.foresee(path).final


def test_a_file_left_aside_is_kept_on_the_disk() -> None:
    with _exported() as (_, _, _, path):
        icon = path / "icons" / "sprite.svg"
        icon.parent.mkdir(exist_ok=True)
        content_of = b'<svg xmlns="http://www.w3.org/2000/svg"><style>a{}</style></svg>'
        icon.write_bytes(content_of)
        taxonomy = path / "config" / "core" / "taxonomy.json"
        taxonomy.write_text(json.dumps({"icons": {"spriteUrl": "icons/sprite.svg"}}), "utf-8")
        _, _, studio, found = _elsewhere(path)
        assert "icons/sprite.svg" in {a.path for a in found.aside}
        held = look_at(path)
        assert held is not None and "icons/sprite.svg" in held.foreign
        export(studio, path.parent)
        assert icon.read_bytes() == content_of


def test_a_draft_kept_before_profiles_could_be_opened_is_read() -> None:
    project = QgsProject()
    studio = studio_of(project, [cities(project)], "Carte")
    raw = json.loads(to_snapshot(studio.draft))
    del raw["origin"]
    for file in raw["files"]:
        del file["opened"]
    for link in raw["links"].values():
        del link["takes"]
    assert from_snapshot(json.dumps(raw)) == studio.draft


def test_a_style_named_as_the_plugin_would_not_is_left_to_the_profile() -> None:
    with _exported() as (_, _, _, path):
        folder = path / f"layers/{ID}/styles"
        config = json.loads((path / CONFIG).read_text("utf-8"))
        first = config["styles"]["available"][0]
        (folder / first["file"]).rename(folder / "Jour.json")
        first.update(id="Jour", file="Jour.json")
        config["styles"]["default"] = "Jour.json"
        (path / CONFIG).write_text(json.dumps(config), "utf-8")
        project, layer, studio, _ = _elsewhere(path)
        assert "Jour" not in {s.id for s in studio.linked(layer.id())[1].styles}
        studio.take([ID], frozenset({STYLES}))
        assert Studio(project).draft == studio.draft
        files = {f"layers/{ID}/styles/Jour.json"}
        assert files <= studio.draft.files.keys()


def test_another_layer_takes_nothing_of_the_one_before() -> None:
    with _exported() as (_, _, _, path):
        before = _files(path)
        project, layer, studio, _ = _elsewhere(path)
        link = studio.linked(layer.id())[1]
        studio.relink(layer.id(), replace(link, takes=frozenset({DATA, STYLES}), format=FLATGEOBUF))
        other = cities(project)
        studio.tie(ID, other.id())
        assert studio.linked(other.id())[1].takes == frozenset()
        assert content(studio.draft, CONFIG) == json.loads(before[CONFIG])
        studio.untie(ID)
        assert list(studio.untied()) == [ID]
        assert export(studio, path.parent)[1] is None and _files(path) == before


def test_no_export_starts_while_a_profile_opens() -> None:
    with _exported() as (_, _, _, path):
        dock = StudioDock(QgsProject())
        dock.open_profile(path)
        assert dock.studio.is_busy()
        dock.export_tab.folder.setFilePath(str(path.parent))
        dock.export_tab.export()
        assert dock.export_tab.button.isEnabled()
        wait(lambda: not dock.studio.is_busy())
        assert dock.studio.draft.layer_ids() == [ID]
        dock.release()


def test_a_note_in_the_readme_is_told_at_the_opening_and_at_the_export() -> None:
    with _exported() as (_, _, studio, path):
        clean, _ = _open(studio, path)
        assert clean is not None and not clean.readme
        readme = path / "README.md"
        readme.write_text(readme.read_text("utf-8") + "\nmes notes\n", "utf-8")
        found, _ = _open(studio, path)
        words = OpeningText()
        assert found is not None and found.readme and "README.md" in words.welcome(found)
        assert studio.foresee(path).moved == ("README.md",), "l'ouverture ne la prend pas"
        copy = path.parent / "ailleurs" / path.name
        shutil.copytree(path, copy)
        _, _, there, other = _elsewhere(copy)
        there.set_label("Autre nom")
        assert other.readme and there.foresee(copy).moved == ("README.md",), "jamais vu ici"
        plain = words.welcome(replace(other, readme=False)).splitlines()
        assert plain == [x for x in words.welcome(other).splitlines() if "README.md" not in x]
        assert len(plain) == 2, "ce que fera l'export est dit dans tous les cas"


def test_a_readme_that_stays_is_not_said_replaced_and_is_not_forgotten() -> None:
    with _exported() as (_, _, _, path):
        readme = path / "README.md"
        readme.write_text(readme.read_text("utf-8") + "\nmes notes\n", "utf-8")
        _, _, there, _ = _elsewhere(path)
        assert there.foresee(path).moved == (), "rien ne change : le README reste"
        result, error = export(there, path.parent)
        assert error is None and result.path == path and "mes notes" in readme.read_text("utf-8")
        away = path.parent / "ailleurs"
        away.mkdir()
        copied, error = export(there, away)
        assert error is None and there.foresee(copied.path).moved == (), "la note a suivi"
        page = copied.path / "README.md"
        page.write_text(page.read_text("utf-8") + "\nencore\n", "utf-8")
        assert there.foresee(copied.path).moved == ("README.md",), "celle-ci n'est que là"
        there.set_label("Autre nom")
        assert there.foresee(path).moved == ("README.md",), "la note se dit avant de partir"
        assert export(there, path.parent)[1] is None
        assert "mes notes" not in readme.read_text("utf-8") and there.foresee(path).moved == ()


def test_a_setting_geoleaf_removed_is_told_at_the_opening_and_blocks_nothing() -> None:
    with _exported() as (_, _, _, path):

        def age(document: Any) -> None:
            document["layerManagerConfig"] = {"title": "Couches", "sections": []}

        _edit(path / UI_FILE, age)
        _, _, studio, found = _elsewhere(path)
        assert "layerManagerConfig.title" in OpeningText().welcome(found)
        assert not studio.check().errors
        dock = StudioDock(QgsProject())
        result, error = export(studio, path.parent)
        assert error is None, error
        assert "title" not in json.loads((path / UI_FILE).read_text("utf-8"))["layerManagerConfig"]
        told = "\n".join(dock.export_tab._losses(studio.specs, result))
        assert "layerManagerConfig.title" in told
        dock.release()
