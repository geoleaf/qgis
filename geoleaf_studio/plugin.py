# SPDX-License-Identifier: GPL-2.0-or-later
"""The life of the plugin in QGIS: what it adds, and takes away."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication, QgsProject
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QAction, QIcon

from .ui.dock import TITLE, StudioDock

_HERE = Path(__file__).resolve().parent


class GeoLeafStudio:
    """The plugin QGIS loads. What `initGui` and `show` add, `unload` removes."""

    def __init__(self, iface: Any) -> None:
        self._iface = iface
        self._action: QAction | None = None
        self._translator: QTranslator | None = None
        self.dock: StudioDock | None = None

    def initGui(self) -> None:
        """Adds the translation and the menu entry."""
        translator = QTranslator()
        language = QgsApplication.locale()[:2]
        if translator.load(str(_HERE / "i18n" / f"geoleaf_studio_{language}.qm")):
            QCoreApplication.installTranslator(translator)
            self._translator = translator
        self._action = QAction(QIcon(str(_HERE / "icon.png")), TITLE, self._iface.mainWindow())
        self._action.triggered.connect(self.show)
        self._iface.addPluginToWebMenu(TITLE, self._action)

    def show(self, *_: Any) -> None:
        """Opens the window, created at the first call."""
        if self.dock is None:
            self.dock = StudioDock(QgsProject.instance(), self._iface.mainWindow())
            self._iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.show()

    def unload(self) -> None:
        """Removes everything the plugin added to QGIS."""
        if self._action is not None:
            self._iface.removePluginWebMenu(TITLE, self._action)
            self._action.deleteLater()
            self._action = None
        if self.dock is not None:
            self.dock.release()
            self._iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator = None
