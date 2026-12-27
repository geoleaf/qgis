# SPDX-License-Identifier: GPL-2.0-or-later
"""What an export will change in the profile it replaces, in words."""

from __future__ import annotations

from collections.abc import Sequence

from qgis.PyQt.QtCore import QObject

from ..profile.changes import ADDED, REMOVED, Change
from ..profile.paths import README_FILE
from .studio import Foreseen

_FILES, _KEYS = 10, 4


class ChangeText(QObject):  # type: ignore[misc]
    """One line per file, the settings that differ named."""

    def lines(self, found: Foreseen) -> list[str]:
        """The summary shown before anything is written."""
        out = []
        moved = [name for name in found.moved if name != README_FILE]
        if README_FILE in found.moved:
            out.append(
                str(
                    self.tr(
                        "README.md holds something else than the plugin writes: it is replaced."
                    )
                )
            )
        if moved:
            text = self.tr(
                "It was changed elsewhere since it was last written or opened from here ({files}). "
                "Those changes would be lost: open it first to keep them."
            )
            more = " …" if len(moved) > _KEYS else ""
            out.append(str(text).format(files=", ".join(moved[:_KEYS]) + more))
        if found.final:
            text = self.tr(
                "This is the profile you opened: once its data is replaced, what you did before "
                "can no longer be undone."
            )
            out.append(str(text))
        if not found.changes:
            return [
                *out,
                str(self.tr("No setting and no style changes; the data is written again.")),
            ]
        title = str(self.tr("What changes, besides the data:"))
        return [*out, "\n".join([title, *self.listed(found.changes)])]

    def listed(self, changes: Sequence[Change]) -> list[str]:
        """One line per file, the first ones only."""
        shown = [self._line(c) for c in changes[:_FILES]]
        left = len(changes) - _FILES
        if left > 0:
            shown.append(str(self.tr("… and {count} more file(s)")).format(count=left))
        return shown

    def _line(self, change: Change) -> str:
        if change.kind == ADDED:
            return f"+ {change.path}"
        if change.kind == REMOVED:
            return f"− {change.path}"
        keys = [k.lstrip("/").replace("/", ".") for k in change.keys]
        more = f" … +{len(keys) - _KEYS}" if len(keys) > _KEYS else ""
        named = f" : {', '.join(keys[:_KEYS])}{more}" if keys else ""
        return f"• {change.path}{named}"
