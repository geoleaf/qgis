# SPDX-License-Identifier: GPL-2.0-or-later
"""Remembers how each profile was when it was last written or opened from here.

It is kept in the settings of QGIS on this computer, since an export must not touch the project. A
mark is the name of a bundle: it follows from the content of the profile.
"""

from __future__ import annotations

import json
from pathlib import Path

from qgis.core import QgsSettings

_KEY = "geoleaf_studio/marks"
_KEPT = 50


class Marks:
    """The last profiles written or opened, by path."""

    def _read(self) -> dict[str, str]:
        try:
            held = json.loads(str(QgsSettings().value(_KEY) or "{}"))
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in held.items()} if isinstance(held, dict) else {}

    def of(self, path: Path) -> str:
        """The mark of a profile, empty when it was never seen from here."""
        return self._read().get(str(path), "")

    def put(self, path: Path, mark: str) -> None:
        held = {k: v for k, v in self._read().items() if k != str(path)}
        kept = [*held.items(), (str(path), mark)][-_KEPT:]
        QgsSettings().setValue(_KEY, json.dumps(dict(kept)))
