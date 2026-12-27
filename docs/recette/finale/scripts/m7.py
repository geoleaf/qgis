# SPDX-License-Identifier: GPL-2.0-or-later
"""M-7 in the open QGIS, against the throwaway container. KEY and STEP are given beforehand."""

import subprocess

from geoleaf_studio.output.sftp import Server
from geoleaf_studio.profile.commands import rename
from geoleaf_studio.ui.export_tab import SERVER as TO_SERVER

WITH = "geoleaf-qgis-sftp"
PLACE = "/srv/carte s/profiles"


def there(command):
    flags = subprocess.CREATE_NO_WINDOW
    return subprocess.run(
        ["wsl.exe", "-e", "docker", "exec", WITH, "sh", "-c", command],
        capture_output=True,
        check=False,
        creationflags=flags,
    ).stdout.decode()


def label():
    return there(f"cat '{PLACE}'/*/profile.json | grep -m1 '\"label\"'").strip()


def send(dock, wait_for=150):
    out = dock.export_tab
    dock.tabs.setCurrentWidget(out)
    out.button.click()
    pump(wait_for, lambda: out.button.isEnabled() and not out.report.text().endswith("…"))
    return out.report.text()


project = QgsProject()
project.read(str(DEMO))
project.setFileName(str(BASE / "m7.qgz"))
dock = window(project, "m7")
out = dock.export_tab
asked = []
out.agrees = lambda q: bool(asked.append(q)) or True
out.servers.servers.save([Server("Essai", "127.0.0.1", PLACE, "essai", 52222, key=KEY)])
out.servers.fill()
out.form.setCurrentIndex(out.form.findData(TO_SERVER))
if STEP == 1:
    out.calls.asks = lambda q: bool(asked.append(q))
    for x in dock.studio.layers():
        if x.name() in ("Communes", "Routes", "Mairies (API)") and is_exportable(x):
            dock.studio.tick([x.id()], True)
    dock.studio.set_label("Avant")
    refused = send(dock)
    empty = there(f"ls '{PLACE}'")
    out.calls.asks = lambda q: bool(asked.append(q)) or True
    first = send(dock)
    shot(dock, "m7_envoye")
    served = label()
    trees = next(x for x in dock.studio.layers() if x.name().startswith("Arbres"))
    dock.studio.tick([trees.id()], True)
    dock.studio.execute(rename("Après", "avant"))
    broken = send(dock)
    shot(dock, "m7_coupure")
    still = label()
    again = send(dock)
    say(
        "M-7",
        questions=asked,
        cle_refusee=refused,
        rien_ecrit=empty,
        envoi=first,
        servie=served,
        coupure=broken,
        encore_servie=still,
        reprise=again,
        puis=label(),
        coupe_a=there("cat /tmp/guet.log"),
        restes=there(f"find '{PLACE}' -name '.geoleaf-*'"),
    )
    project.write()
else:
    before = there(f"cd '{PLACE}' && find . -type f -exec sha256sum {{}} + | sha256sum")
    trees = [x.id() for x in dock.studio.layers() if x.name() == "Communes"]
    dock.studio.tick(trees[:1], True)
    text = send(dock)
    shot(dock, "m7_cle_changee")
    say(
        "M-7 clé changée",
        questions=asked,
        rapport=text,
        intact=before
        == there(f"cd '{PLACE}' && find . -type f -exec sha256sum {{}} + | sha256sum"),
    )
close(dock, project)
