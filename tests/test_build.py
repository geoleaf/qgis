# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path

import pytest

from geoleaf_studio.output.folder import (
    FolderMissingError,
    TargetExistsError,
    settle,
    staging,
    write_documents,
)
from geoleaf_studio.profile.build import first_draft
from geoleaf_studio.profile.compile import Compiled, compile_profile, validate_draft
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.json_text import parse_object
from geoleaf_studio.profile.spec import LayerSpec, StyleSpec


def profile() -> Compiled:
    style = StyleSpec("base", "Base", {"style": {"fillColor": "#ff0000"}})
    layer = LayerSpec("v", "Villes", "point", (style,), {})
    draft = first_draft("Carte été", (1.0, 42.0, 5.0, 49.0), [layer])
    assert validate_draft(draft, load_descriptor()).issues == ()
    return compile_profile(draft, load_descriptor())


def test_a_first_profile_has_its_name_its_extent_and_its_theme(tmp_path: Path) -> None:
    write_documents(tmp_path, profile())
    root = parse_object((tmp_path / "profile.json").read_bytes())
    assert (root["id"], root["label"]) == ("carte_ete", "Carte été")
    assert root["map"] == {"bounds": [[42, 1], [49, 5]]}
    bundle = parse_object((tmp_path / root["bundleFile"]).read_bytes())
    assert bundle["themes"]["themes"][0]["layers"][0]["style"] == "base"


def test_a_failure_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="plein"), staging(tmp_path) as folder:
        write_documents(folder, profile())
        raise OSError("disque plein")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(FolderMissingError), staging(tmp_path / "absent"):
        pass


def test_an_existing_folder_is_never_replaced(tmp_path: Path) -> None:
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte" / "mine.txt").write_text("x")
    with pytest.raises(TargetExistsError), staging(tmp_path) as folder:
        settle(folder, tmp_path / "carte")
    assert (tmp_path / "carte" / "mine.txt").exists() and len(list(tmp_path.iterdir())) == 1
