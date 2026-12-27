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
from geoleaf_studio.profile.url_policy import secret_names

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
        "voir (/mnt/c/lea/a)",
        "~/Documents/a",
        "%USERPROFILE%\\a",
        '{"a": "C:\\\\Users\\\\lea"}',
        '{"a": "\\\\\\\\nas\\\\part"}',
        "chemin=/home/lea/a.gpkg",
        "option-b=/mnt/c/lea/a",
        "chemin:/home/lea/a.gpkg",
        "a.b=/home/lea/a",
    ],
)
def test_a_path_is_told(text: str) -> None:
    assert holds_a_path(text) and is_private(text)


@pytest.mark.parametrize(
    "text",
    [
        "/data/a.shp",
        "/srv/a",
        "/media/photos/a.jpg",
        "//nas/part/a",
        "chemin=/media/a/b",
        "x=/tmp/a",
    ],
)
def test_what_may_be_a_path_is_said_and_blocks_nothing(text: str) -> None:
    assert is_private(text) and not holds_a_path(text)
    found = judged(draft(attribution=text), load_descriptor())
    assert not found.errors and "maybe-path" in {i.key for i in found.warnings}


@pytest.mark.parametrize(
    "text",
    [
        "https://a.fr/home/lea/b",
        "https://a.fr/?p=/home/lea/b",
        "https://a.fr/x?a=1&dossier=/tmp/b",
        "https://a.fr/#p=/home/lea/a",
        "https://a.fr/x?pass_id=12",
        "et/ou",
        "ratio 1:/2",
        "../profiles/m/icons/qgis.svg",
        "//cdn.exemple.fr/part/a",
        "zone A:\\ nord",
        "12/05/2026",
        "le mot password",
        "a = b",
    ],
)
def test_what_is_no_path_is_left_alone(text: str) -> None:
    assert not is_private(text)


SECRETS = [
    "https://lea:motdepasse@exemple.fr/a",  # pragma: allowlist secret
    "Voir https://lea:motdepasse@exemple.fr/a svp",  # pragma: allowlist secret
    "host=db user=lea password=motdepasse",  # pragma: allowlist secret
]


@pytest.mark.parametrize("text", SECRETS)
def test_a_password_blocks_a_document_and_is_counted_in_the_data(text: str) -> None:
    assert is_private(text)
    found = judged(draft(attribution=text), load_descriptor())
    assert "password" in {i.key for i in found.errors}
    assert all("motdepasse" not in f"{i.pointer}{i.detail}" for i in found.issues)


def test_an_access_key_in_the_data_is_told() -> None:
    assert is_private("https://exemple.fr/a?token=essai")


@pytest.mark.parametrize(
    "asked",
    [
        "pass=essai",
        "psw=essai",
        "userpass=essai",
        "a=1;pass=essai",
        "mdp=essai",
        "mot_de_passe=essai",
        "api-cle=essai",
        "Clef=essai0123456789",
        "pw=essai0123456789",
    ],
)
@pytest.mark.parametrize("around", ["{}", '© <a href="{}">Essai</a>', "voir ({})", "a<br>{}"])
def test_an_address_with_a_secret_of_any_name_is_refused(asked: str, around: str) -> None:
    text = around.format(f"https://exemple.fr/a?{asked}")
    assert is_private(text)
    found = judged(draft(attribution=text), load_descriptor())
    assert "secret" in {i.key for i in found.errors}
    assert all("essai" not in f"{i.pointer}{i.detail}" for i in found.issues)


def test_a_secret_behind_an_escaped_sign_is_refused() -> None:
    assert is_private('<a href="https://exemple.fr/a?b=1&amp;pass=essai">a</a>')


@pytest.mark.parametrize(
    "text",
    [
        "https://exemple.fr/a?user=lea",
        "https://exemple.fr/a?cle=insee",
        "https://exemple.fr/a?pw=256",
        "https://exemple.fr/a?cle=code_insee_2024",
        "https://exemple.fr/a?old_pass=essai",
        "https://exemple.fr/a?boarding-pass=oui",
        "https://tuiles.exemple.fr/0123456789abcdef0123456789abcdef/{z}/{x}/{y}.png",
    ],
)
def test_what_may_be_a_secret_is_said_and_blocks_nothing(text: str) -> None:
    assert not secret_names(text)
    found = judged(draft(attribution=text), load_descriptor())
    assert not found.errors and "maybe-secret" in {i.key for i in found.warnings}


@pytest.mark.parametrize(
    "text",
    [
        "https://exemple.fr/a?pass=",
        "https://exemple.fr/a?cle={cle}",
        "a?pass=b",
        "?q=pass",
        "https://a.fr/?compass=nord",
    ],
)
def test_what_is_no_secret_is_left_alone(text: str) -> None:
    assert not secret_names(text)


@pytest.mark.parametrize("around", ["{}", '© <a href="{}">E</a>', "© E, {}", "({})", "{} puis"])
def test_an_access_key_anywhere_in_a_text_is_said_once(around: str) -> None:
    text = around.format("https://exemple.fr/a?token=essai9")
    found = judged(draft(attribution=text), load_descriptor())
    said = [i for i in found.warnings if i.key == "key"]
    assert len(said) == 1 and not found.errors and "essai9" not in said[0].detail


def test_a_path_in_a_document_blocks_the_output() -> None:
    held = draft(attribution="D:\\données\\villes.shp")
    found = judged(held, load_descriptor())
    assert [(i.key, i.pointer, i.detail) for i in found.errors] == [
        ("local-path", "/data/attribution", "")
    ]
    with pytest.raises(ProfileInvalidError):
        released(compile_profile(held, load_descriptor()))


def test_a_file_without_attributes_is_told_as_a_whole() -> None:
    held = draft()
    asset = replace(held.assets[DATA], summary={PRIVATE: {"": 1}})
    found = judged(cmd.put_data("v", asset).apply(held), load_descriptor())
    assert "private-file" in {i.key for i in found.warnings}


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
