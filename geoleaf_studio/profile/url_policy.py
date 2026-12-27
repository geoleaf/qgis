# SPDX-License-Identifier: GPL-2.0-or-later
"""Which addresses a profile may name: it is published, every visitor fetches them.

The names and shapes of access keys are those of `profile-kit` in GeoLeaf-JS (MIT, © 2026 Mattieu
Pottier); `make parity` holds both to the same verdicts. The plugin is stricter on the names of
passwords, which QGIS keeps in its sources: `secret_names` and `may_hold_secret` are its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from unicodedata import normalize
from urllib.parse import parse_qsl, unquote

MASK = "•••"
_KEY_NAMES = frozenset(
    re.findall(
        r"\w+",
        "key apikey xapikey accesskey appkey mapkey userkey subscriptionkey "
        "ocpapimsubscriptionkey token accesstoken auth authorization bearer jwt signature sig "
        "sas secret clientsecret clientid appcode appid password passwd pwd sessionid "
        "credential credentials",
    )
)
_KEY_ENDING = re.compile(r"(?:token|signature|credentials?|apikey)\Z")
_PAGING = re.compile(r"(?:page|next|continuation|cursor|sync)token\Z")
_SECRET_NAMES = frozenset(
    re.findall(
        r"\w+",
        "pass psw userpass dbpass xpass passphrase mdp motdepasse cleapi apicle clefapi cleacces "
        "cledacces codesecret",
    )
)
_ACCOUNT_NAMES = frozenset({"user", "username", "login", "utilisateur", "identifiant"})
_VAGUE_NAMES = frozenset({"pw", "cle", "clé", "clef", "pin"})
"""Names of a key as well as of anything else: `cle=insee` joins two tables, so the value tells."""
_KEY_VALUE = re.compile(r"(?=.*\d)(?=.*[a-z])[a-z0-9=+/]{12,}\Z", re.IGNORECASE)
_LONG_SEGMENT = re.compile(r"/[0-9a-f]{32,64}(?=[/?#]|\Z)", re.IGNORECASE)
_KEY_SEGMENT = re.compile(
    r"(/(api[_-]?key|access[_-]?token|key|token|secret|signature)/)"
    r"(?=[^/?#]*[0-9])(?=[^/?#]*[a-z])[A-Za-z0-9_~=-]{16,}(?=[/?#]|\Z)",
    re.IGNORECASE | re.ASCII,
)
_FIRMS = re.compile(
    r"^(https?://firms\d?\.modaps\.eosdis\.nasa\.gov[:\d]*/[^?#]*?/)[\da-f]{32}(?=[/?#]|\Z)",
    re.IGNORECASE | re.ASCII,
)
_SHAPES = tuple(
    re.compile(p, re.ASCII)
    for p in (
        r"\b(?:[pst]k\.)?eyJ[\w-]{8,}\.[\w.-]{8,}",
        r"\bAIza[\w-]{35}(?![\w-])",
        r"\bA(?:KIA|SIA)[A-Z0-9]{16}\b",
        r"\bAAP[KT][\w.-]{40,}",
    )
)
_USER_INFO = re.compile(r"^([a-z][a-z\d+.-]*://)[^/?#]*@", re.IGNORECASE | re.ASCII)
_ABSOLUTE = re.compile(r"^(?:https?|wss?)://[^/?#\s]+", re.IGNORECASE)
_SCHEMED = re.compile(r"^(?:https?|wss?):", re.IGNORECASE)
_BAD_HOST = re.compile(r"[\s<>\\^|\[\]%]")
_UNSAFE = re.compile(r"[\s\x00-\x1f\x7f]")


@dataclass(frozen=True)
class UrlVerdict:
    """The address, or why it is refused; `key_names` says what holds an access key in it."""

    url: str = ""
    refusal: str = ""
    key_names: tuple[str, ...] = ()


def _is_key_name(name: str) -> bool:
    compact = re.sub(r"[-_]", "", name.lower())
    ends = _KEY_ENDING.search(compact) and not _PAGING.search(compact)
    return compact in _KEY_NAMES or bool(ends)


def _is_absolute(url: str) -> bool:
    found = _ABSOLUTE.match(url)
    if found is None:
        return False
    host = found[0].partition("://")[2].rpartition("@")[2]
    # A browser folds a host first: a letter that folds to `/` or `#` would move its end.
    folded = normalize("NFKC", host)
    return not _BAD_HOST.search(folded) and not re.search(r"[/?#@]", folded)


def _parts(url: str) -> tuple[str, str, str]:
    """Path (host included), query and fragment. Nothing is judged, so nothing can fail."""
    head, _, fragment = url.partition("#")
    path, _, query = head.partition("?")
    return path, query, fragment


def _params(url: str) -> list[tuple[str, str]]:
    _, query, fragment = _parts(url)
    fragment = fragment if "=" in fragment else ""
    return [pair for text in (query, fragment) for pair in parse_qsl(text, keep_blank_values=True)]


def _holds_shape(text: str) -> bool:
    return any(shape.search(text) for shape in _SHAPES)


def _key_names(url: str) -> tuple[str, ...]:
    names = [n for n, v in _params(url) if _is_key_name(n) or _holds_shape(v)]
    segment = _KEY_SEGMENT.search(_parts(url)[0])
    if segment:
        names.append(segment[2])
    elif _FIRMS.search(url):
        names.append("MAP_KEY")
    return tuple(dict.fromkeys(names))


def carries_key(url: str) -> bool:
    """Whether an address carries an access key, by its name, its place or its shape. Its host is
    not judged: a key is a key in an address that leads nowhere."""
    return bool(_SCHEMED.match(url)) and bool(_key_names(url) or _holds_shape(url))


def _given(url: str, value: re.Pattern[str] = re.compile(r"[^{]")) -> set[str]:
    """The names of what an address gives, folded; a place to fill in gives nothing."""
    pairs = _params(url.replace(";", "&")) if _SCHEMED.match(url) else []
    return {re.sub(r"[-_]", "", n.lower()) for n, v in pairs if value.match(v)}


def secret_names(url: str) -> tuple[str, ...]:
    """The names in an address that give a password or a key, beyond those of the studio."""
    sure, vague = _given(url) & _SECRET_NAMES, _given(url, _KEY_VALUE) & _VAGUE_NAMES
    return tuple(sorted(sure | vague))


def may_hold_secret(url: str) -> bool:
    """Whether an address names an account, or has a long number where a key could be."""
    held = bool(_SCHEMED.match(url)) and bool(_LONG_SEGMENT.search(_parts(url)[0]))
    names = _given(url)
    ends = any(n.endswith(tuple(_SECRET_NAMES)) for n in names)  # `db_pass`, and `compass`
    return held or ends or bool(names & (_ACCOUNT_NAMES | _VAGUE_NAMES))


def has_user_info(url: str) -> bool:
    """Whether an address carries a user name or a password before its host."""
    return bool(_USER_INFO.match(url))


def check_url(raw: str) -> UrlVerdict:
    """Checks an address a source or a basemap would name: absolute, `https:`, no credentials."""
    url = raw.strip()
    is_https = url.lower().startswith("https:")
    refusals = (
        ("empty", not url),
        ("chars", bool(_UNSAFE.search(url))),
        ("credentials", has_user_info(url)),
        ("relative", not re.match(r"[a-z][a-z\d+.-]*:", url, re.IGNORECASE)),
        ("scheme", not is_https),
        ("relative", not _is_absolute(url)),
    )
    refusal = next((name for name, refused in refusals if refused), "")
    if refusal:
        return UrlVerdict(refusal=refusal)
    return UrlVerdict(url, key_names=_key_names(url) or (("key",) if _holds_shape(url) else ()))


def _mask_pairs(text: str) -> str:
    out = []
    for pair in text.split("&"):
        name, equals, _ = pair.partition("=")
        out.append(f"{name}={MASK}" if equals and _is_key_name(unquote(name)) else pair)
    return "&".join(out)


def mask_url(address: str) -> str:
    """The address without its user, password or access keys, for any message that shows it."""
    url = _USER_INFO.sub(rf"\g<1>{MASK}@", address)
    url = _FIRMS.sub(rf"\g<1>{MASK}", url)
    for shape in _SHAPES:
        url = shape.sub(MASK, url)
    head, hash_mark, fragment = url.partition("#")
    path, question, query = head.partition("?")
    masked = _KEY_SEGMENT.sub(rf"\g<1>{MASK}", path)
    masked += f"?{_mask_pairs(query)}" if question else ""
    return masked + (f"#{_mask_pairs(fragment)}" if hash_mark else "")
