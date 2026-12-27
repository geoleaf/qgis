# SPDX-License-Identifier: GPL-2.0-or-later
"""Sending a profile: a cut anywhere leaves a whole map in service."""

import base64
import gzip
import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from geoleaf_studio.output import publish, sftp
from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.output.publish import MovedError, NotProfileError, There, look, send
from geoleaf_studio.output.sftp import (
    AddressError,
    CommandError,
    HostKey,
    KeyChangedError,
    KeyUnknownError,
    RefusedError,
    Server,
    UnreachableError,
)
from geoleaf_studio.profile.draft import DataAsset
from geoleaf_studio.profile.publish import content_named, published
from tests.fake_server import SERVER, FakeClient
from tests.test_build import profile

DATA = "layers/v/data/v.geojson"


def staged(parent: Path, label: str, data: bytes) -> Path:
    """The profile as it is sent: its data named after its content."""
    asset = DataAsset(DATA, len(data), hashlib.sha256(data).hexdigest())
    made = profile()
    documents = {n: dict(d) for n, d in made.documents.items()}
    documents["profile.json"]["label"] = label
    documents["layers/v/v_config.json"]["data"] = {"file": "v.geojson"}
    out = published(
        made.__class__(**{**vars(made), "documents": documents, "assets": {DATA: asset}})
    )
    folder = parent / label / out.profile.id
    folder.mkdir(parents=True)
    write_documents(folder, out.profile)
    for name in out.files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def served(place: Path) -> tuple[str, bytes]:
    """What a page reads: `profile.json`, its bundle, the data the bundle names."""
    main = json.loads((place / "profile.json").read_text(encoding="utf-8"))
    text = (place / main["bundleFile"]).read_bytes()
    assert hashlib.sha256(text).hexdigest()[:16] == main["bundleFile"].split(".")[1]
    file = re.search(rb'"file": "(v-[0-9a-f]{8}\.geojson)"', text)
    assert file is not None
    data = (place / "layers/v/data" / file[1].decode()).read_bytes()
    assert hashlib.sha256(data).hexdigest().startswith(file[1].decode()[2:10])
    return main["label"], data


@pytest.fixture
def client(tmp_path: Path) -> FakeClient:
    (tmp_path / "serveur/srv/profiles").mkdir(parents=True)
    return FakeClient(tmp_path / "serveur")


def go(client: FakeClient, folder: Path) -> publish.Sent:
    return send(client, folder, look(client, folder.name), lambda _share: True)


def test_the_data_takes_the_name_of_its_content(tmp_path: Path) -> None:
    folder = staged(tmp_path, "Un", b"un")
    digest = hashlib.sha256(b"un").hexdigest()
    name = content_named(DATA, digest)
    assert name == f"layers/v/data/v-{digest[:8]}.geojson" and (folder / name).is_file()
    assert content_named(name, "0" * 64) == "layers/v/data/v-00000000.geojson"
    assert content_named(name, digest) == name
    assert not (folder / DATA).exists()
    config = json.loads((folder / "layers/v/v_config.json").read_text(encoding="utf-8"))
    assert config["data"]["file"] == Path(name).name


def test_a_file_named_by_nothing_keeps_its_name() -> None:
    made = profile()
    asset = DataAsset("layers/v/data/seul.csv", 1, "ab" * 32)
    out = published(made.__class__(**{**vars(made), "assets": {asset.path: asset}}))
    assert list(out.files) == [asset.path] and out.profile.bundle_text == made.bundle_text


def test_a_cut_at_any_command_leaves_a_whole_map_and_can_be_resumed(
    client: FakeClient, tmp_path: Path
) -> None:
    old, new = staged(tmp_path, "Avant", b"vieux"), staged(tmp_path, "Après", b"neuf")
    place = client.root / "srv/profiles" / old.name
    go(client, old)
    before = {p: p.read_bytes() for p in place.rglob("*") if p.is_file()}
    client.count = 0
    go(client, new)
    commands, seen = client.count, set()
    for cut in range(commands + 1):
        shutil.rmtree(place)
        for file, content in before.items():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        client.count, client.cut = 0, cut
        if cut < commands:
            with pytest.raises(UnreachableError):
                go(client, new)
        else:
            go(client, new)
        shown = served(place)
        assert shown in (("Avant", b"vieux"), ("Après", b"neuf")), cut
        seen.add(shown[0])
        client.cut = 10**9
        go(client, new)
        assert served(place) == ("Après", b"neuf")
        assert not list(place.rglob(".geoleaf-*")), "a resumed sending leaves nothing aside"
    assert seen == {"Avant", "Après"} and commands > 20


def test_a_first_sending_shows_nothing_before_its_end(client: FakeClient, tmp_path: Path) -> None:
    folder = staged(tmp_path, "Un", b"un")
    place = client.root / "srv/profiles" / folder.name
    go(client, folder)
    commands = client.count
    for cut in range(commands):
        shutil.rmtree(place, ignore_errors=True)
        client.count, client.cut = 0, cut
        with pytest.raises(UnreachableError):
            go(client, folder)
        if (place / "profile.json").exists():
            assert served(place)[0] == "Un"
        client.cut = 10**9
        go(client, folder)
        assert served(place)[0] == "Un"


def test_what_is_there_is_not_sent_again_and_the_rest_is_told(
    client: FakeClient, tmp_path: Path
) -> None:
    first = go(client, staged(tmp_path, "Un", b"un"))
    again = go(client, staged(tmp_path / "b", "Un", b"un"))
    assert (first.spared, again.spared, again.unread) == (0, 1, ())
    other = go(client, staged(tmp_path, "Deux", b"deux"))
    assert len(other.unread) == 2, "the former data and the former bundle"
    assert all((client.root / "srv/profiles/carte_ete" / n).is_file() for n in other.unread)
    assert other.address == "sftp://exemple/srv/profiles/carte_ete"


def test_compressed_copies_never_outlive_their_file(client: FakeClient, tmp_path: Path) -> None:
    go(client, staged(tmp_path, "Un", b"un"))
    place = client.root / "srv/profiles/carte_ete"
    for name in ("profile.json.gz", "profile.json.br", "config/core/layers.json.gz"):
        (place / name).write_bytes(b"former")
    go(client, staged(tmp_path, "Deux", b"deux"))
    assert (
        gzip.decompress((place / "profile.json.gz").read_bytes())
        == (place / "profile.json").read_bytes()
    )
    assert not (place / "profile.json.br").exists()
    assert (place / "config/core/layers.json.gz").read_bytes() != b"former"


def test_a_profile_changed_meanwhile_is_left_alone(client: FakeClient, tmp_path: Path) -> None:
    folder = staged(tmp_path, "Un", b"un")
    agreed = look(client, "carte_ete")
    assert agreed == There()
    go(client, staged(tmp_path, "Autre", b"autre"))
    with pytest.raises(MovedError):
        send(client, folder, agreed, lambda _share: True)
    assert served(client.root / "srv/profiles/carte_ete")[0] == "Autre"
    assert look(client, "carte_ete").label == "Autre"


def test_a_folder_of_something_else_is_left_alone(client: FakeClient) -> None:
    place = client.root / "srv/profiles/carte_ete"
    place.mkdir()
    assert look(client, "carte_ete") == There()
    (place / "index.php").write_text("site", encoding="utf-8")
    with pytest.raises(NotProfileError):
        look(client, "carte_ete")
    client.server = Server("x", "exemple", "/srv/absent")
    with pytest.raises(CommandError):
        look(client, "carte_ete")


def test_a_former_profile_without_a_bundle_is_switched_first(
    client: FakeClient, tmp_path: Path
) -> None:
    place = client.root / "srv/profiles/carte_ete"
    (place / "config/core").mkdir(parents=True)
    (place / "profile.json").write_text('{"id": "carte_ete"}', encoding="utf-8")
    (place / "config/core/layers.json").write_text("former", encoding="utf-8")
    agreed = look(client, "carte_ete")
    assert not agreed.bundled
    folder, client.count = staged(tmp_path, "Un", b"un"), 0
    send(client, folder, agreed, lambda _share: True)
    commands = client.count
    for cut in range(commands):
        shutil.rmtree(place)
        (place / "config/core").mkdir(parents=True)
        (place / "profile.json").write_text('{"id": "carte_ete"}', encoding="utf-8")
        (place / "config/core/layers.json").write_text("former", encoding="utf-8")
        client.count, client.cut = 0, cut
        with pytest.raises(UnreachableError):
            send(client, folder, agreed, lambda _share: True)
        if "bundleFile" not in json.loads((place / "profile.json").read_text(encoding="utf-8")):
            assert (place / "config/core/layers.json").read_text(encoding="utf-8") == "former"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("host", "-oProxyCommand=calc"),
        ("host", "a b"),
        ("host", "a;b"),
        ("host", ""),
        ("user", "-x"),
        ("user", "a b"),
        ("port", 70000),
        ("folder", ""),
        ("folder", "/"),
        ("folder", '/a"\nrm b'),
        ("folder", "/a*"),
        ("jump", "-oProxyCommand=calc"),
        ("jump", "u@h:port"),
        ("jump", "u@h;calc"),
        ("key", 'c"d'),
    ],
)
def test_nothing_typed_becomes_an_option_or_a_pattern(field: str, value: object) -> None:
    server = Server(**{**vars(SERVER), field: value})
    with pytest.raises(AddressError) as caught:
        server.check()
    assert caught.value.reason == field


def test_an_address_as_people_write_them_is_taken() -> None:
    for host in ("srv-dev", "carte.exemple.fr", "192.0.2.7", "2001:db8::1", "a"):
        Server("x", host, "~/profiles", "jean.dupont", 2222, "moi@rebond:22").check()
    assert Server("x", "h", "~/cartes/").place("p") == "cartes/p"
    assert str(Server("x", "h", "/a", jump="u@[2001:db8::1]:22").through()) == "u@2001:db8::1:22"


def test_what_ssh_says_is_understood() -> None:
    kinds = {
        "No ED25519 host key is known for x…\nHost key verification failed.": KeyUnknownError,
        "@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.": (
            KeyChangedError
        ),
        "u@h: Permission denied (publickey).\nConnection closed": RefusedError,
        "ssh: Could not resolve hostname h: Name or service not known\nConnection closed": (
            UnreachableError
        ),
        "ssh: connect to host h port 22: Connection refused\nConnection closed": UnreachableError,
        'dest open "/x": Permission denied': CommandError,
        "": UnreachableError,
    }
    for said, kind in kinds.items():
        assert type(sftp._why(255, said)) is kind, said
    refused = sftp._why(255, "ssh: connect to host h: Connection refused\nConnection closed")
    assert refused is not None and "refused" in refused.reason
    assert sftp._why(0, "Warning") is None


def test_the_fingerprint_is_the_one_ssh_shows() -> None:
    blob = base64.b64encode(b"essai").decode()
    digest = base64.b64encode(hashlib.sha256(b"essai").digest()).decode().rstrip("=")
    shown = HostKey(SERVER.hop, f"[exemple]:22 ssh-ed25519 {blob}").fingerprint
    assert shown == f"ssh-ed25519 SHA256:{digest}"
