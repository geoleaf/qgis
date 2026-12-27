# SPDX-License-Identifier: GPL-2.0-or-later
"""Sending from the window: what is asked, what is said, and the way back."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsMarkerSymbol,
    QgsPathResolver,
    QgsProject,
    QgsRendererCategory,
    QgsSvgMarkerSymbolLayer,
    QgsSymbolLayerUtils,
)
from qgis.PyQt.QtCore import QCoreApplication

from geoleaf_studio.output.memory import Memory
from geoleaf_studio.output.servers import Servers
from geoleaf_studio.output.sftp import HostKey, KeyUnknownError
from geoleaf_studio.profile.paths import PROFILE_FILE
from geoleaf_studio.ui.dock import StudioDock
from geoleaf_studio.ui.export_tab import SERVER as TO_SERVER
from geoleaf_studio.ui.export_tab import ExportTab
from geoleaf_studio.ui.server_words import ServerText
from geoleaf_studio.ui.servers import ServerPicker, ServersDialog
from tests.fake_server import SERVER, FakeClient
from tests_qgis.support import cities, wait

HOSPITAL = "health/health_hospital.svg"
UNDER_WAY = ("…",)


@contextmanager
def _window() -> Iterator[tuple[StudioDock, FakeClient, Path]]:
    """A window on a small layer, whose only server is a folder."""
    with tempfile.TemporaryDirectory() as name:
        folder, project = Path(name), QgsProject()
        (folder / "serveur/srv/profiles").mkdir(parents=True)
        servers, client = Servers(folder / "reglages"), FakeClient(folder / "serveur")
        servers.client = lambda _server: client
        layer = cities(project)
        project.setFileName(str(folder / "essai.qgz"))  # tells whose copy comes back
        dock = StudioDock(project)
        dock.studio.memory = Memory(folder / "memoire")
        dock.studio.set_label("Carte")
        dock.studio.tick([layer.id()], True)
        servers.save([SERVER])
        tab = dock.export_tab
        tab.servers.servers = servers
        tab.servers.fill()
        tab.form.setCurrentIndex(tab.form.findData(TO_SERVER))
        try:
            yield dock, client, folder / "serveur/srv/profiles/carte"
        finally:
            dock.release()
            dock.deleteLater()
            project.clear()


def _send(tab: ExportTab) -> str:
    tab.button.click()
    wait(lambda: tab.button.isEnabled() and not tab.report.text().endswith(UNDER_WAY))
    return str(tab.report.text())


def _label(place: Path) -> str:
    return str(json.loads((place / PROFILE_FILE).read_text("utf-8"))["label"])


def test_a_profile_is_sent_then_replaced_only_when_the_user_agrees() -> None:
    with _window() as (dock, _client, place):
        tab, asked = dock.export_tab, []
        tab.agrees = lambda question: bool(asked.append(question))
        assert "sftp://exemple/srv/profiles/carte" in _send(tab) and not asked
        assert _label(place) == "Carte"
        dock.studio.set_label("Carte")
        before = (place / PROFILE_FILE).read_bytes()
        _send(tab)
        assert len(asked) == 1 and len(asked[0].split("\n\n")) == 1, asked
        assert (place / PROFILE_FILE).read_bytes() == before
        (place / PROFILE_FILE).write_bytes(before + b"\n")
        _send(tab)
        assert len(asked[1].split("\n\n")) == 2, "a change made elsewhere is told"
        tab.agrees = lambda _question: True
        assert "1" in _send(tab) and (place / PROFILE_FILE).read_bytes() == before


def test_a_server_never_seen_has_its_key_accepted_first() -> None:
    with _window() as (dock, client, place):
        tab, run, trusted, asked = dock.export_tab, client.run, [], []
        key = HostKey(SERVER.hop, "exemple ssh-ed25519 ZXNzYWk=")

        def closed(*args: Any, **more: Any) -> Any:
            if not trusted:
                raise KeyUnknownError("inconnue")
            return run(*args, **more)

        client.run, client.unknown, client.trust = closed, lambda _go_on: key, trusted.append
        tab.calls.asks = lambda question: bool(asked.append(question))
        assert _send(tab) == ServerText().refused(KeyUnknownError())
        assert key.fingerprint in asked[0] and not trusted and not place.exists()
        tab.calls.asks = lambda _question: True
        _send(tab)
        assert trusted == [key] and _label(place) == "Carte"


def test_a_cut_is_told_and_the_map_in_service_stays() -> None:
    with _window() as (dock, client, place):
        tab = dock.export_tab
        tab.agrees = lambda _question: True
        _send(tab)
        dock.studio.set_label("Carte")
        layer = dock.studio.layers()[0]
        layer.setSubsetString("")
        client.cut, client.count = 12, 0
        said = _send(tab)
        assert "Connection closed" in said and _label(place) == "Carte"
        client.cut = 10**9
        _send(tab)
        assert len(list((place / "layers/villes_a_voir/data").glob("*.geojson"))) == 2


def test_cancelling_stops_the_sending() -> None:
    with _window() as (dock, client, place):
        tab, run = dock.export_tab, client.run

        def slow(commands: Any, folder: Path, go_on: Any = lambda _done: True) -> Any:
            if any(c.startswith("put") for c in commands):
                dock.studio.cancel()
            return run(commands, folder, go_on)

        client.run = slow
        _send(tab)
        assert not (place / PROFILE_FILE).exists()


def _iconed(dock: StudioDock, *names: str) -> None:
    """Gives the layer a symbol that goes out as an icon."""
    categories = []
    for rank, icon in enumerate(names, 1):
        found = QgsSymbolLayerUtils.svgSymbolNameToPath(icon, QgsPathResolver())
        symbol = QgsMarkerSymbol([QgsSvgMarkerSymbolLayer(found, 6)])
        categories.append(QgsRendererCategory(rank, symbol, str(rank)))
    layer = dock.studio.layers()[0]
    manager = layer.styleManager()
    for name in manager.styles():
        if name != manager.currentStyle():
            manager.removeStyle(name)
    layer.setRenderer(QgsCategorizedSymbolRenderer("rang", categories))


def test_the_icons_of_a_copy_are_found_again() -> None:
    for known in (True, False):
        with _window() as (dock, _client, place):
            _iconed(dock, HOSPITAL)
            _send(dock.export_tab)
            assert len(list((place / "icons").glob("qgis-*.svg"))) == 1
            copy = place.parents[3] / "copie" / "carte"
            shutil.copytree(place, copy)
            if not known:
                dock.studio.memory = Memory(place.parents[3] / "ailleurs")
            dock.open_profile(copy)
            wait(lambda: not dock.studio.is_busy())
            if known:
                _iconed(dock, HOSPITAL, "sport/sport_soccer.svg")
            _send_again(dock, place)
            taxonomy = json.loads((place / "config/plugins/taxonomy.json").read_text("utf-8"))
            address = taxonomy["icons"]["spriteUrl"].partition("carte/")[2]
            assert (place / address).is_file(), (known, address)
            symbols = (place / address).read_text("utf-8").count("<symbol")
            assert symbols == (2 if known else 1), (known, symbols)


def test_a_copy_of_what_was_sent_comes_back_without_a_change() -> None:
    """The data has another name on the server: the map must not lose it on the way back."""
    for known in (True, False):
        with _window() as (dock, _client, place):
            _send(dock.export_tab)
            copy = place.parents[3] / "copie" / "carte"
            shutil.copytree(place, copy)
            document = json.loads((copy / PROFILE_FILE).read_text("utf-8"))
            document["label"] = "Retouchée"
            (copy / PROFILE_FILE).write_text(json.dumps(document), encoding="utf-8")
            if not known:
                dock.studio.memory = Memory(place.parents[3] / "ailleurs")
            dock.open_profile(copy)
            wait(lambda: not dock.studio.is_busy())
            _send_again(dock, place)
            bundle = json.loads(next(iter(_bundles(place))).read_text("utf-8"))
            file = bundle["layerConfigs"]["villes_a_voir"]["data"]["file"]
            data = place / "layers/villes_a_voir/data" / file
            assert data.is_file(), (known, file)
            assert not known or _label(place) == "Retouchée"


def _send_again(dock: StudioDock, place: Path) -> None:
    dock.export_tab.agrees = lambda _question: True
    for old in _bundles(place):
        old.unlink()
    for old in (place / "layers/villes_a_voir/data").iterdir():
        old.unlink()
    for old in (place / "icons").glob("*"):
        old.unlink()
    assert "sftp://" in _send(dock.export_tab), dock.export_tab.report.text()


def _bundles(place: Path) -> list[Path]:
    return list(place.glob("profile-bundle.*.json"))


def test_the_servers_are_kept_on_this_computer_once_they_can_be_used() -> None:
    with tempfile.TemporaryDirectory() as folder:
        servers = Servers(Path(folder))
        dialog = ServersDialog(servers)
        assert not dialog.host.isEnabled()
        dialog.add.click()
        dialog.host.setText("-oProxyCommand=calc")
        dialog.host.textEdited.emit("")
        dialog.accept()
        assert not servers.all() and dialog.said.text()
        for field, text in ((dialog.host, "exemple"), (dialog.folder, "~/profiles")):
            field.setText(text)
            field.textEdited.emit(text)
        dialog.port.setValue(2222)
        dialog.accept()
        kept = servers.all()
        assert [(s.host, s.folder, s.port) for s in kept] == [("exemple", "~/profiles", 2222)]
        picker = ServerPicker(servers)
        assert picker.current() == kept[0]
        dialog.deleteLater()
        QCoreApplication.processEvents()
