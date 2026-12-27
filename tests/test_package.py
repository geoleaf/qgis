# SPDX-License-Identifier: GPL-2.0-or-later
"""The package check must see what the official repository would block."""

from tools.package import misplaced, scanned

FAKE_KEY = "AKIA" + "Q3EGRZ7LM2NXPTVB"


def test_a_clean_file_passes() -> None:
    assert scanned({"a.py": b"x = 1\n", "b.json": b"{}\n"}) == []


def test_each_scanner_sees_its_target() -> None:
    files = {
        "contract/key.json": f'{{"k": "{FAKE_KEY}"}}\n'.encode(),
        "danger.py": b'import subprocess\nsubprocess.run("ls", shell=True)\n',
        "unknown.py": b"print(nowhere)\n",
    }
    found = "\n".join(scanned(files))
    assert "key.json" in found and "B602" in found and "nowhere" in found


def test_foreign_files_are_refused() -> None:
    found = misplaced({"run.sh": b"", ".git/x.py": b"", "a.dll": b"", "metadata.txt": b""})
    assert {"type refusé : run.sh", "caché : .git/x.py", "type refusé : a.dll"} <= set(found)
    assert "manquant : LICENSE" in found
