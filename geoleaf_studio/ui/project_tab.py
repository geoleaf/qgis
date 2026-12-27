# SPDX-License-Identifier: GPL-2.0-or-later
"""The Project tab: what the profile is called."""

from __future__ import annotations

from typing import Any

from qgis.PyQt.QtWidgets import QFormLayout, QLabel, QLineEdit, QWidget

from .studio import Studio


class ProjectTab(QWidget):  # type: ignore[misc]
    """Names the profile, and shows the folder name that follows from it."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.name = QLineEdit()
        self.name.setObjectName("ProfileName")
        self.name.editingFinished.connect(self._named)
        self.identifier = QLabel()
        form = QFormLayout(self)
        form.addRow(self.tr("Name"), self.name)
        form.addRow(self.tr("Identifier"), self.identifier)

    def sync(self, *_: Any) -> None:
        """Shows the draft as it stands."""
        self.name.setText(self._studio.label())
        self.identifier.setText(self._studio.draft.id)

    def _named(self) -> None:
        self._studio.set_label(self.name.text())
        self.sync()
