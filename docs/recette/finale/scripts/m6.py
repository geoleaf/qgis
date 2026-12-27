# SPDX-License-Identifier: GPL-2.0-or-later
"""M-6 in the open QGIS, before (`STEP = 1`) and after (`STEP = 2`) the studio of GeoLeaf-JS."""

project = QgsProject()
mine = BASE / "m6.qgz"
place = BASE / "sorties" / "m6"
if STEP == 1:
    project.read(str(DEMO))
    project.setFileName(str(mine))
    dock = window(project, "m6")
    communes = next(x for x in dock.studio.layers() if x.name() == "Communes")
    dock.studio.tick([communes.id()], True)
    dock.studio.set_styles(communes.id(), ["Population", "Limites"])
    text = export(dock, place, agree=lambda *a: True)
    project.write()
    say("M-6 avant", rapport=text)
else:
    project.read(str(mine))
    dock = window(project, "m6")
    asked = []
    path = next(p for p in place.iterdir() if p.is_dir())
    before = digest(path)
    refused = export(dock, place, agree=lambda *a: bool(asked.append([str(x) for x in a])))
    say("M-6 refus", question=asked, rapport=refused, intact=digest(path) == before)
    shot(dock, "m6_conflit")
    dock.open_profile(path)
    pump(40, lambda: not dock.studio.is_busy())
    pump(1)
    shot(dock, "m6_ouvert")
    notice = dock.notice.text()
    communes = next(x for x in dock.studio.layers() if x.name() == "Communes")
    tied = dock.studio.linked(communes.id())
    tab(dock, "Couches")
    dock.layers_tab.select(communes.id())
    shot(dock, "m6_lien")
    first = export(dock, place, agree=lambda *a: True)
    same = {k for k, v in digest(path).items() if before.get(k) != v}
    communes.setSubsetString("population > 5000")
    count = communes.featureCount()
    dock.studio.take([tied[0]], frozenset({"data"}))
    pump(0.5)
    shot(dock, "m6_donnees")
    second = export(dock, place, agree=lambda *a: True)
    data = next(path.rglob("*.geojson"))
    config = json.loads(next(path.rglob("communes_config.json")).read_text("utf-8"))
    say(
        "M-6",
        avis=notice,
        lien=str(tied),
        sans_geste_change=sorted(same),
        rapport=second,
        entites=len(json.loads(data.read_text("utf-8"))["features"]),
        attendu=count,
        etiquette_studio=config.get("label"),
        styles=[p.name for p in path.rglob("styles/*.json")],
    )
close(dock, project)
