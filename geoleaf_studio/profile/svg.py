# SPDX-License-Identifier: GPL-2.0-or-later
"""Whether an SVG file of an opened profile holds a drawing and nothing else.

It is served from the site of the profile: a script in it would run there. The file is read token
by token against a short grammar, and any text out of it refuses the file: no document type, no
entity to declare, no processing instruction.
"""

from __future__ import annotations

import re

_NAME = r"[A-Za-z][\w.:-]*"
_ATTRIBUTE = rf"""\s+({_NAME})\s*=\s*("[^"<]*"|'[^'<]*')"""
_TOKEN = re.compile(
    rf"""<!--(?:(?!--).)*-->|</{_NAME}\s*>|<({_NAME})((?:{_ATTRIBUTE})*)\s*/?>|[^<]+""",
    re.DOTALL | re.ASCII,
)
_HEAD = re.compile(r"""\ufeff?\s*(?:<\?xml\s(?:[^?<>]|\?(?!>))*\?>)?""")
_NAMESPACES = {
    "xmlns": "http://www.w3.org/2000/svg",
    "xmlns:xlink": "http://www.w3.org/1999/xlink",
}
_ELEMENTS = frozenset(
    [
        "svg",
        "g",
        "defs",
        "symbol",
        "use",
        "path",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "title",
        "desc",
        "metadata",
        "text",
        "tspan",
        "linearGradient",
        "radialGradient",
        "stop",
        "clipPath",
        "mask",
        "pattern",
        "marker",
        "switch",
        "filter",
        "feGaussianBlur",
        "feOffset",
        "feBlend",
        "feColorMatrix",
        "feFlood",
        "feComposite",
        "feMerge",
        "feMergeNode",
    ]
)
_OUTSIDE = re.compile(
    r"url\(\s*(?!#|'#|&quot;#)|javascript:|@import|expression\(|&#|\\|image-set|image\(|src\(|//",
    re.IGNORECASE,
)


def _is_plain(name: str, value: str) -> bool:
    """Whether an attribute only describes the drawing."""
    if name.startswith("xmlns"):
        return _NAMESPACES.get(name) == value
    bare = name.rpartition(":")[2].lower()
    if bare == "href" and not value.startswith("#"):
        return False
    return not bare.startswith("on") and not _OUTSIDE.search(value)


def is_plain_svg(content: bytes) -> bool:
    """Whether a file only draws: no script, no event, no style sheet, nothing from elsewhere."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    head = _HEAD.match(text)
    at, first = head.end() if head else 0, ""
    while at < len(text):
        token = _TOKEN.match(text, at)
        if token is None:
            return False
        at, tag = token.end(), token[1]
        if tag is None:
            continue
        first = first or tag
        held = re.findall(_ATTRIBUTE, token[2])
        if tag not in _ELEMENTS or not all(_is_plain(n, v[1:-1]) for n, v in held):
            return False
    return first == "svg"
