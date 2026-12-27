# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path

import pytest

from geoleaf_studio.output.folder import ProfileRefusedError, TargetExistsError, export_folder
from geoleaf_studio.profile.build import (
    LayerSpec,
    ProfileSpec,
    StyleSpec,
    check,
    documents,
    identifier,
)


def spec(style: dict | None = None) -> ProfileSpec:
    content = {"style": {"fillColor": "#ff0000"}} if style is None else style
    layer = LayerSpec("v", "Villes", "point", "v.geojson", (StyleSpec("base", "Base", content),))
    return ProfileSpec("carte", "Carte", (1.0, 42.0, 5.0, 49.0), (layer,))


def test_a_minimal_profile_conforms() -> None:
    files = documents(spec())
    assert check(files) == {}
    assert files["profile.json"]["map"]["bounds"] == [[42.0, 1.0], [49.0, 5.0]]


def test_identifiers_are_plain_and_distinct() -> None:
    assert identifier("Départements (2024)") == "departements_2024"
    assert identifier("défaut", ["defaut"]) == "defaut_2"
    assert identifier("***") == "couche"


def test_a_refused_profile_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(ProfileRefusedError):
        export_folder(tmp_path, lambda _: spec({"style": {"fillColor": 3}}))
    assert list(tmp_path.iterdir()) == []


def test_an_existing_folder_is_never_replaced(tmp_path: Path) -> None:
    target, _ = export_folder(tmp_path, lambda _: spec())
    assert json.loads((target / "profile.json").read_text(encoding="utf-8"))["id"] == "carte"
    (target / "mine.txt").write_text("x")
    with pytest.raises(TargetExistsError):
        export_folder(tmp_path, lambda _: spec())
    assert (target / "mine.txt").exists() and len(list(tmp_path.iterdir())) == 1
