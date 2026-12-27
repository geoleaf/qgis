# SPDX-License-Identifier: GPL-2.0-or-later
"""What the plugin looks at beyond the studio, before a profile leaves this computer: a password,
a path of its disk, which names its user and leads nowhere on the web, a layer that credits no one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import replace
from html import unescape
from typing import Any

from .compile import Compiled, ProfileInvalidError, validate_draft, write_out
from .descriptor import Descriptor
from .draft import DataAsset, Draft
from .findings import Issue, error, warning
from .json_text import Json, as_list, as_object
from .paths import BASEMAPS_FILE, LAYERS_DIR
from .url_policy import carries_key, mask_url, may_hold_secret, secret_names
from .validate import Validation

_LOCAL = re.compile(
    # A backslash is doubled in the text of a JSON value.
    r"(?<![A-Za-z0-9])[A-Za-z]:(?:\\{1,2}|/)[^\\/\s]"  # C:\ or C:/
    r"|(?<!\\)(?:\\\\){1,2}[\w.$-]+\\{1,2}\w"  # \\server\share
    r"|\bfile:/"
    r"|%[A-Za-z_]{4,}%[\\/]"
    r"|(?<![\w./])~/\w"
    r"|(?<![\w.:/~=-])/(?:home|Users|mnt/[a-z])/[^/\s]+/"
    r"|(?<![\w?&#/.-])[\w.-]+[=:]/(?:home|Users|mnt/[a-z])/[^/\s]+/"  # path=/home/…, no address
)
_LIKELY = re.compile(
    r"(?<![\w.:/~=-])/(?:home|Users|Volumes|mnt|media|root|private|srv|data|tmp|var|opt)/[^/\s]"
    r"|(?<![\w?&#/.-])[\w.-]+[=:]/(?:home|Users|Volumes|mnt|media|root|private|srv|data|tmp|var|opt)/[^/\s]"
    r"|(?<![\w:/])//[\w$-]+/[^/\s]"  # //server/share, never //cdn.example.com
)
"""What may as well be a path on the web server: said, never refused."""
_PASSWORD = re.compile(
    r"\b(?:password|passwd|passphrase|pwd)\s*=\s*['\"]?[^\s'\"&;]"
    r"|\b[a-z][a-z0-9+.-]{1,20}://[^\s/@:]{1,256}:[^\s/@]{1,256}@",
    re.IGNORECASE,
)
PRIVATE = "private"
"""Where the summary of a data file counts the values that should not go out, by attribute; under
no name for a file that is a text as a whole."""
_ADDRESS = re.compile(r"\b(?:https?|wss?)://[^\s\"'<>]+", re.IGNORECASE)
_PACKED = re.compile(
    rb"[A-Za-z]:[\\/]Users[\\/]|/(?:home|Users)/[\w.-]+/|\b(?:password|passwd|pwd)\s*=\s*['\"]?[^\s'\"&;]"
    rb"|\bhttps?://[^\s/@:]{1,64}:[^\s/@]{1,64}@",
    re.IGNORECASE,
)
"""A packed file holds any two bytes side by side: only what cannot come by chance."""
_CONFIG_DEPTH = 3


def is_private(text: str) -> bool:
    """Whether a value of the data says what should stay here: a path, a password."""
    if holds_a_path(text) or holds_a_password(text) or _LIKELY.search(text):
        return True
    return any(carries_key(word) or secret_names(word) for word in _addresses(text))


def _addresses(text: str) -> list[str]:
    """The addresses in a text, those of a link in HTML included."""
    if "://" not in text:
        return []
    return [a.rstrip(").,;") for a in _ADDRESS.findall(unescape(text))]


def private_in(collection: Json) -> dict[str, int]:
    """How many values of a GeoJSON collection should not go out, by attribute."""
    counts: dict[str, int] = {}
    for feature in as_list(collection.get("features")):
        for name, value in as_object(as_object(feature).get("properties")).items():
            if any(is_private(text) for text, _ in _strings(value)):
                counts[name] = counts.get(name, 0) + 1
    return counts


def is_private_file(content: bytes) -> bool:
    """Whether a file with no attributes to name holds what should not go out."""
    try:
        return is_private(content.decode("utf-8"))
    except UnicodeDecodeError:
        return bool(_PACKED.search(content))


def holds_a_password(text: str) -> bool:
    """Whether a text gives a password: that of a connection, or inside an address."""
    return bool(_PASSWORD.search(text))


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


def _judge(text: str, path: str, keys: tuple[Any, ...]) -> Iterator[Issue]:
    """What a text of a document says that should stay here. The text itself is never repeated."""
    if holds_a_password(text):
        yield error("password", path, keys)
    for address in _addresses(text):
        names = secret_names(address)
        if names:
            yield error("secret", path, keys, ", ".join(names))
        elif carries_key(address) and not carries_key(text.strip()):  # else the studio says it
            yield warning("key", path, keys, mask_url(address))
        elif may_hold_secret(address):
            yield warning("maybe-secret", path, keys)
    if holds_a_path(text):
        yield error("local-path", path, keys)
    elif _LIKELY.search(text):
        yield warning("maybe-path", path, keys)


def check_paths(documents: Mapping[str, Json], assets: Mapping[str, DataAsset]) -> list[Issue]:
    """The paths of this computer: refused in a document, pointed out in the data."""
    found = [
        issue
        for path, document in documents.items()
        for text, keys in _strings(document)
        for issue in _judge(text, path, keys)
    ]
    for asset in assets.values():
        counts = as_object((asset.summary or {}).get(PRIVATE))
        found += [
            warning("local-path-data", asset.path, (field,), count)
            if field
            else warning("private-file", asset.path)
            for field, count in counts.items()
        ]
    return list(dict.fromkeys(found))


def check_credits(documents: Mapping[str, Json]) -> list[Issue]:
    """The layers and the basemaps that do not say where their data comes from."""
    return [
        warning("credit", path, ("data", "attribution"), document.get("label", ""))
        for path, document in documents.items()
        if path.startswith(f"{LAYERS_DIR}/")
        and path.count("/") == _CONFIG_DEPTH - 1
        and not as_object(document.get("data")).get("attribution")
    ] + [
        warning("credit", BASEMAPS_FILE, ("basemaps", key, "attribution"), entry.get("label", key))
        for key, entry in as_object(documents.get(BASEMAPS_FILE, {}).get("basemaps")).items()
        if isinstance(entry, dict) and not entry.get("attribution")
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
