# SPDX-License-Identifier: GPL-2.0-or-later
"""Opening a profile: untouched until asked, then updated part by part."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from qgis.core import QgsCategorizedSymbolRenderer, QgsProject, QgsRendererCategory
from qgis.PyQt.QtCore import QCoreApplication, Qt

from geoleaf_studio.profile.draft import content
from geoleaf_studio.profile.paths import layer_config_path, layer_style_path
from geoleaf_studio.profile.spec import DATA, SETTINGS, STYLES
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
        assert (found.merged, found.layers, found.tied) == (False, 1, 1)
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
        assert {p for p, _ in found.kept} == {CONFIG, layer_style_path(ID, style)}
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
        saved = Studio(project)
        assert saved.draft == dock.studio.draft, "gardé avec le projet"
        saved.take([ID], frozenset())
        assert saved.linked(layer.id())[1].takes == frozenset()
        dock.release()
