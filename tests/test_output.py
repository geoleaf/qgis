# SPDX-License-Identifier: GPL-2.0-or-later
"""Where a profile goes: a folder or an archive, never over what the user has not agreed to."""

import zipfile
from pathlib import Path

import pytest

from geoleaf_studio.output.archive import pack
from geoleaf_studio.output.folder import (
    FolderMissingError,
    TargetBusyError,
    TargetExistsError,
    TargetForeignError,
    look_at,
    look_at_file,
    settle,
    staging,
    target_in,
    write_documents,
    write_text,
)
from tests.test_build import profile


def deliver(parent: Path, extra: str = "") -> None:
    """Writes the profile in `parent/carte`, over what is there."""
    with staging(parent) as stage:
        write_documents(stage / "carte", profile())
        if extra:
            write_text(stage / "carte" / extra, "{}")
        settle(stage / "carte", parent / "carte", look_at(parent / "carte"))


def test_a_failure_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="plein"), staging(tmp_path) as folder:
        write_documents(folder, profile())
        raise OSError("disque plein")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(FolderMissingError), staging(tmp_path / "absent"):
        pass


def test_what_is_not_a_profile_is_never_replaced(tmp_path: Path) -> None:
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte" / "mine.txt").write_text("x")
    with pytest.raises(TargetForeignError):
        deliver(tmp_path)
    (tmp_path / "carte" / "profile.json").write_text("[abîmé", encoding="utf-8")
    with pytest.raises(TargetForeignError):
        deliver(tmp_path)
    assert len(list((tmp_path / "carte").iterdir())) == 2 and len(list(tmp_path.iterdir())) == 1


def test_a_replaced_profile_loses_its_old_files_and_keeps_the_others(tmp_path: Path) -> None:
    deliver(tmp_path, "layers/vieux/vieux_config.json")
    (tmp_path / "carte" / "notes de Léa.txt").write_text("à garder", encoding="utf-8")
    write_text(tmp_path / "carte" / ".git" / "config", "x")
    held = look_at(tmp_path / "carte")
    assert held is not None and held.label == "Carte été"
    assert held.foreign == (".git/config", "notes de Léa.txt")
    deliver(tmp_path)
    assert not (tmp_path / "carte" / "layers" / "vieux").exists()
    assert (tmp_path / "carte" / "notes de Léa.txt").read_text(encoding="utf-8") == "à garder"
    assert (tmp_path / "carte" / ".git" / "config").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["carte"]


def test_a_change_after_the_answer_stops_the_replacement(tmp_path: Path) -> None:
    deliver(tmp_path)
    agreed = look_at(tmp_path / "carte")
    write_text(tmp_path / "carte" / "layers" / "v" / "data" / "neuf.geojson", "{}")
    with staging(tmp_path) as stage:
        write_documents(stage / "carte", profile())
        with pytest.raises(TargetExistsError):
            settle(stage / "carte", tmp_path / "carte", agreed)
        with pytest.raises(TargetExistsError):
            settle(stage / "carte", tmp_path / "carte", None)
    assert (tmp_path / "carte" / "layers" / "v" / "data" / "neuf.geojson").exists()


@pytest.mark.parametrize("failing", [1, 2])
def test_a_move_that_fails_puts_everything_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: int
) -> None:
    """Another program holds the old folder, or the new one cannot take its place."""
    deliver(tmp_path, "layers/vieux/vieux_config.json")
    move, calls = Path.rename, []

    def rename(self: Path, target: Path) -> Path:
        calls.append(target)
        if len(calls) == failing:
            raise PermissionError(str(self))
        return move(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(TargetBusyError):
        deliver(tmp_path)
    assert (tmp_path / "carte" / "layers" / "vieux").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["carte"]


def test_a_link_is_never_followed(tmp_path: Path) -> None:
    (tmp_path / "ailleurs").mkdir()
    (tmp_path / "ailleurs" / "secret.txt").write_text("x")
    deliver(tmp_path)
    (tmp_path / "carte" / "lien").symlink_to(tmp_path / "ailleurs")
    held = look_at(tmp_path / "carte")
    assert held is not None and held.foreign == ("lien",)
    deliver(tmp_path)
    assert (tmp_path / "carte" / "lien").is_symlink()
    assert (tmp_path / "ailleurs" / "secret.txt").exists()
    (tmp_path / "autre").symlink_to(tmp_path / "carte")
    with pytest.raises(TargetForeignError):
        look_at(tmp_path / "autre")


def test_the_chosen_folder_may_be_the_profile_itself(tmp_path: Path) -> None:
    assert target_in(tmp_path, "carte") == tmp_path / "carte"
    deliver(tmp_path)
    assert target_in(tmp_path / "carte", "carte") == tmp_path / "carte"
    assert target_in(tmp_path / "carte", "autre") == tmp_path / "carte" / "autre"


def test_an_archive_is_the_same_each_time_and_can_be_stopped(tmp_path: Path) -> None:
    write_documents(tmp_path / "s" / "carte", profile())
    write_text(tmp_path / "s" / "README.md", "# Été")
    assert pack(tmp_path / "s", tmp_path / "a.zip", lambda: True)
    assert pack(tmp_path / "s", tmp_path / "b.zip", lambda: True)
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "a.zip") as archive:
        names = archive.namelist()
        assert archive.testzip() is None and archive.read("README.md").decode() == "# Été"
    assert "carte/profile.json" in names and all(n.startswith(("carte/", "README")) for n in names)
    assert not pack(tmp_path / "s", tmp_path / "c.zip", lambda: False)
    held = look_at_file(tmp_path / "a.zip")
    assert held is not None and look_at_file(tmp_path / "zut.zip") is None
    with pytest.raises(TargetForeignError):
        look_at_file(tmp_path / "s")
