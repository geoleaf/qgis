# SPDX-License-Identifier: GPL-2.0-or-later
"""The preview: an engine nobody could swap, and a server that serves this browser only."""

import base64
import hashlib
import http.client
import io
import json
import re
import tarfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from geoleaf_studio.output.engine import (
    CORE,
    MAPLIBRE,
    Engine,
    EngineAlteredError,
    Package,
)
from geoleaf_studio.output.engine_lock import ABSENT, PACKAGES
from geoleaf_studio.output.preview_server import Heard, PreviewServer
from geoleaf_studio.output.preview_site import KINDS, Shown, Site, page, plugins_of_page, start
from geoleaf_studio.profile import paths

BUNDLE = b"0123456789"


def archive(files: dict[str, bytes], link: str = "") -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, content in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
        if link:
            entry = tarfile.TarInfo(link)
            entry.type, entry.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(entry)
    return out.getvalue()


def package(name: str, data: bytes) -> Package:
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode()
    return Package(name, "1.0.0", len(data), digest)


def installed(home: Path, link: str = "") -> Engine:
    """An engine of two small packages, one of which tries to write elsewhere."""
    archives = {
        CORE: archive(
            {
                "package/dist/geoleaf.esm.js": b"core",
                "package/dist/chunks/a-1.js": b"chunk",
                "package/dist/../../../evil.js": b"evil",
                "/package/dist/evil.js": b"evil",
                "package/dist/geoleaf.esm.js.map": b"map",
                "package/package.json": b"{}",
            },
            link,
        ),
        MAPLIBRE: archive({"package/dist/maplibre-gl.mjs": b"m"}),
    }
    engine = Engine(home, [package(name, data) for name, data in archives.items()])
    engine.install(lambda p, _go_on: archives[p.name], lambda _share: True)
    return engine


def test_the_engine_keeps_only_what_a_page_loads(tmp_path: Path) -> None:
    engine = installed(tmp_path / "home", "package/dist/link.js")
    names = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    root = f"home/{engine.folder.name}"
    assert names == {
        f"{root}/complete",
        f"{root}/dist/geoleaf.esm.js",
        f"{root}/dist/chunks/a-1.js",
        f"{root}/vendor/maplibre-gl.mjs",
    }
    assert engine.is_ready() and engine.version == "1.0.0"


def test_an_altered_package_is_refused_and_leaves_nothing(tmp_path: Path) -> None:
    data = archive({"package/dist/a.js": b"good"})
    engine = Engine(tmp_path, [package(CORE, data)])
    for wrong in (archive({"package/dist/a.js": b"evil"}), data[:-1], b""):
        with pytest.raises(EngineAlteredError):
            engine.install(lambda *_, given=wrong: given, lambda _share: True)
        assert not engine.is_ready() and not list(tmp_path.iterdir())


def test_a_new_engine_takes_the_place_of_the_former(tmp_path: Path) -> None:
    former = installed(tmp_path)
    data = archive({"package/dist/a.js": b"new"})
    engine = Engine(tmp_path, [package(CORE, data)])
    engine.install(lambda *_: data, lambda _share: True)
    assert engine.is_ready() and not former.folder.exists()


def test_the_pinned_packages_are_all_those_the_page_loads() -> None:
    names = {p.name for p in PACKAGES}
    plugins = {n for n in plugins_of_page() if n not in ABSENT}
    assert names == {CORE, MAPLIBRE, *(f"@geoleaf-plugins/{n}" for n in plugins)}
    assert set(ABSENT) <= set(plugins_of_page())
    assert "studio" not in plugins_of_page()
    assert all(p.address.startswith("https://registry.npmjs.org/") for p in PACKAGES)
    assert all(len(base64.b64decode(p.digest)) == 64 and p.size > 0 for p in PACKAGES)


def test_the_page_is_that_of_geoleaf_but_for_the_workstation() -> None:
    text = page()
    assert "connector.local.js" not in text and "manifest.json" not in text
    assert "upgrade-insecure-requests" not in text and "script-src 'self'" in text
    assert text.index("preview.js") < text.index("boot-guard.js") < text.index("geoleaf.esm.js")
    assert "GeoLeaf.boot(" in start() and "geoleaf-studio.plugin" not in start()


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[PreviewServer, list[Heard]]]:
    profile = tmp_path / "profil" / "carte"
    (profile / "layers").mkdir(parents=True)
    (profile / "profile.json").write_text("{}", encoding="utf-8")
    (profile / "layers/a.fgb").write_bytes(BUNDLE)
    (profile / "notes.exe").write_bytes(b"no")
    (tmp_path / "profil/secret.json").write_text("secret", encoding="utf-8")
    site = Site(installed(tmp_path / "home").folder)
    site.shown = Shown(profile, "carte", "Carte", 3)
    heard: list[Heard] = []
    server = PreviewServer(site, heard.append)
    server.open()
    yield server, heard
    server.close()


def ask(
    server: PreviewServer, path: str, method: str = "GET", body: str | None = None, **more: str
) -> tuple[int, bytes, dict[str, str]]:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    headers = {name.replace("_", "-"): value for name, value in more.items()}
    connection.request(method, path, body, headers)
    answer = connection.getresponse()
    out = answer.status, answer.read(), dict(answer.getheaders())
    connection.close()
    return out


def test_the_server_gives_the_page_the_engine_and_the_profile(
    served: tuple[PreviewServer, list[Heard]],
) -> None:
    server = served[0]
    root = f"/{server.key}/"
    assert server.server_address[0] == "127.0.0.1"
    status, body, headers = ask(server, root)
    assert status == 200 and body == page().encode()
    assert headers["Cache-Control"] == "no-store" and "Access-Control-Allow-Origin" not in headers
    assert ask(server, f"{root}dist/chunks/a-1.js")[1] == b"chunk"
    assert ask(server, f"{root}vendor/maplibre-gl/maplibre-gl.mjs")[1] == b"m"
    assert ask(server, f"{root}profiles/carte/profile.json")[1] == b"{}"
    assert json.loads(ask(server, f"{root}state")[1]) == {"turn": 3}
    settings = json.loads(ask(server, f"{root}profiles/geoleaf.config.json")[1])
    assert settings["data"]["activeProfile"] == "carte"
    assert ask(server, f"{root}init.js", "HEAD")[:2] == (200, b"")


@pytest.mark.parametrize(
    "path",
    [
        "profiles/secret.json",
        "profiles/carte/../secret.json",
        "profiles/carte/%2e%2e/secret.json",
        "profiles/carte/..%5csecret.json",
        "profiles/carte/C:/secret.json",
        "profiles/carte/notes.exe",
        "profiles/carte/layers",
        "profiles/autre/profile.json",
        "dist/../complete",
        "preview_server.py",
        "report",
        "",
    ],
)
def test_nothing_else_is_served(served: tuple[PreviewServer, list[Heard]], path: str) -> None:
    server = served[0]
    if path:
        assert ask(server, f"/{server.key}/{path}")[0] == 404
    for key in ("", "x", "%C3%A9", server.key[:-1]):
        assert ask(server, f"/{key}/{path}")[0] == 404


def test_another_host_or_another_site_is_refused(
    served: tuple[PreviewServer, list[Heard]],
) -> None:
    server, heard = served
    root, said = f"/{server.key}/", json.dumps({"kind": "problem", "text": "x"})
    for host in ("example.org", f"localhost:{server.server_port}", "127.0.0.1"):
        assert ask(server, root, Host=host)[0] == 404
    assert ask(server, f"{root}report", "POST", said)[0] == 403
    assert ask(server, f"{root}report", "POST", said, Origin="https://example.org")[0] == 403
    assert ask(server, f"{root}report", "POST", "x" * 9000, Origin=server.origin)[0] == 403
    for method in ("PUT", "DELETE", "OPTIONS"):
        assert ask(server, root, method)[0] == 501
    assert not heard


def test_the_page_tells_what_goes_wrong(served: tuple[PreviewServer, list[Heard]]) -> None:
    server, heard = served

    def say(body: str) -> int:
        return ask(server, f"/{server.key}/report", "POST", body, Origin=server.origin)[0]

    assert say(json.dumps({"kind": "problem", "text": "y" * 900, "turn": 3})) == 204
    assert say(json.dumps({"kind": "ready", "turn": None})) == 204
    for wrong in ("", "[]", "3", '{"kind": "autre"}', '{"kind": "problem"}', "[" * 5000):
        assert say(wrong) == 400
    assert heard == [Heard(3, "y" * 500), Heard(None)]


@pytest.mark.parametrize(
    ("asked", "status", "body"),
    [
        ("bytes=2-4", 206, b"234"),
        ("bytes=7-", 206, b"789"),
        ("bytes=-2", 206, b"89"),
        ("bytes=8-99", 206, b"89"),
        ("bytes=10-12", 416, b""),
        ("bytes=-", 200, BUNDLE),
        ("bytes=0-1,3-4", 200, BUNDLE),
    ],
)
def test_a_file_is_read_in_pieces(
    served: tuple[PreviewServer, list[Heard]], asked: str, status: int, body: bytes
) -> None:
    server = served[0]
    path = f"/{server.key}/profiles/carte/layers/a.fgb"
    assert ask(server, path, Range=asked)[:2] == (status, body)


def test_a_closed_preview_answers_no_more(tmp_path: Path) -> None:
    server = PreviewServer(Site(tmp_path), lambda _heard: None)
    server.open()
    assert ask(server, f"/{server.key}/")[0] == 404, "no profile is on show yet"
    server.close()
    with pytest.raises(OSError):
        ask(server, "/")


def test_every_data_file_of_a_profile_is_served() -> None:
    assert {f".{e}" for e in paths._DATA | paths._LAYER_IMAGES} <= set(KINDS)


def test_the_buttons_of_the_page_have_a_name_before_their_plugin_loads(tmp_path: Path) -> None:
    site = Site(tmp_path)
    site.shown = Shown(tmp_path, "demo", "Demo", 1)
    held = dict(re.findall(r'(\w\w): \(\) => import\("\./(dist/chunks/[^"]+)"\)', start()))
    assert {"fr", "en"} <= held.keys()
    keys = set(re.findall(r'labelKey: "([^"]+)"', start()))
    for path in held.values():
        found = site.find(path)
        assert found is not None and isinstance(found[0], bytes), path
        names = json.loads(found[0].decode().removeprefix("export default ").rstrip(";\n"))
        assert keys and keys <= names.keys()
