# SPDX-License-Identifier: GPL-2.0-or-later
"""What the plugin looks at beyond the studio, before a profile leaves this computer: a path of its
disk, which names its user and leads nowhere on the web, and a layer that credits no one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import replace
from typing import Any

from .compile import Compiled, ProfileInvalidError, validate_draft, write_out
from .descriptor import Descriptor
from .draft import DataAsset, Draft
from .findings import Issue, error, warning
from .json_text import Json, as_object
from .paths import LAYERS_DIR
from .url_policy import has_user_info
from .validate import Validation

_LOCAL = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?!/)"  # C:\ or C:/
    r"|(?<!\\)\\\\[\w.$-]+\\"  # \\server\
    r"|\bfile:/"
    r"|(?<![\w.:/~-])~?/(?:home|Users|Volumes|mnt|media|root|private)/[^/\s]"
)
PRIVATE = "private"
"""Where the summary of a data file counts the values that should not go out, by attribute."""
_CONFIG_DEPTH = 3


def is_private(text: str) -> bool:
    """Whether a value of the data says what should stay here: a path, a password."""
    return ("/" in text and has_user_info(text.strip())) or holds_a_path(text)


def holds_a_path(text: str) -> bool:
    """Whether a text names a place on a disk."""
    return bool(_LOCAL.search(text))


def _strings(value: Any, keys: tuple[str | int, ...] = ()) -> Iterator[tuple[str, tuple[Any, ...]]]:
    if isinstance(value, str):
        yield value, keys
    elif isinstance(value, dict):
        for key, held in value.items():
            yield str(key), (*keys, key)
            yield from _strings(held, (*keys, key))
    elif isinstance(value, list):
        for rank, held in enumerate(value):
            yield from _strings(held, (*keys, rank))


def check_paths(documents: Mapping[str, Json], assets: Mapping[str, DataAsset]) -> list[Issue]:
    """The paths of this computer: refused in a document, pointed out in the data."""
    found = [
        error("local-path", path, keys)
        for path, document in documents.items()
        for text, keys in _strings(document)
        if holds_a_path(text)
    ]
    for asset in assets.values():
        counts = as_object((asset.summary or {}).get(PRIVATE))
        found += [
            warning("local-path-data", asset.path, (field,), count)
            for field, count in counts.items()
        ]
    return list(dict.fromkeys(found))


def check_credits(documents: Mapping[str, Json]) -> list[Issue]:
    """The layers that do not say where their data comes from."""
    return [
        warning("credit", path, ("data", "attribution"), document.get("label", ""))
        for path, document in documents.items()
        if path.startswith(f"{LAYERS_DIR}/")
        and path.count("/") == _CONFIG_DEPTH - 1
        and not as_object(document.get("data")).get("attribution")
    ]


def _advise(documents: Mapping[str, Json], assets: Mapping[str, DataAsset]) -> list[Issue]:
    return [*check_paths(documents, assets), *check_credits(documents)]


def judged(draft: Draft, descriptor: Descriptor) -> Validation:
    """Every finding on a draft, those of the studio and those of the plugin."""
    found = validate_draft(draft, descriptor)
    return Validation((*found.issues, *_advise(write_out(draft, descriptor), draft.assets)))


def released(profile: Compiled) -> Compiled:
    """The profile with every finding on it; one with an error does not go out."""
    advice = _advise(profile.documents, profile.assets)
    validation = Validation((*profile.validation.issues, *advice))
    if validation.errors:
        raise ProfileInvalidError(validation)
    return replace(profile, validation=validation)
