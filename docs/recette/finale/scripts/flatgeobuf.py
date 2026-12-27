# SPDX-License-Identifier: GPL-2.0-or-later
"""QG-06, QG-14 and the title of a profile already written. `commun.py` is executed before."""

project = QgsProject()
project.read(str(DEMO))
dock = window(project, "fgb")
trees = next(x for x in dock.studio.layers() if x.name().startswith("Arbres"))
node = project.layerTreeRoot().findLayer(trees.id())
node.setItemVisibilityCheckedParentRecursive(True)
dock.studio.tick([trees.id()], True)
page = tab(dock, "Couches")
dock.layers_tab.select(trees.id())
pump(3)
panel = dock.layers_tab.panel
before = panel.weight.text() if hasattr(panel, "weight") else ""
panel.format.setCurrentIndex(panel.format.findText("FlatGeobuf"))
panel.format.activated.emit(panel.format.currentIndex())
pump(4)
shot(dock, "fgb_couche")
text = export(dock, BASE / "sorties" / "fgb", agree=lambda *a: True)
path = next((BASE / "sorties" / "fgb").iterdir())
readme = (path / "README.md").read_text("utf-8")
# The title changes after a first export: where does the next one go?
asked = []
name = tab(dock, "Projet").name
name.setText("Arbres de Guyane")
name.editingFinished.emit()
pump(0.5)
again = export(dock, BASE / "sorties" / "fgb", agree=lambda *a: bool(asked.append(a)) or True)
say(
    "FlatGeobuf et titre",
    rapport=text,
    fichiers=[(p.name, p.stat().st_size) for p in path.rglob("*.fgb")],
    lisezmoi=[x for x in readme.splitlines() if "flatgeobuf" in x],
    dossiers=[p.name for p in (BASE / "sorties" / "fgb").iterdir()],
    questions=asked,
    rapport_apres_titre=again.split("\n")[:2],
)
close(dock, project)
