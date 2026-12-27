# SPDX-License-Identifier: GPL-2.0-or-later
"""What stops, or is said, before a profile leaves the computer."""

import re
from dataclasses import replace
from pathlib import Path

import pytest

from geoleaf_studio.profile import commands as cmd
from geoleaf_studio.profile.advice import PRIVATE, holds_a_path, is_private, judged, released
from geoleaf_studio.profile.build import first_draft
from geoleaf_studio.profile.compile import ProfileInvalidError, compile_profile
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import DataAsset, Draft
from geoleaf_studio.profile.readme import ReadmeWords, credits_of, readme
from geoleaf_studio.profile.spec import LayerSpec, StyleSpec

PLUGIN = Path(__file__).resolve().parent.parent / "geoleaf_studio"
DATA = "layers/v/data/v.fgb"


def draft(label: str = "Villes", **data: str) -> Draft:
    style = StyleSpec("base", "Base", {"style": {"fillColor": "#ff0000"}})
    config = {"plugin": "flatgeobuf", "data": {"url": DATA, **data}}
    made = first_draft(
        "Carte", (1.0, 42.0, 5.0, 49.0), [LayerSpec("v", label, "point", (style,), config)]
    )
    return cmd.put_data("v", DataAsset(DATA, 10)).apply(made)


@pytest.mark.parametrize(
    "text",
    [
        "C:\\Users\\lea\\photo.jpg",
        "D:/photos/a.jpg",
        "\\\\serveur\\partage\\a",
        "file:///C:/a",
        "/home/lea/a",
        "voir (/mnt/c/a)",
        "~/Users/lea",
    ],
)
def test_a_path_is_told(text: str) -> None:
    assert holds_a_path(text) and is_private(text)


@pytest.mark.parametrize(
    "text",
    [
        "https://a.fr/home/lea",
        "et/ou",
        "ratio 1:/2",
        "../profiles/m/icons/qgis.svg",
        "A : B",
        "12/05/2026",
    ],
)
def test_what_is_no_path_is_left_alone(text: str) -> None:
    assert not is_private(text)


def test_a_password_in_the_data_is_told() -> None:
    assert is_private("https://lea:motdepasse@exemple.fr/a")  # pragma: allowlist secret


def test_a_path_in_a_document_blocks_the_output() -> None:
    held = draft(attribution="D:\\données\\villes.shp")
    found = judged(held, load_descriptor())
    assert [(i.key, i.pointer, i.detail) for i in found.errors] == [
        ("local-path", "/data/attribution", "")
    ]
    with pytest.raises(ProfileInvalidError):
        released(compile_profile(held, load_descriptor()))


def test_private_values_and_missing_credits_are_warnings() -> None:
    held = draft()
    asset = replace(held.assets[DATA], summary={PRIVATE: {"photo": 3}, "count": 9})
    profile = released(compile_profile(cmd.put_data("v", asset).apply(held), load_descriptor()))
    found = {(i.key, i.detail) for i in profile.validation.warnings}
    assert {("local-path-data", "3"), ("credit", "Villes")} <= found
    credited = judged(draft(attribution="IGN"), load_descriptor())
    assert "credit" not in {i.key for i in credited.issues}


def test_the_readme_names_plugins_and_credits_as_plain_text() -> None:
    words = ReadmeWords(*(f"{name} {{label}} {{id}} {{bundle}}" for name in "abcdefghij"))
    done = compile_profile(
        draft("Villes *[x](http://a)*", attribution="© IGN", licence="LO 2.0"), load_descriptor()
    )
    text = readme(done, words)
    assert "- `flatgeobuf`" in text and '"activeProfile": "carte"' in text
    assert "- Villes \\*\\[x\\](http://a)\\* : © IGN — LO 2.0" in text
    assert credits_of(done) and done.bundle_file in text and "{" not in text.split("```")[0]


def test_every_finding_has_its_words() -> None:
    sources = "".join(p.read_text("utf-8") for p in (PLUGIN / "profile").glob("*.py"))
    given = set(re.findall(r'\b(?:error|warning)\(\s*"([a-z-]+)"', sources))
    given |= set(re.findall(r'Issue\(Severity\.\w+, "([a-z-]+)"', sources))
    words = (PLUGIN / "ui" / "issues.py").read_text("utf-8")
    known = set(re.findall(r'^            "([a-zA-Z-]+)": self', words, re.MULTILINE))
    assert given <= known, given - known
