# SPDX-License-Identifier: GPL-2.0-or-later
"""The rules of the repository that no linter knows (see `.claude/rules/`)."""

import ast
import configparser
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "geoleaf_studio"
SOURCES = sorted(
    p
    for d in ("geoleaf_studio", "tests", "tests_qgis", "tools", "demo")
    for p in (ROOT / d).rglob("*.py")
)
PURE = [
    p
    for p in SOURCES
    if p.is_relative_to(PLUGIN / "profile") or p.is_relative_to(PLUGIN / "output")
]
SHIPPED = [p for p in SOURCES if p.is_relative_to(PLUGIN)]
SPDX = "# SPDX-License-Identifier: GPL-2.0-or-later"
MAX_FILE_LINES = 700
MAX_FUNCTION_LINES = 50
# Qt comes through qgis.PyQt; the network through QgsNetworkAccessManager.
BANNED = {"PyQt5", "PyQt6", "PySide6", "requests", "urllib.request", "http.client"}


def imported(path: Path) -> set[str]:
    """The absolute modules a file imports, wherever the import stands."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names |= {node.module, *(f"{node.module}.{alias.name}" for alias in node.names)}
    return names


def within(modules: set[str], roots: set[str]) -> set[str]:
    return {m for m in modules if any(m == r or m.startswith(f"{r}.") for r in roots)}


def metadata() -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(PLUGIN / "metadata.txt", encoding="utf-8")
    return parser["general"]


def test_the_sources_are_found() -> None:
    assert len(PURE) >= 5 and len(SHIPPED) > len(PURE)


@pytest.mark.parametrize("path", PURE, ids=lambda p: p.name)
def test_the_pure_modules_ignore_qgis(path: Path) -> None:
    assert not within(imported(path), {"qgis"})
    up = "from ..reader" in path.read_text(encoding="utf-8")
    assert not up, "a pure module reaches QGIS through reader/"


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_the_plugin_goes_through_qgis_for_qt_and_the_network(path: Path) -> None:
    assert not within(imported(path), BANNED)


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_every_source_is_licensed_and_of_a_readable_size(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.startswith(SPDX)
    assert text.count("\n") <= MAX_FILE_LINES
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            assert (node.end_lineno or 0) - node.lineno < MAX_FUNCTION_LINES, node.name


def test_the_metadata_suits_the_official_repository() -> None:
    general = metadata()
    for key in ("name", "description", "about", "version", "author", "repository", "tracker"):
        assert general[key].strip(), key
    assert "email" in general, "asked at release time by tools/package.py --release"
    assert re.fullmatch(r"\d+\.\d+\.\d+", general["version"])
    assert general["qgisMinimumVersion"].startswith("4.")
    assert "supportsQt6" not in general
    assert general["homepage"].startswith(general["repository"])
    assert "<" not in general["description"] + general["about"]
    assert "plugin" not in general["name"].lower()
    assert (PLUGIN / general["icon"]).read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("path", sorted((PLUGIN / "i18n").glob("*.ts")), ids=lambda p: p.name)
def test_every_text_is_translated_with_its_placeholders(path: Path) -> None:
    messages = list(ET.parse(path).getroot().iter("message"))  # noqa: S314  our own file
    assert messages
    for message in messages:
        source, target = message.findtext("source") or "", message.findtext("translation") or ""
        assert target, source
        fields = [sorted(re.findall(r"{\w*}", text)) for text in (source, target)]
        assert fields[0] == fields[1], source
