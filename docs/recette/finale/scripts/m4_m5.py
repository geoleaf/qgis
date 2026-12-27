# SPDX-License-Identifier: GPL-2.0-or-later
"""M-4 and M-5 in the open QGIS. `commun.py` is executed before, in the same scope."""

from geoleaf_studio.ui.collection import CollectionEditor  # noqa: F401
from geoleaf_studio.ui.file_form import FileForm

# M-4: one setting in each tab, kept, reopened, undone
project = QgsProject()
project.read(str(DEMO))
mine = BASE / "m4.qgz"
project.setFileName(str(mine))
dock = window(project, "m4")
empty = dock.studio.draft
tick_all(dock)
changed = {}
for title in ("Projet", "Carte", "Modules", "Couches"):
    page = tab(dock, title)
    if title == "Couches":
        communes = next(x for x in dock.studio.layers() if x.name() == "Communes")
        dock.layers_tab.select(communes.id())
        inner = page.findChildren(type(dock.tabs))[0]
        inner.setCurrentIndex(1)
        pump(0.5)
    if title == "Modules":
        for row in range(page.list.count()):
            item = page.list.item(row)
            page.list.setCurrentRow(row)
            pump(0.2)
            if item.text() == "legend" or (
                not page.form.isVisible() and item.text().startswith("print")
            ):
                item.setCheckState(Qt.CheckState.Checked)
                pump(0.4)
                break
    form = next(f for f in page.findChildren(FileForm) if f.isVisible())
    form.refresh()
    rows = [
        r
        for r in form._page().rows
        if r.switch.isVisible() and r.switch.isEnabled() and not r.switch.isChecked()
    ]
    if rows:
        rows[0].switch.click()
        pump(0.3)
        changed[title] = rows[0].param.key
    shot(dock, f"m4_{title.lower()}")
assert set(changed) == {"Projet", "Carte", "Modules", "Couches"}, changed
after = dock.studio.draft
steps = len(dock.studio.session.past)
project.write()
again = QgsProject()
again.read(str(mine))
second = window(again, "m4")
same = second.studio.draft == after
back = 0
while dock.undo.isEnabled() and back < 30:
    dock.undo.trigger()
    back += 1
undone = dock.studio.draft == empty
while dock.redo.isEnabled():
    dock.redo.trigger()
say(
    "M-4",
    regles=changed,
    gestes=steps,
    rouvert_identique=same,
    annule_exact=undone,
    retabli_exact=dock.studio.draft == after,
)
close(second, again)
close(dock, project)

# M-5: the heavy layer, its weight, its cancelling
project = QgsProject()
project.read(str(DEMO))
dock = window(project, "m5")
trees = next(x for x in dock.studio.layers() if x.name().startswith("Arbres"))
dock.studio.tick([trees.id()], True)
tab(dock, "Couches")
dock.layers_tab.select(trees.id())
pump(20, lambda: dock.studio.weight(trees.id()) is not None)
weight = dock.studio.weight(trees.id())
shot(dock, "m5_poids")
out = BASE / "sorties" / "m5"
out.mkdir(parents=True, exist_ok=True)
view = dock.export_tab
view.agrees = lambda *a: True
view.folder.setFilePath(str(out))
dock.tabs.setCurrentWidget(view)
view.button.click()
gaps, last = [], time.time()
end = time.time() + 1.2
while time.time() < end:
    QCoreApplication.processEvents()
    gaps.append(time.time() - last)
    last = time.time()
running = not view.button.isEnabled()
shot(dock, "m5_en_cours")
stop = next(b for b in view.findChildren(type(view.button)) if b.text() == "Annuler")
stop.click()
pump(60, lambda: view.button.isEnabled())
left = [p.name for p in out.iterdir()]
cancelled = view.report.text()
shot(dock, "m5_annule")
text = export(dock, out, agree=lambda *a: True)
size = max((p.stat().st_size, p.name) for p in out.rglob("*") if p.is_file())
view.button.click()
pump(1.0)
kept = digest(out)
stop.click()
pump(60, lambda: view.button.isEnabled())
say(
    "M-5",
    poids_estime=weight,
    poids_reel=size,
    en_cours=running,
    plus_long_gel_s=round(max(gaps), 3),
    apres_annulation=left,
    message=cancelled,
    rapport=text,
    remplacement_annule_intact=digest(out) == kept and len(list(out.iterdir())) == 1,
)
close(dock, project)
