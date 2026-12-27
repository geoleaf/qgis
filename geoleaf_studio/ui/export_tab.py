# SPDX-License-Identifier: GPL-2.0-or-later
"""The Export tab: where the profile goes, how far it is, what was not carried over."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..output.folder import FolderMissingError, TargetExistsError
from ..profile.compile import ProfileInvalidError
from ..profile.spec import LayerSpec
from ..reader.data import CancelledError, DataWriteError
from ..reader.layers import LayerMissingError
from ..reader.task import Exported
from .losses import LossText
from .studio import NothingTickedError, Studio

FGB_CEILING = 50 * 1024 * 1024
"""What the plugin of GeoLeaf reads at most of a FlatGeobuf file."""


class ExportTab(QWidget):  # type: ignore[misc]
    """Exports in the background: QGIS stays usable, and the export can be cancelled."""

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.button = QPushButton(self.tr("Export the profile"))
        self.button.setObjectName("ExportButton")
        self.stop = QPushButton(self.tr("Cancel"))
        self.stop.setObjectName("CancelButton")
        self.progress = QProgressBar()
        self.report = QLabel()
        self.report.setWordWrap(True)
        self.report.setTextFormat(Qt.TextFormat.PlainText)
        self.report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.report.setAlignment(Qt.AlignmentFlag.AlignTop)
        form, line, column = QFormLayout(), QHBoxLayout(), QVBoxLayout(self)
        form.addRow(self.tr("Folder"), self.folder)
        line.addWidget(self.button)
        line.addWidget(self.stop)
        column.addLayout(form)
        column.addLayout(line)
        column.addWidget(self.progress)
        column.addWidget(self.report, 1)
        self.button.clicked.connect(self.export)
        self.stop.clicked.connect(studio.cancel)
        self._running(False)

    def _running(self, on: bool) -> None:
        self.button.setEnabled(not on)
        self.stop.setEnabled(on)
        self.progress.setVisible(on)
        self.progress.setValue(0)

    def export(self, *_: Any) -> None:
        """Starts the export, or says why it cannot start."""
        if not self.folder.filePath():
            self.report.setText(self.tr("Choose a destination folder."))
            return
        title = self.tr("GeoLeaf profile “{name}”").format(name=self._studio.label())
        try:
            task = self._studio.export(Path(self.folder.filePath()), title, self._done)
        except (NothingTickedError, LayerMissingError) as error:
            self.report.setText(self._explain(error))
            return
        self.report.setText(self.tr("Export under way…"))
        self._running(True)
        task.progressChanged.connect(self._advance)

    def _advance(self, share: float) -> None:
        self.progress.setValue(round(share))

    def _done(self, result: Exported | None, error: Exception | None) -> None:
        self._running(False)
        if result is None:
            self.report.setText(self._explain(error or CancelledError()))
            return
        lines = [self.tr("Profile written: {folder}").format(folder=result.path)]
        for asset in result.profile.assets.values():
            dropped = (asset.summary or {}).get("dropped")
            if dropped:
                text = self.tr("{file}: {count} feature(s) left out, not placeable in degrees")
                lines.append(text.format(file=asset.path, count=dropped))
            if asset.path.endswith(".fgb") and asset.size > FGB_CEILING:
                text = self.tr(
                    "{file}: over 50 MB, GeoLeaf will not load it; keep fewer attributes"
                )
                lines.append(text.format(file=asset.path))
        self.report.setText("\n".join([*lines, *self._losses(self._studio.specs, result)]))

    def _explain(self, error: Exception) -> str:
        if isinstance(error, ProfileInvalidError):
            first = error.validation.errors[0]
            return str(self.tr("GeoLeaf would refuse this profile, at {where}: {reason}")).format(
                where=f"{first.path}{first.pointer}", reason=f"{first.key} {first.detail}".rstrip()
            )
        if isinstance(error, DataWriteError):
            return str(self.tr("The data of “{layer}” could not be written: {reason}")).format(
                layer=error.layer, reason=error.reason
            )
        known = {
            NothingTickedError: self.tr("No layer is ticked."),
            CancelledError: self.tr("Export cancelled: nothing was written."),
            LayerMissingError: self.tr("The layer “{0}” is no longer readable in the project."),
            FolderMissingError: self.tr("Folder not found: {0}"),
            TargetExistsError: self.tr("The folder already exists: {0}"),
        }
        text = known.get(type(error), self.tr("The export failed: {0}"))
        return str(text).format(error)

    def _losses(self, layers: list[LayerSpec], result: Exported) -> list[str]:
        """What was left behind, by layer and by style."""
        lines, texts = [], LossText(self)
        for layer in layers:
            for style in layer.styles:
                found = texts.of([*style.lost, *result.lost.get((layer.id, style.id), ())])
                if found:
                    title = self.tr("{layer}, style {style}:")
                    lines.append(title.format(layer=layer.label, style=style.label))
                    lines += [f"  • {text}" for text in found]
        if not lines:
            return [str(self.tr("Everything was carried over."))]
        return [str(self.tr("Not carried over:")), *lines]
