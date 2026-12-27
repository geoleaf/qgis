# SPDX-License-Identifier: GPL-2.0-or-later
"""Sending a profile: a cut anywhere leaves a whole map in service."""

import base64
import gzip
import hashlib
import json
import re
import secrets
import shlex
import shutil
from pathlib import Path

import pytest

from geoleaf_studio.output import publish, sftp
from geoleaf_studio.output.folder import write_documents
from geoleaf_studio.output.memory import Memory, Seen
from geoleaf_studio.output.publish import (
    LateError,
    Mark,
    MovedError,
    NotProfileError,
    Terms,
    There,
    look,
    send,
)
from geoleaf_studio.output.servers import Servers
from geoleaf_studio.output.sftp import (
    AddressError,
    CommandError,
    CutError,
    HostKey,
    KeyChangedError,
    KeyRevokedError,
    KeyUnknownError,
    RefusedError,
    Server,
    UnreachableError,
)
from geoleaf_studio.output.spread import Group, spread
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


MARK = Mark("a" * 8)
MARKS: list[str] = []


def go(client: FakeClient, folder: Path) -> publish.Sent:
    """Sends as the window does: with a mark of its own, clearing what the ones before left."""
    mark = Mark(secrets.token_hex(4), tuple(MARKS))
    MARKS.append(mark.own)
    return send(client, folder, Terms(look(client, folder.name), mark), lambda _share: True)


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
            with pytest.raises((UnreachableError, LateError)):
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
        with pytest.raises((UnreachableError, LateError)):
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


def test_the_documents_of_the_last_sending_are_not_sent_again(
    client: FakeClient, tmp_path: Path
) -> None:
    first = go(client, staged(tmp_path, "Un", b"un"))
    place, folder = client.root / "srv/profiles/carte_ete", staged(tmp_path, "Deux", b"un")
    before = client.count
    whole = send(
        client, folder, Terms(look(client, "carte_ete"), MARK, first.documents), lambda _s: True
    )
    assert whole.files == 1 and client.count - before < 30, "only the main file holds the label"
    assert served(place)[0] == "Deux"
    (place / "config/core/layers.json").write_text("cut", encoding="utf-8")
    go_on = Terms(look(client, "carte_ete"), MARK, whole.documents)
    send(client, folder, go_on, lambda _share: True)
    assert json.loads((place / "config/core/layers.json").read_text(encoding="utf-8"))


def test_the_first_failure_stops_the_other_connections(client: FakeClient, tmp_path: Path) -> None:
    shares: list[float] = []
    groups = [Group([f'mkdir "/srv/{n}"', f'rmdir "/srv/{n}"'], n) for n in range(24)]
    said = spread(client, groups, tmp_path, lambda share: not shares.append(share))
    assert len(said) == 24 and all(len(own) == 2 for own in said) and shares[-1] == 1
    groups[3] = Group(['rmdir "/srv/absent"'])
    with pytest.raises(CommandError):
        spread(client, groups, tmp_path, lambda _share: True)
    with pytest.raises(CutError):
        spread(client, [Group(['-rm "/srv/none"'])] * 8, tmp_path, lambda _share: False)
    assert spread(client, [], tmp_path, lambda _share: True) == []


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
        send(client, folder, Terms(agreed, MARK), lambda _share: True)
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
    send(client, folder, Terms(agreed, MARK), lambda _share: True)
    commands = client.count
    for cut in range(commands):
        shutil.rmtree(place)
        (place / "config/core").mkdir(parents=True)
        (place / "profile.json").write_text('{"id": "carte_ete"}', encoding="utf-8")
        (place / "config/core/layers.json").write_text("former", encoding="utf-8")
        client.count, client.cut = 0, cut
        with pytest.raises((UnreachableError, LateError)):
            send(client, folder, Terms(agreed, MARK), lambda _share: True)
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
        ("jump", "2001:db8::1"),
        ("jump", "exemple"),
        ("key", "/a/${HOME}/k"),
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
    Server("x", "h", "/a", key=r"C:\Users\Zoé\.ssh\id_ed25519").check()
    assert Server("x", "h", "~/cartes/").place("p") == "cartes/p"
    assert str(Server("x", "h", "/a", jump="u@[2001:db8::1]:22").through()) == "u@2001:db8::1:22"


def test_what_ssh_says_is_understood() -> None:
    kinds = {
        "No ED25519 host key is known for x…\nHost key verification failed.": KeyUnknownError,
        "@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.": (
            KeyChangedError
        ),
        "@ WARNING: REVOKED HOST KEY DETECTED! @\nHost key verification failed.": KeyRevokedError,
        "u@h: Permission denied (publickey).\nConnection closed": RefusedError,
        "ssh: Could not resolve hostname h: Name or service not known\nConnection closed": (
            UnreachableError
        ),
        "ssh: connect to host h port 22: Connection refused\nConnection closed": UnreachableError,
        "Connection to h closed by remote host.": UnreachableError,
        "client_loop: send disconnect: Broken pipe": UnreachableError,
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


def test_a_layer_named_data_is_no_data() -> None:
    names = ["layers/data/data_config.json", "layers/data/styles/a.json", "layers/data/data/a.json"]
    data, documents, _bundle = publish._sorted(names)
    assert data == names[2:] and documents == names[:2]


def renamed(documents: dict[str, dict[str, object]], *paths: str) -> dict[str, dict[str, object]]:
    made = profile()
    assets = {p: DataAsset(p, 1, "ab" * 32) for p in paths}
    whole = {**made.documents, **documents}
    out = published(made.__class__(**{**vars(made), "documents": whole, "assets": assets}))
    return {n: dict(out.profile.documents[n]) for n in documents}


def test_every_way_to_name_a_data_file_follows_it() -> None:
    new = "v-abababab.geojson"
    layers = {"layerTemplates": [{"instances": [{"id": "v", "dataFile": "v.geojson"}]}]}
    for given, wanted in (
        ({"file": "v.geojson"}, {"file": new}),
        ({"directory": "", "file": "data/v.geojson"}, {"directory": "", "file": f"data/{new}"}),
        (
            {"url": f"../profiles/carte_ete/{DATA}?v=2"},
            {"url": f"../profiles/carte_ete/{DATA[:-9]}{new}?v=2"},
        ),
        ({"realtime": {"fallbackUrl": DATA}}, {"realtime": {"fallbackUrl": f"{DATA[:-9]}{new}"}}),
    ):
        config = {"id": "v", "data": given}
        assert renamed({"layers/v/v_config.json": config}, DATA)["layers/v/v_config.json"] == {
            "id": "v",
            "data": wanted,
        }
    out = renamed({"config/core/layers.json": layers}, DATA)["config/core/layers.json"]
    assert out == {"layerTemplates": [{"instances": [{"id": "v", "dataFile": new}]}]}


def test_what_only_looks_like_a_data_file_stays() -> None:
    config = {
        "id": "v",
        "label": "v.geojson",
        "data": {"file": "v.geojson", "itemsPath": "v.geojson"},
        "link": {"url": f"https://autre.exemple/{DATA}"},
        "more": {"url": f"https://autre.exemple/profiles/carte_ete/{DATA}"},
        "styles": {"available": [{"file": "v.geojson"}]},
    }
    out = renamed({"layers/v/v_config.json": dict(config)}, DATA)["layers/v/v_config.json"]
    config["data"] = {"file": "v-abababab.geojson", "itemsPath": "v.geojson"}
    assert out["data"]["file"] == "v-abababab.geojson"
    assert {k: v for k, v in out.items() if k != "data"} == {
        k: v for k, v in config.items() if k != "data"
    }


def test_data_that_nothing_names_waits_for_the_new_map(client: FakeClient, tmp_path: Path) -> None:
    first, second = staged(tmp_path, "Un", b"un"), staged(tmp_path, "Deux", b"deux")
    for folder, content in ((first, b"1"), (second, b"2")):
        (folder / "layers/v/data/seul.csv").write_bytes(content)
    go(client, first)
    place, seen = client.root / "srv/profiles/carte_ete", set()
    alone = place / "layers/v/data/seul.csv"
    client.after = lambda _c: seen.add((served(place)[0], alone.read_bytes()))
    go(client, second)
    assert seen == {("Un", b"1"), ("Deux", b"1"), ("Deux", b"2")}


def test_two_sendings_at_once_never_share_a_file(client: FakeClient, tmp_path: Path) -> None:
    one, two = staged(tmp_path, "Un", b"un"), staged(tmp_path, "Deux", b"deux")
    agreed, put = look(client, "carte_ete"), []
    client.after = lambda c: put.append(c.split()[2]) if c.startswith("put") else None
    send(client, one, Terms(agreed, Mark("1" * 8)), lambda _share: True)
    first, put[:] = list(put), []
    send(client, two, Terms(look(client, "carte_ete"), Mark("2" * 8)), lambda _share: True)
    assert put and not {*first} & {*put}


def test_a_failure_after_the_switch_says_the_new_map_is_in_service(
    client: FakeClient, tmp_path: Path
) -> None:
    go(client, staged(tmp_path, "Un", b"un"))
    place = client.root / "srv/profiles/carte_ete"
    (place / "profile.json.gz").write_bytes(b"former")
    turned = []

    def after(command: str) -> None:
        if command.startswith("rename") and command.endswith('/profile.json"'):
            turned.append(client.count)
            client.cut = client.count

    client.after = after
    folder = staged(tmp_path, "Deux", b"deux")
    with pytest.raises(LateError) as caught:
        go(client, folder)
    assert turned and served(place)[0] == "Deux"
    assert caught.value.digest == hashlib.sha256((folder / "profile.json").read_bytes()).hexdigest()


def test_folders_a_strict_server_closes_are_opened(client: FakeClient, tmp_path: Path) -> None:
    client.umask = 0o077
    go(client, staged(tmp_path, "Un", b"un"))
    place = client.root / "srv/profiles/carte_ete"
    folders = [place, *(p for p in place.rglob("*") if p.is_dir())]
    assert len(folders) > 4 and {p.stat().st_mode & 0o777 for p in folders} == {0o755}
    rows = ["drwxrws---    3 1000     1000         4096 Dec 27 10:00 /srv/profiles/a/."]
    assert sftp.mode_of(rows) == 0o2770
    assert sftp.mode_of(["drwx******    ? 0 0 4096 Dec 27 10:00 ."]) is None


def test_a_layer_gone_is_told(client: FakeClient, tmp_path: Path) -> None:
    go(client, staged(tmp_path, "Un", b"un"))
    (client.root / "srv/profiles/carte_ete/layers/ancienne/data").mkdir(parents=True)
    assert "layers/ancienne/" in go(client, staged(tmp_path, "Deux", b"deux")).unread


def test_names_spelled_otherwise_by_the_client_are_known() -> None:
    row = "-rw-r--r--    1 0 0 12 Dec 27  2026 /srv/\\303\\251t\\303\\251/profile.json.gz"
    assert sftp.listed([row]) == {"profile.json.gz": 12}


def test_a_word_of_the_way_through_never_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    key = "/home/o'brien/d'$(touch pwned)/50%/k"
    monkeypatch.setattr(sftp.sys, "platform", "linux")
    assert shlex.split(sftp._shell(key)) == [key.replace("%", "%%")]
    assert sftp._shell("[%h]:%p") == "'[%h]:%p'"


def test_the_servers_outlive_the_memory_of_the_profiles(tmp_path: Path) -> None:
    servers, memory = Servers(tmp_path), Memory(tmp_path)
    servers.save([SERVER])
    servers.note("sftp://a", "x")
    for rank in range(30):
        memory.put(Seen(f"/p{rank}", "p", "", {}, {}, {}))
    assert servers.all() == [SERVER] and servers.last("sftp://a") == "x"


def test_a_sending_cut_short_leaves_its_mark_to_the_next(tmp_path: Path) -> None:
    servers = Servers(tmp_path)
    first = servers.begin("sftp://a")
    second = servers.begin("sftp://a")
    assert first.left == () and second.left == (first.own,) and first.own != second.own
    assert servers.begin("sftp://b").left == ()
    servers.note("sftp://a", "x")
    assert servers.begin("sftp://a").left == ()


def test_a_list_of_servers_that_cannot_be_read_is_never_emptied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    servers, file = Servers(tmp_path), tmp_path / "servers.json"
    servers.save([SERVER])
    with monkeypatch.context() as patch:

        def closed(_path: Path) -> bytes:
            raise PermissionError

        patch.setattr(Path, "read_bytes", closed)
        servers.begin("sftp://a")
        servers.note("sftp://a", "x")
        with pytest.raises(PermissionError):
            servers.save([])
    assert servers.all() == [SERVER]
    file.write_text("{abîmé", "utf-8")
    servers.save([])
    assert file.with_suffix(".damaged").read_text("utf-8") == "{abîmé"


def test_a_server_known_by_another_key_is_never_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keys held are asked to the real `ssh-keygen`: only the network is played."""
    if shutil.which("ssh-keygen") is None or shutil.which("ssh") is None:
        pytest.skip("OpenSSH absent")
    known = tmp_path / "known_hosts"
    line = "ssh-rsa " + base64.b64encode(b"\x00\x00\x00\x07ssh-rsa").decode()
    known.write_text(f"[autre]:2222 {line}\n[exemple]:2222 {line}\n", "utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "personne")
    said = KeyUnknownError("No ED25519 host key is known for x")
    for host, kind in (("exemple", KeyChangedError), ("jamais-vu", None)):
        client = sftp.Client(Server("x", host, "/a", port=2222), known)
        shown = HostKey(client.server.hop, "x ssh-ed25519 YQ==")
        monkeypatch.setattr(client, "_knock", lambda *_a: said)
        monkeypatch.setattr(client, "_shown", lambda *_a, key=shown: key)
        if kind is None:
            assert client.unknown() == shown
        else:
            with pytest.raises(kind):
                client.unknown()
