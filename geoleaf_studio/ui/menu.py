# SPDX-License-Identifier: GPL-2.0-or-later
"""The functions of the menu, by the name the map gives them."""

from __future__ import annotations

from typing import Any

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import QComboBox

from ..profile.menu import menu_functions
from .editors import Editor


class FunctionText(QObject):  # type: ignore[misc]
    """Names each function, as the interface of GeoLeaf does."""

    def known(self) -> dict[str, str]:
        return {
            "routing.panel": self.tr("Route"),
            "geocoding.search": self.tr("Address search"),
            "core.layers": self.tr("Layers"),
            "legend.panel": self.tr("Legend"),
            "filter.panel": self.tr("Filters"),
            "map-access.list": self.tr("Map entities"),
            "measure.tool": self.tr("Measure"),
            "isochrone.tool": self.tr("Isochrones"),
            "editor.draw": self.tr("Draw"),
            "permalink.share": self.tr("Share view"),
            "print.panel": self.tr("Print"),
            "editor.export": self.tr("Export this session"),
            "position-share.panel": self.tr("Share my position"),
            "offline-ui.cache": self.tr("Offline cache"),
            "studio.panel": self.tr("Studio"),
            "timeline.bar": self.tr("Timeline"),
            "table.panel": self.tr("Table"),
            "elevation-profile.panel": self.tr("Elevation profile"),
            "profile-switcher.choice": self.tr("Profile"),
            "language-switcher.choice": self.tr("Language"),
            "theme-palette.choice": self.tr("Accent colour"),
            "theme-toggle.switch": self.tr("Light or dark theme"),
            "connector.account": self.tr("Sign in"),
            "pwa.install": self.tr("Install"),
        }

    def title(self, element: dict[str, Any], fallback: str) -> str:
        """What an entry of the menu is called in a list; `fallback` for any other element."""
        if element.get("separator") is True:
            return str(self.tr("Separator"))
        name = element.get("function")
        return self.known().get(name, name) if isinstance(name, str) and name else fallback


class FunctionEditor(Editor):
    """A function of the menu, chosen by its name. One the plugin does not know stays offered."""

    def __init__(self) -> None:
        self.box = QComboBox()
        super().__init__(self.box)
        names = FunctionText().known()
        for function in menu_functions():
            self.box.addItem(names.get(function.id, function.name), function.id)
        self._known = self.box.count()
        self.box.activated.connect(lambda i: self._say(self.box.itemData(i)))

    def _show(self, value: Any) -> None:
        while self.box.count() > self._known:
            self.box.removeItem(self._known)
        if isinstance(value, str) and value and self.box.findData(value) < 0:
            self.box.addItem(value, value)
        self.box.setCurrentIndex(self.box.findData(value) if value else -1)
