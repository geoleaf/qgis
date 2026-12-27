# SPDX-License-Identifier: GPL-2.0-or-later
"""The Validation tab: what GeoLeaf would refuse, what it would show badly, and where to act."""

from __future__ import annotations

from html import escape
from typing import Any

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QHeaderView,
    QLabel,
    QPushButton,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..profile.findings import Issue, Severity
from ..profile.validate import Validation
from ..reader.layers import LayerMissingError
from .issues import IssueText
from .studio import NothingTickedError, Studio

_ISSUE = Qt.ItemDataRole.UserRole


def tip(text: str) -> str:
    """A tooltip that shows a text as it is: Qt reads as HTML what looks like it."""
    return f"<p>{escape(text)}</p>"


class ValidationTab(QWidget):  # type: ignore[misc]
    """Lists the findings, errors first. `opened` carries the one the user wants to act on."""

    opened = pyqtSignal(object)

    def __init__(self, studio: Studio) -> None:
        super().__init__()
        self._studio = studio
        self._checked = False
        studio.project.dirtySet.connect(self.outdate)
        self.button = QPushButton(self.tr("Check the profile"))
        self.button.setObjectName("CheckButton")
        self.summary = QLabel(self.tr("Not checked yet."))
        self.summary.setWordWrap(True)
        self.list = QTreeWidget()
        self.list.setObjectName("IssueList")
        self.list.setAccessibleName(self.tr("Findings"))
        self.list.setHeaderLabels([self.tr("Finding"), self.tr("Where")])
        self.list.setRootIsDecorated(False)
        self.list.setWordWrap(True)
        self.list.setUniformRowHeights(False)
        header = self.list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.go = QPushButton(self.tr("Show the setting"))
        self.go.setObjectName("GoButton")
        self.go.setEnabled(False)
        column = QVBoxLayout(self)
        column.addWidget(self.button)
        column.addWidget(self.summary)
        column.addWidget(self.list, 1)
        column.addWidget(self.go)
        self.button.clicked.connect(self.check)
        self.go.clicked.connect(self._open)
        self.list.itemActivated.connect(self._open)
        self.list.currentItemChanged.connect(lambda now, _: self.go.setEnabled(now is not None))

    def check(self, *_: Any) -> None:
        """Checks what an export would write now."""
        try:
            self.show_findings(self._studio.check())
        except (NothingTickedError, LayerMissingError) as error:
            self.list.clear()
            missing = self.tr("The layer “{0}” is no longer readable in the project.")
            nothing = self.tr("No layer is ticked.")
            self.summary.setText(
                missing.format(error) if isinstance(error, LayerMissingError) else nothing
            )

    def show_findings(self, found: Validation) -> None:
        self.list.clear()
        texts, icons = IssueText(self), self.style()
        look = {
            Severity.ERROR: icons.standardIcon(QStyle.StandardPixmap.SP_MessageBoxCritical),
            Severity.WARNING: icons.standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning),
        }
        named = {Severity.ERROR: self.tr("Error"), Severity.WARNING: self.tr("Warning")}
        for issue in [*found.errors, *found.warnings]:
            text = texts.of(issue)
            row = QTreeWidgetItem(self.list, [text, self._where(issue)])
            row.setIcon(0, look[issue.severity])
            row.setToolTip(0, tip(f"{named[issue.severity]} — {text}"))
            row.setToolTip(1, tip(f"{issue.path}{issue.pointer}"))
            row.setData(0, _ISSUE, issue)
            row.setData(0, Qt.ItemDataRole.AccessibleTextRole, f"{named[issue.severity]} : {text}")
        counts = self.tr("Errors: {errors}. Warnings: {warnings}.").format(
            errors=len(found.errors), warnings=len(found.warnings)
        )
        verdict = self.tr("The profile can go out.")
        if found.errors:
            verdict = self.tr("The errors block the export.")
        lines = [f"{counts} {verdict}"]
        if not self._studio.draft.assets:
            lines.append(self.tr("The values in the data are checked by the export."))
        self.summary.setText("\n".join(lines))
        self._checked = True

    def outdate(self) -> None:
        """The profile has changed since: the findings may no longer hold."""
        if self._checked:
            self.summary.setText(self.tr("The profile has changed since this check."))

    def release(self) -> None:
        """Stops listening to the project."""
        self._studio.project.dirtySet.disconnect(self.outdate)

    def reset(self) -> None:
        self._checked = False
        self.list.clear()
        self.summary.setText(self.tr("Not checked yet."))

    def _where(self, issue: Issue) -> str:
        parts = issue.path.split("/")
        if parts[0] != "layers":
            return parts[-1].removesuffix(".json")
        names = {spec.id: spec for spec in self._studio.specs}
        spec = names.get(parts[1])
        label = spec.label if spec else parts[1]
        styles = {s.id: s.label for s in spec.styles} if spec else {}
        style = styles.get(parts[-1].removesuffix(".json")) if "styles" in parts else None
        return f"{label} › {style}" if style else label

    def _open(self, *_: Any) -> None:
        row = self.list.currentItem()
        if row is not None:
            self.opened.emit(row.data(0, _ISSUE))
