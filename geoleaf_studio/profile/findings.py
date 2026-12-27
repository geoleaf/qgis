# SPDX-License-Identifier: GPL-2.0-or-later
"""What validation says: a cause, a file, a key. The window puts it into words."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from .pointer import format_pointer

_MAX_DETAIL = 256
_UNSEEN = frozenset({"Cf", "Cs", "Co"})


class Severity(Enum):
    """An error blocks the export; a warning is shown and lets it through."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Issue:
    """One thing found. `key` is the cause, `detail` what the message names, never a secret."""

    severity: Severity
    key: str
    path: str
    pointer: str = ""
    detail: str = ""


def plain(text: str) -> str:
    """A name read from a file, fit to be shown: no invisible character, not too long."""
    shown = "".join(
        " " if unicodedata.category(c) == "Cc" or c in "\u2028\u2029" else c
        for c in text[: _MAX_DETAIL * 16]
        if unicodedata.category(c) not in _UNSEEN
    )
    return f"{shown[: _MAX_DETAIL - 1]}…" if len(shown) > _MAX_DETAIL else shown


def error(key: str, path: str, keys: Sequence[str | int] = (), detail: object = "") -> Issue:
    return Issue(Severity.ERROR, key, path, format_pointer(keys), plain(str(detail)))


def warning(key: str, path: str, keys: Sequence[str | int] = (), detail: object = "") -> Issue:
    return Issue(Severity.WARNING, key, path, format_pointer(keys), plain(str(detail)))
