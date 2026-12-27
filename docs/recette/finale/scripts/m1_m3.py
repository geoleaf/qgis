# SPDX-License-Identifier: GPL-2.0-or-later
"""M-1, M-2, M-3 in the open QGIS. `commun.py` is executed before, in the same scope."""

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsRectangle,
    QgsVectorLayer,
)

D = BASE / "demo" / "donnees"

# M-1: a new project, three layers, three projections
project = QgsProject()
project.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
found = [
    QgsVectorLayer(f"{D / 'guyane.gpkg'}|layername=communes", "Communes neuves", "ogr"),
    QgsVectorLayer(str(D / "routes.fgb"), "Routes neuves", "ogr"),
    QgsVectorLayer(str(D / "cours_eau.geojson"), "Cours d'eau neufs", "ogr"),
]
points = QgsVectorLayer("Point?crs=EPSG:2154&field=nom:string", "Points neufs", "memory")
from qgis.core import QgsFeature, QgsGeometry, QgsPointXY  # noqa: E402

to = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), points.crs(), project)
for name, x, y in (
    ("Cayenne", -52.33, 4.93),
    ("Kourou", -52.65, 5.16),
    ("Maripasoula", -54.03, 3.64),
):
    one = QgsFeature(points.fields())
    one.setAttributes([name])
    one.setGeometry(QgsGeometry.fromPointXY(to.transform(QgsPointXY(x, y))))
    points.dataProvider().addFeature(one)
points.updateExtents()
found = [found[0], found[1], points]
for layer in found:
    assert layer.isValid(), layer.name()
    project.addMapLayer(layer)
project.setFileName(str(BASE / "neuf.qgz"))
project.write()
dock = window(project, "m1")
count = tick_all(dock)
tab(dock, "Couches")
shot(dock, "m1_couches")
text = export(dock, BASE / "sorties" / "m1", agree=lambda *a: True)
shot(dock, "m1_export")
extent = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), project.crs(), project)
area = extent.transformBoundingBox(QgsRectangle(-54.7, 2.0, -51.5, 6.0))
draw(project, [points, found[1], found[0]], area, project.crs(), "m1_qgis")
say(
    "M-1",
    couches=count,
    crs=[x.crs().authid() for x in found],
    rapport=text,
    comptes={x.name(): x.featureCount() for x in found},
)
close(dock, project)

# M-2: three styles or more, two ticked
project = QgsProject()
project.read(str(DEMO))
dock = window(project, "m2")
communes = next(
    x
    for x in project.mapLayers().values()
    if x.name() == "Communes" and x.styleManager().styles()[1:]
)
dock.studio.tick([communes.id()], True)
styles = communes.styleManager().styles()
dock.studio.set_styles(communes.id(), ["Intercommunalité", "Population"])
tab(dock, "Couches")
dock.layers_tab.select(communes.id())
shot(dock, "m2_couches")
text = export(dock, BASE / "sorties" / "m2", agree=lambda *a: True)
shot(dock, "m2_export")
# QGIS empties the credit of a layer that is cloned: the styles are drawn on a second reading of the project.
beside = QgsProject()
beside.read(str(DEMO))
drawn = beside.mapLayer(communes.id())
for style in ("Intercommunalité", "Population"):
    drawn.styleManager().setCurrentStyle(style)
    where = QgsCoordinateTransform(drawn.crs(), QgsCoordinateReferenceSystem("EPSG:3857"), beside)
    draw(
        beside,
        [drawn],
        where.transformBoundingBox(drawn.extent()),
        QgsCoordinateReferenceSystem("EPSG:3857"),
        f"m2_qgis_{style[:5]}",
    )
del drawn
beside.clear()
say("M-2", styles_qgis=styles, rapport=text)

# M-3: what is not carried over
pick = {"Lieux d'intérêt", "Communes", "Stations météo (fictif)", "Routes", "Aérodromes"}
for layer in project.mapLayers().values():
    if layer.name() in pick and is_exportable(layer) and not dock.studio.linked(layer.id()):
        dock.studio.tick([layer.id()], True)
for layer in project.mapLayers().values():
    if dock.studio.linked(layer.id()):
        dock.studio.set_styles(layer.id(), layer.styleManager().styles())
text = export(dock, BASE / "sorties" / "m3", agree=lambda *a: True)
shot(dock, "m3_export")
losses = {
    x.name(): {s: [str(o) for o in found] for s, found in dock.studio.losses(x.id()).items()}
    for x in project.mapLayers().values()
    if dock.studio.linked(x.id())
}
say("M-3", rapport=text, pertes=losses)
close(dock, project)
