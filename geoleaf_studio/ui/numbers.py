# SPDX-License-Identifier: GPL-2.0-or-later
"""Numbers as the language of the window writes them, which may not be that of the system."""

from __future__ import annotations

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QLocale


def size_text(size: int) -> str:
    """A number of bytes, in the unit that suits it."""
    return str(QLocale(QgsApplication.locale()).formattedDataSize(size))
