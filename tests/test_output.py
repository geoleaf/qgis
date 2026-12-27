# SPDX-License-Identifier: GPL-2.0-or-later
"""Where a profile goes: a folder or an archive, never over what the user has not agreed to."""

import json
import os
import zipfile
from pathlib import Path

import pytest

from geoleaf_studio.output.archive import pack
from geoleaf_studio.output.folder import (
    FolderMissingError,
    TargetAsideError,
    TargetBusyError,
    TargetExistsError,
    TargetForeignError,
    left_in,
    look_at,
    look_at_file,
    settle,
    staging,
    target_in,
    write_documents,
    write_text,
)
from tests.test_build import profile

OLD = "layers/vieux/vieux_config.json"


def deliver(parent: Path, extra: str = "") -> None:
    """Writes the profile in `parent/carte`, over what is there; `extra` is a layer it had."""
    with staging(parent) as stage:
        write_documents(stage / "carte", profile())
        if extra:
            write_text(stage / "carte" / extra, "{}")
            named = [{"configFile": f} for f in ("layers/v/v_config.json", extra)]
            listed = json.dumps({"layers": named})
            write_text(stage / "carte" / "config/core/layers.json", listed)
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
    deliver(tmp_path, OLD)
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
    deliver(tmp_path, OLD)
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
    write_text(tmp_path / "s" / "carte" / "README.md", "# Été")
    assert pack(tmp_path / "s", tmp_path / "a.zip", lambda: True)
    assert pack(tmp_path / "s", tmp_path / "b.zip", lambda: True)
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "a.zip") as archive:
        names = archive.namelist()
        assert archive.testzip() is None and archive.read("carte/README.md").decode() == "# Été"
    assert "carte/profile.json" in names and all(n.startswith("carte/") for n in names)
    assert not pack(tmp_path / "s", tmp_path / "c.zip", lambda: False)
    held = look_at_file(tmp_path / "a.zip")
    assert held is not None and look_at_file(tmp_path / "zut.zip") is None
    with pytest.raises(TargetForeignError):
        look_at_file(tmp_path / "s")


def test_what_the_user_put_in_the_profile_is_kept(tmp_path: Path) -> None:
    """A note or a file no document names is not ours, whatever its kind; nor are empty folders."""
    deliver(tmp_path)
    root = tmp_path / "carte"
    mine = ("README.md", "notes.txt", "layers/v/suivi.md", "layers/v/data/brouillon.geojson")
    for name in mine:
        write_text(root / name, "à moi")
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    (root / ".git" / "objet").write_text("x")
    (root / ".git" / "objet").chmod(0o444)
    held = look_at(root)
    assert held is not None and set(held.foreign) == {*mine, ".git/objet"}
    with staging(tmp_path) as stage:
        write_documents(stage / "carte", profile())
        write_text(stage / "carte" / "README.md", "du profil")
        settle(stage / "carte", root, held)
    assert (root / "README.md").read_text(encoding="utf-8") == "du profil"
    assert (root / "README.previous.md").read_text(encoding="utf-8") == "à moi"
    assert all((root / name).read_text(encoding="utf-8") == "à moi" for name in mine[1:])
    assert (root / ".git" / "refs" / "heads").is_dir()
    assert [p.name for p in tmp_path.iterdir()] == ["carte"] and left_in(tmp_path) == []


def test_a_folder_that_cannot_be_read_is_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed(_path: Path, **_: object) -> bool:
        raise PermissionError

    monkeypatch.setattr(Path, "exists", closed)
    with pytest.raises(TargetBusyError):
        look_at(tmp_path / "carte")


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="droits POSIX")
def test_a_profile_closed_to_the_user_is_busy_not_foreign(tmp_path: Path) -> None:
    deliver(tmp_path)
    (tmp_path / "carte").chmod(0)
    try:
        with pytest.raises(TargetBusyError):
            look_at(tmp_path / "carte")
    finally:
        (tmp_path / "carte").chmod(0o755)


def test_our_readme_goes_with_the_profile(tmp_path: Path) -> None:
    deliver(tmp_path)
    write_text(tmp_path / "carte" / "README.md", f"# Carte\n`{profile().bundle_file}`")
    held = look_at(tmp_path / "carte")
    assert held is not None and held.foreign == ()


def test_a_change_during_the_move_puts_everything_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deliver(tmp_path, OLD)
    move = Path.rename

    def rename(self: Path, target: Path) -> Path:
        after = move(self, target)
        if self == tmp_path / "carte":
            write_text(target / "note.txt", "écrite entre-temps")
        return after

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(TargetExistsError):
        deliver(tmp_path)
    assert (tmp_path / "carte" / "note.txt").exists() and (tmp_path / "carte" / OLD).exists()
    assert left_in(tmp_path) == []


def test_a_profile_that_cannot_come_back_is_told_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deliver(tmp_path)
    move, calls = Path.rename, []

    def rename(self: Path, target: Path) -> Path:
        calls.append(target)
        if len(calls) > 1:
            raise PermissionError(str(self))
        return move(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(TargetAsideError) as caught:
        deliver(tmp_path)
    assert (caught.value.path / "profile.json").is_file()
    assert left_in(tmp_path) == [caught.value.path.parent]
