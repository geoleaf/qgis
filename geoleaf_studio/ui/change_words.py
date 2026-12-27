# SPDX-License-Identifier: GPL-2.0-or-later
"""What an export will change in the profile it replaces, in words."""

from __future__ import annotations

from qgis.PyQt.QtCore import QObject

from ..profile.changes import ADDED, REMOVED, Change
from .studio import Foreseen

_FILES, _KEYS = 10, 4


class ChangeText(QObject):  # type: ignore[misc]
    """One line per file, the settings that differ named."""

    def lines(self, found: Foreseen) -> list[str]:
        """The summary shown before anything is written."""
        out = []
        if found.moved:
            out.append(
                str(
                    self.tr(
                        "It was changed elsewhere since it was last written or opened from here. "
                        "Those changes would be lost: open it first to keep them."
                    )
                )
            )
        if not found.changes:
            return [
                *out,
                str(self.tr("No setting and no style changes; the data is written again.")),
            ]
        shown = [self._line(c) for c in found.changes[:_FILES]]
        left = len(found.changes) - _FILES
        if left > 0:
            shown.append(str(self.tr("… and {count} more file(s)")).format(count=left))
        title = str(self.tr("What changes, besides the data:"))
        return [*out, "\n".join([title, *shown])]

    def _line(self, change: Change) -> str:
        if change.kind == ADDED:
            return f"+ {change.path}"
        if change.kind == REMOVED:
            return f"− {change.path}"
        keys = [k.lstrip("/").replace("/", ".") for k in change.keys]
        more = f" … +{len(keys) - _KEYS}" if len(keys) > _KEYS else ""
        return f"• {change.path} : {', '.join(keys[:_KEYS])}{more}"
