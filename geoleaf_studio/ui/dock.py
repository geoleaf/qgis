# SPDX-License-Identifier: GPL-2.0-or-later
"""The window: an undo bar over the tabs."""

from __future__ import annotations

from typing import Any

from qgis.core import QgsProject
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import QLabel, QTabWidget, QToolBar, QVBoxLayout, QWidget

from ..profile.findings import Issue
from ..profile.paths import CORE_DIR, PLUGINS_DIR, PROFILE_FILE
from ..profile.session import Step
from ..profile.validate import Validation
from .export_tab import ExportTab
from .layers_tab import LayersTab
from .project_tab import ProjectTab
from .settings_tabs import CoreTab, ModulesTab
from .studio import Studio
from .validation_tab import ValidationTab

TITLE = "GeoLeaf Studio"


class StudioDock(QgsDockWidget):  # type: ignore[misc]
    """Dockable; the shortcuts work while the window has the focus, never over those of QGIS."""

    def __init__(self, project: QgsProject, parent: QWidget | None = None) -> None:
        super().__init__(TITLE, parent)
        self.setObjectName("GeoLeafStudioDock")
        self.studio = Studio(project)
        self.project_tab = ProjectTab(self.studio)
        self.layers_tab = LayersTab(self.studio)
        self.core_tab = CoreTab(self.studio)
        self.modules_tab = ModulesTab(self.studio)
        self.validation_tab = ValidationTab(self.studio)
        self.export_tab = ExportTab(self.studio)
        body, bar, self.tabs = QWidget(), QToolBar(), QTabWidget()
        self.undo = self._action(bar, QKeySequence.StandardKey.Undo, self._undo)
        self.redo = self._action(bar, QKeySequence.StandardKey.Redo, self._redo)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.tabs.addTab(self.project_tab, self.tr("Project"))
        self.tabs.addTab(self.layers_tab, self.tr("Layers"))
        self.tabs.addTab(self.core_tab, self.tr("Map"))
        self.tabs.addTab(self.modules_tab, self.tr("Modules"))
        self.tabs.addTab(self.validation_tab, self.tr("Validation"))
        self.tabs.addTab(self.export_tab, self.tr("Export"))
        column = QVBoxLayout(body)
        for widget in (bar, self.notice, self.tabs):
            column.addWidget(widget)
        self.setWidget(body)
        self.studio.changed.connect(self._changed)
        self.studio.reset.connect(self._reset)
        self.validation_tab.opened.connect(self.go_to)
        self.export_tab.checked.connect(self._checked)
        self._reset()

    def _action(self, bar: QToolBar, key: QKeySequence.StandardKey, run: Any) -> QAction:
        action = QAction(bar)
        action.setShortcut(QKeySequence(key))
        action.triggered.connect(lambda *_: run())
        bar.addAction(action)
        return action

    def _typed(self) -> None:
        """Takes what is being typed: a toolbar button does not take the focus."""
        field = self.focusWidget()
        if field is not None:
            field.clearFocus()

    def _undo(self) -> None:
        self._typed()
        self.studio.undo()

    def _redo(self) -> None:
        self._typed()
        self.studio.redo()

    def release(self) -> None:
        """Stops listening to the project, and any export under way."""
        self.layers_tab.release()
        self.validation_tab.release()
        self.studio.release()

    def _checked(self, found: Validation, blocked: bool) -> None:
        """An export has checked the profile; what blocks it is shown at once."""
        self.validation_tab.show_findings(found)
        if blocked:
            self.tabs.setCurrentWidget(self.validation_tab)

    def go_to(self, issue: Issue) -> None:
        """Shows the setting a finding is about."""
        parts = issue.path.split("/")
        link = self.studio.draft.links.get(parts[1]) if parts[0] == "layers" else None
        if link is not None:
            styles = {s.id: s.name for s in link.styles} if "styles" in parts else {}
            self.tabs.setCurrentWidget(self.layers_tab)
            style = styles.get(parts[-1].removesuffix(".json"), "")
            self.layers_tab.lead_to(link.source, style, issue.pointer)
            return
        tabs: dict[str, CoreTab | ModulesTab] = {
            CORE_DIR: self.core_tab,
            PLUGINS_DIR: self.modules_tab,
        }
        tab = tabs.get("/".join(parts[:-1]))
        self.tabs.setCurrentWidget(tab or self.project_tab)
        if tab is not None:
            tab.lead_to(issue.path, issue.pointer)
        elif issue.path == PROFILE_FILE:
            self.project_tab.form.lead_to(issue.pointer)

    def _reset(self) -> None:
        self.validation_tab.reset()
        self.layers_tab.rebuild()
        text = self.tr("The settings kept in this project cannot be read; starting afresh.")
        self.notice.setText(text)
        self.notice.setVisible(self.studio.unreadable)
        self._changed()

    def _changed(self) -> None:
        self.project_tab.sync()
        self.layers_tab.sync()
        self.core_tab.sync()
        self.modules_tab.sync()
        self.validation_tab.outdate()
        session = self.studio.session
        self._show(self.undo, self.tr("Undo"), session.past[-1:])
        self._show(self.redo, self.tr("Redo"), session.future[:1])

    def _show(self, action: QAction, verb: str, steps: tuple[Step, ...]) -> None:
        action.setEnabled(bool(steps))
        what = self._gesture(steps[0]) if steps else ""
        action.setText(verb)
        action.setToolTip(f"{verb} — {what}" if what else verb)

    def _gesture(self, step: Step) -> str:
        names = {
            "tick": self.tr("layers ticked"),
            "untick": self.tr("layers unticked"),
            "put-layer": self.tr("settings of a layer"),
            "remove-layer": self.tr("layers unticked"),
            "rename": self.tr("name of the profile"),
            "set": self.tr("{key} set"),
            "switch-off": self.tr("{key} switched off"),
            "restore": self.tr("{key} back to its first value"),
            "add-module": self.tr("module {name} added"),
            "remove-module": self.tr("module {name} removed"),
            "add-file": self.tr("file added"),
        }
        given = step.command.names
        key = given.get("key", "").lstrip("/").replace("/", ".")
        text = str(names.get(step.command.label, ""))
        return text.format(key=key, name=given.get("name", ""))
