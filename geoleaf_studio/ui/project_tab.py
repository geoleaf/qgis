# SPDX-License-Identifier: GPL-2.0-or-later
"""The Project tab: what the profile is called, and how its map opens."""

from __future__ import annotations

from typing import Any

from qgis.PyQt.QtWidgets import QFormLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ..profile.paths import PROFILE_FILE
from .file_form import FileForm
from .studio import Studio


class ProjectTab(QWidget):  # type: ignore[misc]
    """Names the profile, shows the folder name that follows from it, then `profile.json`."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.name = QLineEdit()
        self.name.setObjectName("ProfileName")
        self.name.editingFinished.connect(self._named)
        self.identifier = QLabel()
        self.form = FileForm(studio)
        head = QFormLayout()
        head.addRow(self.tr("Name"), self.name)
        head.addRow(self.tr("Identifier"), self.identifier)
        column = QVBoxLayout(self)
        column.addLayout(head)
        column.addWidget(self.form, 1)
        self.form.show_file(PROFILE_FILE)

    def sync(self, *_: Any) -> None:
        """Shows the draft as it stands."""
        self.name.setText(self._studio.label())
        self.identifier.setText(self._studio.draft.id)

    def _named(self) -> None:
        self._studio.set_label(self.name.text())
        self.sync()
