# SPDX-License-Identifier: GPL-2.0-or-later
"""The settings drawn from the descriptor: fields, collections, undo, kept with the project."""

from __future__ import annotations

import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from qgis.core import QgsProject
from qgis.gui import QgsScaleWidget
from qgis.PyQt.QtCore import Qt

from geoleaf_studio.profile.commands import Command, add_module
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import DraftFile, content
from geoleaf_studio.profile.findings import error
from geoleaf_studio.profile.forms import first_value, widget_for
from geoleaf_studio.profile.menu import start_menu
from geoleaf_studio.profile.paths import CORE_DIR, MENU_FILE, PROFILE_FILE, UI_FILE, module_path
from geoleaf_studio.ui.collection import CollectionEditor
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.editors import ChecklistEditor, ColorEditor, NameEditor, NumberEditor
from geoleaf_studio.ui.file_form import FileForm
from geoleaf_studio.ui.menu import FunctionEditor
from geoleaf_studio.ui.setting import Setting
from tests_qgis.support import cities, export, wait

VILLES = "layers/villes_a_voir/villes_a_voir_config.json"
PATIENCE = 1.0  # seconds, the time a user may wait for a form


def _dock() -> tuple[QgsProject, Any, StudioDock]:
    project = QgsProject()
    layer = cities(project)
    dock = StudioDock(project)
    dock.studio.tick([layer.id()], True)
    dock.show()
    return project, layer, dock


def _row(form: FileForm, key: str) -> Setting:
    form.refresh()
    return next(r for r in form._page().rows if r.param.key == key)


def _type(row: Setting, text: str) -> None:
    line = row.editor.line
    line.setText(text)
    line.editingFinished.emit()


def test_a_setting_is_switched_typed_undone_and_restored() -> None:
    _, _, dock = _dock()
    form, studio = dock.project_tab.form, dock.studio
    row = _row(form, "map.maxZoom")
    row.switch.click()
    assert isinstance(row.editor, NumberEditor) and row.editor.isEnabled()
    _type(row, "12")
    assert content(studio.draft, PROFILE_FILE)["map"]["maxZoom"] == 12
    _type(row, "beaucoup")
    assert row.note.text() and content(studio.draft, PROFILE_FILE)["map"]["maxZoom"] == 12
    before = len(studio.session.past)
    _type(row, "12")
    assert len(studio.session.past) == before, "rien de neuf, rien à annuler"
    dock.undo.trigger()
    assert content(studio.draft, PROFILE_FILE)["map"].get("maxZoom") != 12
    dock.redo.trigger()
    row.switch.click()
    assert "maxZoom" not in content(studio.draft, PROFILE_FILE)["map"]
    dock.release()


def test_every_file_of_the_descriptor_has_a_form_drawn_in_time() -> None:
    _, _, dock = _dock()
    known, slow = load_descriptor(), []
    core_tab = dock.core_tab.files
    paths = [f"{CORE_DIR}/{core_tab.itemData(i)}.json" for i in range(core_tab.count())]
    paths += [module_path(name) for name in known.modules]
    for path in [PROFILE_FILE, *paths]:
        core = path.startswith(CORE_DIR)
        tab = dock.project_tab if path == PROFILE_FILE else dock.core_tab
        if not core and path != PROFILE_FILE:
            name = path.rsplit("/", 1)[1].removesuffix(".json")
            tab = dock.modules_tab
            items = [tab.list.item(i) for i in range(tab.list.count())]
            item = next(i for i in items if i.data(Qt.ItemDataRole.UserRole) == name)
            item.setCheckState(Qt.CheckState.Checked)
        dock.tabs.setCurrentWidget(tab)
        start = time.monotonic()
        if core:
            tab.files.setCurrentIndex(tab.files.findData(path.rsplit("/", 1)[1][:-5]))
        tab.form.advanced.setChecked(True)
        tab.form.deprecated.setChecked(True)
        tab.form.refresh()
        spent = time.monotonic() - start
        if spent > PATIENCE:
            slow.append((path, round(spent, 2)))
    assert not slow, slow
    dock.release()


def test_every_setting_can_be_switched_on_and_off() -> None:
    """Its first value shows in the field the descriptor gives, and none breaks the form."""
    _, _, dock = _dock()
    form = dock.project_tab.form
    form.advanced.setChecked(True)
    for path in [PROFILE_FILE, UI_FILE, VILLES]:
        form.show_file(path)
        form.refresh()
        for row in form._page().rows:
            if row.switch.isEnabled() and row.isVisibleTo(form):
                was = row.switch.isChecked()
                row.switch.click()
                row.switch.click()
                assert row.switch.isChecked() == was, f"{path} {row.param.key}"
                assert widget_for(row.param, first_value(row.param)) == row.param.widget
    dock.release()


def test_the_elements_of_a_collection() -> None:
    _, _, dock = _dock()
    studio, tab = dock.studio, dock.core_tab
    dock.tabs.setCurrentWidget(tab)
    tab.files.setCurrentIndex(tab.files.findData("ui"))
    row = _row(tab.form, "layerManagerConfig.sections")

    def labels() -> list[Any]:
        sections = content(studio.draft, UI_FILE)["layerManagerConfig"]["sections"]
        return [s.get("label") for s in sections]

    editor = row.editor
    assert isinstance(editor, CollectionEditor) and len(labels()) == 1
    first = labels()[0]
    editor.add.click()
    held = next(s for s, keys in editor._rows if keys == ["label"])
    held.switch.click()
    _type(held, "Nouvelle")
    assert labels() == [first, "Nouvelle"], labels()
    editor.up.click()
    assert labels() == ["Nouvelle", first] and editor.list.currentRow() == 0
    editor.remove.click()
    assert labels() == [first]
    for _ in range(4):
        dock.undo.trigger()
    assert labels()[0] == first and len(labels()) == 2, "un geste, un pas"
    dock.release()


def test_a_map_of_elements_asks_for_an_identifier() -> None:
    _, _, dock = _dock()
    studio, tab = dock.studio, dock.core_tab
    dock.tabs.setCurrentWidget(tab)
    tab.files.setCurrentIndex(tab.files.findData("basemaps"))
    row = next(r for r in tab.form._page().rows if r.param.collection == "map")
    if not row.switch.isChecked():
        row.switch.click()
    editor, path = row.editor, f"{CORE_DIR}/basemaps.json"
    count = editor.list.count()
    editor.add.click()
    assert row.note.text() and editor.list.count() == count, "sans identifiant, rien"
    editor.key.setText("fond")
    editor.add.click()
    held: Any = content(studio.draft, path)
    for key in row.param.key.split("."):
        held = held[key]
    assert "fond" in held and editor.list.count() == count + 1
    dock.release()


def test_the_settings_of_a_layer_use_the_fields_of_qgis() -> None:
    _, layer, dock = _dock()
    studio, tab = dock.studio, dock.layers_tab
    dock.tabs.setCurrentWidget(tab)
    tab.select(layer.id())
    tab.parts.setCurrentWidget(tab.form)
    tab.form.advanced.setChecked(True)
    title = _row(tab.form, "attributes.titleField")
    assert isinstance(title.editor, NameEditor)
    assert "properties.nom" in [title.editor.box.itemText(i) for i in range(3)]
    search = _row(tab.form, "searchable.fields")
    assert isinstance(search.editor, ChecklistEditor)
    tab.select(layer.id(), layer.styleManager().styles()[0])
    keys = {r.param.key: r for r in tab.form._page().rows}
    scale = _row(tab.form, next(k for k in keys if k.endswith("minScale")))
    assert isinstance(scale.editor.scale, QgsScaleWidget)
    color = next(r for r in keys.values() if r.param.widget == "color" and r.switch.isEnabled())
    if not color.switch.isChecked():
        color.switch.click()
    assert isinstance(color.editor, ColorEditor)
    _type(color, "#123456")
    held = next(iter(studio.draft.links.values())).styles[0].id
    path = f"layers/villes_a_voir/styles/{held}.json"
    assert "#123456" in str(content(studio.draft, path))
    dock.release()


def test_a_finding_leads_to_its_setting() -> None:
    _, _, dock = _dock()
    dock.go_to(error("range", PROFILE_FILE, ("map", "maxZoom")))
    assert dock.tabs.currentWidget() is dock.project_tab
    dock.go_to(error("enum", UI_FILE, ("layerManagerConfig", "sections", 0, "label")))
    assert dock.tabs.currentWidget() is dock.core_tab
    assert dock.core_tab.files.currentData() == "ui"
    dock.go_to(error("credit", VILLES, ("data", "attribution")))
    assert dock.tabs.currentWidget() is dock.layers_tab
    assert dock.layers_tab.parts.currentWidget() is dock.layers_tab.form
    path = "layers/villes_a_voir/styles/{}.json"
    path = path.format(next(iter(dock.studio.draft.links.values())).styles[0].id)
    dock.go_to(error("enum", path, ("styleRules", 1, "style", "color")))
    form = dock.layers_tab.form
    row = next(r for r in form._page().rows if r.param.key == "styleRules")
    color = next(s for s, keys in row.editor._rows if keys == ["style", "color"])
    view = form._page().area.viewport()
    wait(lambda: 0 <= color.mapTo(view, color.rect().topLeft()).y() < view.height())
    assert row.editor.list.currentRow() == 1
    dock.release()


def test_a_setting_of_each_tab_survives_the_project_and_goes_out() -> None:
    """The scenario M-4."""
    project, layer, dock = _dock()
    dock.studio.set_label("Réglée")
    row = _row(dock.project_tab.form, "map.maxZoom")
    row.switch.click()
    _type(row, "13")
    tab = dock.core_tab
    dock.tabs.setCurrentWidget(tab)
    tab.files.setCurrentIndex(tab.files.findData("ui"))
    dark = _row(tab.form, "ui.theme")
    dark.switch.click()
    modules = dock.modules_tab
    dock.tabs.setCurrentWidget(modules)
    item = next(
        i
        for i in (modules.list.item(n) for n in range(modules.list.count()))
        if i.data(Qt.ItemDataRole.UserRole) == "measure"
    )
    item.setCheckState(Qt.CheckState.Checked)
    layers = dock.layers_tab
    dock.tabs.setCurrentWidget(layers)
    layers.select(layer.id())
    layers.parts.setCurrentWidget(layers.form)
    credit = _row(layers.form, "data.attribution")
    credit.switch.click()
    _type(credit, "© Essai")
    wanted = {path: file.content for path, file in _files(dock).items()}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        kept = Path(folder) / "projet.qgz"
        assert project.write(str(kept))
        dock.release()
        again = QgsProject()
        assert again.read(str(kept))
        other = StudioDock(again)
        assert {p: f.content for p, f in _files(other).items()} == wanted
        done, failure = export(other.studio, Path(folder))
        assert failure is None, failure
        files = done.profile.documents
        assert files[PROFILE_FILE]["map"]["maxZoom"] == 13
        assert files[VILLES]["data"]["attribution"] == "© Essai"
        assert module_path("measure") in files
        other.release()
        again.clear()


def _files(dock: StudioDock) -> dict[str, Any]:
    class Held:
        def __init__(self, path: str) -> None:
            self.content = content(dock.studio.draft, path)

    return {path: Held(path) for path in dock.studio.draft.files}


def test_a_file_the_profile_lacks_can_be_added() -> None:
    """One no profile needs, as that of the mappings, shows only when the profile has it."""
    _, _, dock = _dock()
    tab, studio, path = dock.core_tab, dock.studio, f"{CORE_DIR}/features.json"
    dock.tabs.setCurrentWidget(tab)
    assert tab.files.findData("mapping") < 0 and not tab.add.isVisibleTo(tab)
    whole = studio.draft.files
    rest = {p: f for p, f in whole.items() if p != path}
    mapping = f"{CORE_DIR}/mapping.json"
    rest[mapping] = DraftFile(mapping, {})
    studio.execute(Command("essai", lambda d: replace(d, files=rest)))
    assert tab.files.findData("mapping") >= 0
    tab.files.setCurrentIndex(tab.files.findData("features"))
    assert tab.add.isVisibleTo(tab)
    tab.add.click()
    assert path in studio.draft.files and not tab.add.isVisibleTo(tab)
    dock.undo.trigger()
    dock.undo.trigger()
    assert not studio.check().errors
    dock.release()


def test_the_settings_of_geoleaf_4_have_their_fields() -> None:
    _, _, dock = _dock()
    dock.core_tab.files.setCurrentIndex(dock.core_tab.files.findData("ui"))
    form = dock.core_tab.form
    row = _row(form, "ui.openPanel")
    row.switch.click()
    _type(row, "layers")
    _row(form, "ui.showBars").switch.click()
    assert content(dock.studio.draft, UI_FILE)["ui"]["openPanel"] == "layers"
    assert not any("showPanelThemeToggle" in r.param.key for r in form._page().rows)
    for module, key in (("filter", "autoTaxonomies"), ("timeline", "showNow")):
        dock.studio.execute(add_module(module))
        dock.modules_tab.sync()
        dock.modules_tab.lead_to(module_path(module), f"/{key}")
        assert _row(dock.modules_tab.form, key).param.widget == "checkbox"
    assert not dock.studio.check().errors
    dock.release()


def test_a_menu_is_created_edited_by_the_names_of_its_functions_and_taken_away() -> None:
    _, _, dock = _dock()
    tab, studio = dock.core_tab, dock.studio
    dock.tabs.setCurrentWidget(tab)
    tab.files.setCurrentIndex(tab.files.findData("menu"))
    assert tab.note.isVisible() and tab.add.isVisible() and not tab.remove.isVisible()
    tab.add.click()
    assert content(studio.draft, MENU_FILE) == start_menu()
    assert tab.remove.isVisible() and not tab.add.isVisible()
    bottom = _row(tab.form, "bottom")
    assert isinstance(bottom.editor, CollectionEditor)
    names = [bottom.editor.list.item(i).text() for i in range(bottom.editor.list.count())]
    assert names == ["Timeline", "Table", "Elevation profile"]
    bottom.editor.add.click()
    chosen = next(row for row, keys in bottom.editor._rows if keys == ["function"]).editor
    assert isinstance(chosen, FunctionEditor) and chosen.box.currentIndex() == -1
    index = chosen.box.findText("Legend")
    chosen.box.setCurrentIndex(index)
    chosen.box.activated.emit(index)
    assert content(studio.draft, MENU_FILE)["bottom"][-1] == {"function": "legend.panel"}
    chosen.put("mon-greffon.panneau")
    assert chosen.box.currentText() == "mon-greffon.panneau", "une fonction inconnue reste lisible"
    tab.remove.click()
    assert MENU_FILE not in studio.draft.files and tab.note.isVisible()
    dock.undo.trigger()
    assert content(studio.draft, MENU_FILE)["bottom"][-1] == {"function": "legend.panel"}
