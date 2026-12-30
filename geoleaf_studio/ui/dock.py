# SPDX-License-Identifier: GPL-2.0-or-later
"""The window: an undo bar over the tabs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsProject
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..profile.compile import ProfileInvalidError
from ..profile.findings import Issue
from ..profile.paths import CORE_DIR, PLUGINS_DIR, PROFILE_FILE
from ..profile.session import Step
from ..profile.validate import Validation
from .export_tab import ExportTab
from .layers_tab import LayersTab
from .opening import OpeningText, Welcome, open_profile
from .preview import Preview, PreviewText
from .project_tab import ProjectTab
from .settings_tabs import CoreTab, ModulesTab
from .studio import Studio
from .validation_tab import ValidationTab, tip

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
        self._opener(bar)
        preview = self._previewer(bar)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.notice.setWordWrap(True)
        self.tabs.addTab(self.project_tab, self.tr("Project"))
        self.tabs.addTab(self.layers_tab, self.tr("Layers"))
        self.tabs.addTab(self.core_tab, self.tr("Map"))
        self.tabs.addTab(self.modules_tab, self.tr("Modules"))
        self.tabs.addTab(self.validation_tab, self.tr("Validation"))
        self.tabs.addTab(self.export_tab, self.tr("Export"))
        column = QVBoxLayout(body)
        for widget in (bar, self.notice, preview, self.tabs):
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

    def _opener(self, bar: QToolBar) -> None:
        """The button that opens a profile, or starts a new one."""
        button, menu = QToolButton(), QMenu(self)
        button.setText(self.tr("Profile"))
        button.setObjectName("ProfileButton")
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu.addAction(self.tr("Open a folder…")).triggered.connect(self._pick_folder)
        menu.addAction(self.tr("Open a zip archive…")).triggered.connect(self._pick_archive)
        menu.addAction(self.tr("Start a new one")).triggered.connect(self._start_afresh)
        button.setMenu(menu)
        bar.addWidget(button)

    def _previewer(self, bar: QToolBar) -> QWidget:
        """The button of the preview, and the line that says how it goes."""
        self.preview, self.agrees = Preview(self.studio), self._ask
        button = QToolButton()
        button.setText(self.tr("Preview"))
        button.setObjectName("PreviewButton")
        button.setToolTip(self.tr("See the map in the browser, with the data as it is now"))
        button.clicked.connect(self.show_preview)
        bar.addWidget(button)
        line, self.preview_note, stop = QWidget(), QLabel(), QToolButton()
        self.preview_note.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview_note.setWordWrap(True)
        stop.setText(self.tr("Close the preview"))
        stop.setObjectName("ClosePreview")
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.preview_note, 1)
        row.addWidget(stop, 0, Qt.AlignmentFlag.AlignTop)
        line.setVisible(False)
        stop.clicked.connect(self.preview.close)
        self.preview.changed.connect(self._previewed)
        self.preview.refused.connect(self._preview_refused)
        return line

    def show_preview(self, *_: Any) -> None:
        """Opens the preview; the engine is downloaded the first time, if the user agrees."""
        self._typed()
        text = PreviewText(self)
        if self.preview.engine.is_ready() or self.agrees(text.question(self.preview.engine)):
            self._say("")
            self.preview.show()

    def _ask(self, question: str) -> bool:
        buttons = QMessageBox.StandardButton
        choice = QMessageBox.question(self, self.tr("Preview"), question, buttons.Yes | buttons.No)
        return bool(choice == buttons.Yes)

    def _previewed(self) -> None:
        text = PreviewText(self).state(self.preview)
        self.preview_note.setText(text)
        self.preview_note.parentWidget().setVisible(bool(text))

    def _preview_refused(self, error: Exception) -> None:
        """The setting that blocks the preview is shown; the page keeps the last map."""
        self._say(PreviewText(self).refusal(error) or self.export_tab.explain(error))
        if isinstance(error, ProfileInvalidError):
            self._checked(error.validation, True)

    def _pick_folder(self, *_: Any) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self.tr("Folder of the profile"))
        if chosen:
            self.open_profile(Path(chosen))

    def _pick_archive(self, *_: Any) -> None:
        kinds = self.tr("Zip archives (*.zip)")
        chosen, _kind = QFileDialog.getOpenFileName(
            self, self.tr("Archive of the profile"), "", kinds
        )
        if chosen:
            self.open_profile(Path(chosen))

    def _start_afresh(self, *_: Any) -> None:
        self._typed()
        self.studio.start_afresh()
        self._say("")

    def open_profile(self, path: Path) -> None:
        """Opens a profile; the window says how it went."""
        self._typed()
        if self.studio.is_busy():
            self._say(self.tr("An export or an opening is under way."))
            return
        self._say(self.tr("Opening {path}…").format(path=path))
        text = OpeningText(self)

        def done(found: Welcome | None, error: Exception | None) -> None:
            self._say(text.welcome(found) if found else text.refused(error))
            if found:
                self.tabs.setCurrentWidget(self.layers_tab)

        open_profile(self.studio, path, self.tr("Opening a GeoLeaf profile"), done)

    def _say(self, text: str) -> None:
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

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
        self.preview.release()
        self.export_tab.release()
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
        if parts[0] == "layers" and parts[1] in self.studio.untied():
            self.tabs.setCurrentWidget(self.layers_tab)
            self.layers_tab.lead_to_file(parts[1], issue.path, issue.pointer)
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
        self._say(text if self.studio.unreadable else "")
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
        action.setToolTip(tip(f"{verb} — {what}" if what else verb))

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
            "open": self.tr("profile {name} opened"),
            "new": self.tr("new profile"),
            "tie": self.tr("layer tied to “{name}”"),
            "untie": self.tr("layer left as in the profile"),
            "add-file": self.tr("file added"),
            "remove-file": self.tr("file removed"),
        }
        given = step.command.names
        key = given.get("key", "").lstrip("/").replace("/", ".")
        text = str(names.get(step.command.label, ""))
        return text.format(key=key, name=given.get("name", ""))
