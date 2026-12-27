# SPDX-License-Identifier: GPL-2.0-or-later
"""The keyboard alone, then what must be refused: a password in a source, a hostile archive."""

import zipfile

from qgis.core import QgsRasterLayer
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication, QPushButton, QWidget

project = QgsProject()
project.read(str(DEMO))
secret = "https://essai:motdepasse-factice@tuiles.example.invalid/{z}/{x}/{y}.png"  # pragma: allowlist secret
from urllib.parse import quote  # noqa: E402

bad = QgsRasterLayer(
    "type=xyz&zmin=0&zmax=5&url=" + quote(secret, safe=""), "Fond à mot de passe (factice)", "wms"
)
project.addMapLayer(bad)
dock = window(project, "clavier")
tree = dock.layers_tab.tree
tab(dock, "Couches")
QApplication.setActiveWindow(dock)
tree.setFocus()
item = tree.topLevelItem(0)
tree.setCurrentItem(item)
QTest.keyClick(tree, Qt.Key.Key_Down)
QTest.keyClick(tree, Qt.Key.Key_Space)
pump(0.5)
ticked = [x.name() for x in dock.studio.layers() if dock.studio.linked(x.id())]
QTest.keySequence(dock, "Ctrl+Z")
pump(0.5)
undone = [x.name() for x in dock.studio.layers() if dock.studio.linked(x.id())]
if not undone == []:
    dock.undo.trigger()
QTest.keyClick(tree, Qt.Key.Key_Space)
pump(0.5)

# Every control is reached by the Tab key, tab by tab, and says what it is
nameless, reach = [], {}
for title in ("Projet", "Couches", "Carte", "Modules", "Validation", "Export"):
    page = tab(dock, title)
    want = [
        w
        for w in page.findChildren(QWidget)
        if w.isVisible() and w.isEnabled() and w.focusPolicy() & Qt.FocusPolicy.TabFocus
    ]
    chain, one = set(), dock
    for _ in range(20000):
        one = one.nextInFocusChain()
        chain.add(id(one))
        if one is dock:
            break
    reach[title] = (sum(id(w) in chain for w in want), len(want))
    for w in want:
        text = (
            getattr(w, "text", lambda: "")()
            if isinstance(w, QPushButton) or hasattr(w, "isChecked")
            else ""
        )
        if not (w.accessibleName() or text or w.toolTip()) and w.metaObject().className() not in (
            "QTabBar",
        ):
            nameless.append(f"{title}:{w.metaObject().className()}:{w.objectName()}")
tree_rows = {}


def walk(parent):
    for i in range(parent.childCount()):
        child = parent.child(i)
        if "mot de passe" in child.text(0) or "clé d'API" in child.text(0):
            tree_rows[child.text(0)] = [child.text(1), child.toolTip(1)]
            tree.scrollToItem(child)
        walk(child)


tab(dock, "Couches")
walk(tree.invisibleRootItem())
shot(dock, "refus_cles")
before = dock.studio.draft
dock.studio.tick([bad.id()], True)
forced = dock.studio.linked(bad.id()) is not None
kept = json.dumps(project.entryList("geoleaf_studio", "/") if hasattr(project, "entryList") else [])

# A hostile archive changes nothing
hostile = BASE / "hostile.zip"
with zipfile.ZipFile(hostile, "w") as archive:
    archive.writestr("carte/profile.json", '{"id":"carte","label":"x"}')
    archive.writestr("../../evade.txt", "x")
    archive.writestr("carte/layers/x/../../../evade.json", "{}")
draft = dock.studio.draft
dock.open_profile(hostile)
pump(30, lambda: not dock.studio.is_busy())
pump(0.5)
shot(dock, "refus_archive")
say(
    "Clavier et refus",
    coche=ticked,
    annule_ctrl_z=undone,
    atteints_par_tab=reach,
    sans_nom=sorted(set(nameless)),
    sources_a_secret=tree_rows,
    couche_a_secret_cochee=forced,
    archive=dock.notice.text(),
    brouillon_intact=dock.studio.draft == draft,
    evade=[
        str(p)
        for p in (BASE / "evade.txt", BASE.parent / "evade.txt", BASE / "evade.json")
        if p.exists()
    ],
)
close(dock, project)
