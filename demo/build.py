# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the demo project of the roadmap: `make demo`, under the Python of QGIS.

Local data comes from `demo/sources/`, written again in several formats and projections; services
stay online. Nothing here touches the project open in QGIS. Content: `demo/README.md`.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.dont_write_bytecode = True
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
from osgeo import gdal, osr
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsLayerTreeModel,
    QgsMapLayer,
    QgsMapThemeCollection,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerJoinInfo,
)
from qgis.PyQt.QtCore import QDate, QStandardPaths, QUrl

from demo import styles

gdal.UseExceptions()

SOURCES = Path(__file__).resolve().parent / "sources"
PROJECT = "guyane.qgz"
UTM22 = "EPSG:2972"
SEED = 973
TREES = 120_000
TITLE = "Guyane — démonstration GeoLeaf Studio"
IGN = "© IGN, BD TOPO, Licence Ouverte 2.0"
INVENTED = "Données fictives, GeoLeaf Studio"

Layers = dict[str, QgsMapLayer]


class DemoError(RuntimeError):
    """The project cannot be built as described."""


def source(name: str) -> QgsVectorLayer:
    return checked(QgsVectorLayer(str(SOURCES / f"{name}.geojson"), name, "ogr"))


def checked(layer: QgsMapLayer) -> QgsMapLayer:
    if not layer.isValid():
        raise DemoError(f"Couche invalide : {layer.name()} — {layer.error().summary()}")
    return layer


def written(layer: QgsVectorLayer, target: Path, crs: str, table: str = "") -> str:
    """Writes the layer in the format of the file name; returns the source QGIS opens."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = {".gpkg": "GPKG", ".fgb": "FlatGeobuf", ".geojson": "GeoJSON"}[
        target.suffix
    ]
    options.fileEncoding = "UTF-8"
    options.layerName = table or target.stem
    if table and target.exists():
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        )
    if layer.isSpatial():
        to = QgsCoordinateReferenceSystem(crs)
        options.ct = QgsCoordinateTransform(layer.crs(), to, QgsProject())
        # A municipality may have islands: the strict formats want one kind for all.
        options.forceMulti = layer.geometryType() != Qgis.GeometryType.Point
    context = QgsProject().transformContext()
    result = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(target), context, options)
    if result[0] != QgsVectorFileWriter.WriterError.NoError:
        raise DemoError(f"{target.name} : {result[1]}")
    return f"{target}|layername={table}" if table else str(target)


def memory(uri: str, name: str, rows: Iterable[tuple[str, list[object]]]) -> QgsVectorLayer:
    """A layer of invented features: a WKT (may be empty) and its attributes."""
    layer = checked(QgsVectorLayer(uri, name, "memory"))
    features = []
    for wkt, values in rows:
        feature = QgsFeature(layer.fields())
        feature.setAttributes(values)
        if wkt:
            feature.setGeometry(QgsGeometry.fromWkt(wkt))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    return layer


def open_vector(uri: str, name: str, credit: str, provider: str = "ogr") -> QgsVectorLayer:
    layer = checked(QgsVectorLayer(uri, name, provider))
    layer.serverProperties().setAttribution(credit)
    return layer


# --- Local data


def municipalities(data: Path) -> Layers:
    """Surfaces in UTM 22 North, five styles, a join with a table without geometry."""
    gpkg = data / "guyane.gpkg"
    uri = written(source("communes"), gpkg, UTM22, "communes")
    layer = open_vector(uri, "Communes", "© Etalab, geo.api.gouv.fr, Licence Ouverte 2.0")
    names = {"nom": "Commune", "insee": "Code INSEE", "epci": "Intercommunalité"}
    for field, alias in {**names, "population": "Population (hab.)"}.items():
        layer.setFieldAlias(layer.fields().indexOf(field), alias)
    layer.setMapTipTemplate("<b>[% nom %]</b><br>[% population %] habitants")
    rows = [("", [code, name]) for code, (name, _) in styles.EPCI.items()]
    fields = "NoGeometry?field=code:string&field=nom_epci:string"
    table = memory(fields, "Intercommunalités", rows)
    listed = open_vector(written(table, gpkg, "", "epci"), "Intercommunalités (table)", INVENTED)
    join = QgsVectorLayerJoinInfo()
    join.setJoinLayer(listed)
    join.setJoinFieldName("code")
    join.setTargetFieldName("epci")
    join.setPrefix("")
    join.setUsingMemoryCache(True)
    layer.addJoin(join)
    looks = {
        "Population": styles.population,
        "Densité (expression)": styles.density,
        "Intercommunalité": styles.grouping,
        "Limites": styles.outline,
        "Dégradé (non repris)": styles.shaded,
    }
    styles.dress(layer, looks)
    return {"communes": layer, "epci": listed}


def networks(data: Path) -> Layers:
    """Lines: rivers in GeoJSON, roads in FlatGeobuf; surfaces of airfields in GeoPackage."""
    uri = written(source("cours_eau"), data / "cours_eau.geojson", "EPSG:4326")
    rivers = open_vector(uri, "Cours d'eau", IGN)
    looks = {"Importance": styles.rivers, "Largeur par donnée": styles.rivers_by_width}
    styles.dress(rivers, looks)
    uri = written(source("routes"), data / "routes.fgb", "EPSG:3857")
    roads = open_vector(uri, "Routes", IGN)
    looks = {
        "Classes": styles.roads,
        "Liseré": styles.cased_roads,
        "Règles et échelles": styles.ruled_roads,
    }
    styles.dress(roads, looks)
    uri = written(source("aerodromes"), data / "guyane.gpkg", UTM22, "aerodromes")
    airfields = open_vector(uri, "Aérodromes", IGN)
    looks = {"Usage": styles.airfields, "Centroïdes (non repris)": styles.airfield_points}
    styles.dress(airfields, looks)
    return {"rivers": rivers, "roads": roads, "airfields": airfields}


def places(data: Path) -> Layers:
    """Points read from a CSV by the text provider, filtered, five styles."""
    path = data / "lieux.csv"
    found = json.loads((SOURCES / "lieux.geojson").read_text(encoding="utf-8"))["features"]
    with path.open("w", encoding="utf-8", newline="") as out:
        rows = csv.writer(out)
        rows.writerow(["nom", "categorie", "nature", "lon", "lat"])
        for feature in found:
            told = feature["properties"]
            here = feature["geometry"]["coordinates"]
            rows.writerow([told["nom"] or "", told["categorie"], told["nature"], *here])
    uri = f"{QUrl.fromLocalFile(str(path)).toString()}?type=csv&xField=lon&yField=lat"
    uri += "&crs=EPSG:4326&detectTypes=yes"
    layer = open_vector(uri, "Lieux d'intérêt", IGN, "delimitedtext")
    layer.setSubsetString("\"nom\" <> ''")
    looks = {
        "Catégories": styles.places,
        "Pictogrammes SVG": styles.place_icons,
        "Règles": styles.ruled_places,
        "Grappes": styles.clusters,
        "Carte de chaleur": styles.heat,
    }
    styles.dress(layer, looks)
    return {"places": layer}


def invented(data: Path, trees: int) -> Layers:
    """Made up points: one field of each type, a hostile text, and a layer heavy enough to weigh."""
    draw = random.Random(SEED)  # noqa: S311  drawing dots, not keys
    towns = {"Cayenne": (-52.33, 4.93), "Kourou": (-52.65, 5.16), "Maripasoula": (-54.03, 2.64)}
    towns |= {"Saint-Laurent": (-54.03, 5.5), "Saül": (-53.21, 3.62), "Oiapoque": (-51.8, 3.9)}
    rows = []
    for rank, (town, (x, y)) in enumerate(towns.items()):
        note = "<script>alert('x')</script> & <b>gras</b>" if not rank else None
        opened = QDate(2015 + rank, 1 + rank, 10)
        values = [f"Station {town}", 1800 + 380 * rank, 25.5 + rank / 10, rank % 2 == 0, opened]
        rows.append((f"POINT({x} {y})", [*values, "https://geoleaf.dev", note]))
    fields = "field=nom:string&field=pluie_mm:integer&field=temp_moy:double&field=active:bool"
    fields += "&field=ouverture:date&field=lien:string&field=note:string"
    drawn = memory(f"Point?crs=EPSG:4326&{fields}", "Stations", rows)
    uri = written(drawn, data / "guyane.gpkg", "EPSG:4326", "stations")
    stations = open_vector(uri, "Stations météo (fictif)", INVENTED)
    looks = {
        "Simple": styles.stations,
        "Taille par donnée": styles.stations_by_size,
        "Symbole double": styles.stations_ringed,
    }
    styles.dress(stations, looks)
    dots = (
        (
            f"POINT({draw.gauss(-52.31, 0.04):.6f} {draw.gauss(4.9, 0.03):.6f})",
            [i, draw.choice(["Wapa", "Angélique", "Manguier", "Palmier"]), draw.randint(2, 40)],
        )
        for i in range(trees)
    )
    fields = "field=numero:integer&field=essence:string&field=hauteur_m:integer"
    drawn = memory(f"Point?crs=EPSG:4326&{fields}", "Arbres", dots)
    uri = written(drawn, data / "arbres.fgb", "EPSG:4326")
    heavy = open_vector(uri, "Arbres (fictif, couche lourde)", INVENTED)
    styles.dress(heavy, {"Points": styles.trees})
    return {"stations": stations, "trees": heavy}


def odd_cases(data: Path) -> Layers:
    """What an export must survive: no feature, no geometry, parts, a name already taken."""
    empty = memory("Polygon?crs=EPSG:4326&field=nom:string", "vide", [])
    square = "((-53 {0}, -52.9 {0}, -52.9 {1}, -53 {1}, -53 {0}))"
    parts = f"MULTIPOLYGON({square.format(4, 4.1)}, {square.format(4.2, 4.3)})"
    rows: list[tuple[str, list[object]]] = [(parts, ["Deux morceaux"]), ("", ["Sans géométrie"])]
    mixed = memory("MultiPolygon?crs=EPSG:4326&field=nom:string", "parties", rows)
    gpkg = data / "cas_limites.gpkg"
    out: Layers = {}
    for key, layer, name in (
        ("empty", empty, "Couche vide"),
        ("parts", mixed, "Parties multiples & géométrie nulle"),
        ("twin", mixed, "Communes"),
    ):
        out[key] = open_vector(written(layer, gpkg, "EPSG:4326", key), name, INVENTED)
        styles.dress(out[key], {"défaut d'essai": styles.outline})
    return out


def relief(data: Path) -> Layers:
    """An invented relief: a local raster, which GeoLeaf does not read as such."""
    across, up = np.meshgrid(np.linspace(0, 1, 300), np.linspace(0, 1, 340))
    hills = ((0.5, 0.45, 0.2, 700), (0.3, 0.7, 0.12, 450), (0.7, 0.25, 0.15, 550))
    height = sum(h * np.exp(-((across - x) ** 2 + (up - y) ** 2) / s**2) for x, y, s, h in hills)
    path = data / "relief.tif"
    made = gdal.GetDriverByName("GTiff").Create(
        str(path), 300, 340, 1, gdal.GDT_Int16, ["COMPRESS=DEFLATE"]
    )
    made.SetGeoTransform((-54.6, 0.01, 0, 5.7, 0, -0.01))
    system = osr.SpatialReference()
    system.ImportFromEPSG(4326)
    made.SetProjection(system.ExportToWkt())
    made.GetRasterBand(1).WriteArray(height.astype("int16"))
    del made
    layer = checked(QgsRasterLayer(str(path), "Relief (fictif, raster local)"))
    layer.serverProperties().setAttribution(INVENTED)
    layer.setOpacity(0.6)
    return {"relief": layer}


# --- Services


def tiles(url: str, zoom: int) -> str:
    """The source of an XYZ layer; its address is a value among others, hence encoded."""
    return f"type=xyz&zmin=0&zmax={zoom}&url={bytes(QUrl.toPercentEncoding(url)).decode()}"


def wmts(layer: str, picture: str) -> str:
    capabilities = "https://data.geopf.fr/wmts?SERVICE%3DWMTS%26REQUEST%3DGetCapabilities"
    return (
        f"crs=EPSG:3857&format=image/{picture}&layers={layer}&styles=normal"
        f"&tileMatrixSet=PM&url={capabilities}"
    )


def wms(layer: str) -> str:
    look = "crs=EPSG:3857&dpiMode=7&format=image/png&styles"
    return f"{look}&layers={layer}&url=https://data.geopf.fr/wms-r/wms"


def rasters() -> Layers:
    """Basemaps (XYZ, WMTS), served images (WMS), and an address that carries a key."""
    ign = "© IGN, Géoplateforme"
    # Invented key and host: such an address must be refused by the export (task 6.3).
    keyed = "https://tuiles.example.invalid/{z}/{x}/{y}.png?apikey=CLE-FACTICE"
    osm = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    plan, photos = "GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "ORTHOIMAGERY.ORTHOPHOTOS"
    found = {
        "osm": ("OpenStreetMap (XYZ)", tiles(osm, 19), "© contributeurs OpenStreetMap, ODbL"),
        "plan": ("Plan IGN (WMTS)", wmts(plan, "png"), ign),
        "photos": ("Photos aériennes (WMTS)", wmts(photos, "jpeg"), ign),
        "cover": ("Occupation du sol 2018 (WMS)", wms("LANDCOVER.CLC18_DOM"), f"{ign}, CLC"),
        "shade": (
            "Ombrage du relief (WMS)",
            wms("ELEVATION.ELEVATIONGRIDCOVERAGE.SHADOW"),
            ign,
        ),
        "keyed": ("Fond à clé d'API (factice)", tiles(keyed, 18), INVENTED),
    }
    out: Layers = {}
    for key, (name, uri, credit) in found.items():
        out[key] = checked(QgsRasterLayer(uri, name, "wms"))
        out[key].serverProperties().setAttribution(credit)
    out["cover"].setOpacity(0.6)
    out["shade"].setOpacity(0.4)
    return out


def remote_vectors() -> Layers:
    """A WFS layer, and a GeoJSON read from the address of an API."""
    uri = (
        "pagingEnabled='default' srsname='EPSG:4326' typename='PRSF_BDD_GUF_2023:prs_guf' "
        "url='https://data.geopf.fr/wfs/ows' version='2.0.0'"
    )
    served = open_vector(uri, "Points de secours en forêt (WFS)", "© IGN, Géoplateforme", "WFS")
    styles.dress(served, {"Simple": styles.rescue_points})
    api = "https://geo.api.gouv.fr/departements/973/communes?format=geojson&geometry=mairie"
    credit = "© Etalab, geo.api.gouv.fr, Licence Ouverte 2.0"
    halls = open_vector(f"{api}&fields=nom,code,population", "Mairies (API)", credit)
    styles.dress(halls, {"Simple": styles.town_halls})
    return {"served": served, "halls": halls}


# --- Project

GROUPS = {
    "Lieux": ("halls", "places", "stations"),
    "Transports": ("airfields", "roads"),
    "Hydrographie": ("rivers",),
    "Administratif": ("communes", "epci"),
    "Environnement": ("served", "cover", "shade", "relief"),
    "Cas limites": ("trees", "empty", "parts", "twin", "keyed"),
    "Fonds de carte": ("plan", "photos", "osm"),
}
# Theme: the layers it shows, and the style of those that leave their first one.
THEMES: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {
    "Découverte": (("halls", "places", "roads", "rivers", "communes", "plan"), {}),
    "Transports": (("airfields", "roads", "osm"), {"roads": "Règles et échelles"}),
    "Nature": (("rivers", "served", "cover", "shade", "plan"), {}),
    "Administratif": (("halls", "communes", "osm"), {"communes": "Intercommunalité"}),
    "Satellite": (("places", "communes", "photos"), {"communes": "Limites"}),
}


def arrange(project: QgsProject, layers: Layers) -> None:
    """Groups the layers, then records the themes; the first one is left on."""
    root = project.layerTreeRoot()
    for title, keys in GROUPS.items():
        group = root.addGroup(title)
        for key in keys:
            if key in layers:
                project.addMapLayer(layers[key], False)
                group.addLayer(layers[key]).setExpanded(False)
    nodes = {key: root.findLayer(layer) for key, layer in layers.items()}
    model = QgsLayerTreeModel(root)
    first = {
        key: layer.styleManager().currentStyle()
        for key, layer in layers.items()
        if isinstance(layer, QgsVectorLayer)
    }
    for name, (shown, looks) in reversed(THEMES.items()):
        for key, node in nodes.items():
            node.setItemVisibilityChecked(key in shown)
            if key in first:
                look = looks.get(key, first[key])
                layers[key].styleManager().setCurrentStyle(look)
        record = QgsMapThemeCollection.createThemeFromCurrentState(root, model)
        project.mapThemeCollection().insert(name, record)


def describe(project: QgsProject) -> None:
    project.setTitle(TITLE)
    web = QgsCoordinateReferenceSystem("EPSG:3857")
    project.setCrs(web)
    around = QgsRectangle(-54.7, 2.0, -51.5, 5.9)
    to = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), web, project)
    view = QgsReferencedRectangle(to.transformBoundingBox(around), web)
    project.viewSettings().setDefaultViewExtent(view)
    about = project.metadata()
    about.setTitle(TITLE)
    credits = f"{IGN} ; © Etalab, Licence Ouverte 2.0 ; © contributeurs OpenStreetMap, ODbL"
    about.setAbstract(f"Projet d'essai : données ouvertes de Guyane et données fictives. {credits}")
    project.setMetadata(about)


def build(folder: Path, online: bool = True, trees: int = TREES) -> QgsProject:
    """Writes the project and its data under `folder`, which must be empty or absent."""
    target = folder / PROJECT
    if folder.exists() and any(folder.iterdir()):
        raise DemoError(f"Le dossier n'est pas vide, rien n'y est écrit : {folder}")
    data = folder / "donnees"
    data.mkdir(parents=True)
    layers: Layers = {}
    for made in (municipalities(data), networks(data), places(data), invented(data, trees)):
        layers |= made
    layers |= odd_cases(data) | relief(data)
    if online:
        layers |= rasters() | remote_vectors()
    project = QgsProject()
    describe(project)
    arrange(project, layers)
    if not project.write(str(target)):
        raise DemoError(f"Projet non écrit : {project.error()}")
    return project


def main() -> None:
    documents = QStandardPaths.StandardLocation.DocumentsLocation
    usual = Path(QStandardPaths.writableLocation(documents)) / "GeoLeaf-demo"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=usual)
    parser.add_argument("--offline", action="store_true", help="leave the services out")
    args = parser.parse_args()
    app = QgsApplication([], False)
    app.initQgis()
    try:
        project = build(args.folder, not args.offline)
    except DemoError as error:
        raise SystemExit(str(error)) from error
    print(f"{args.folder / PROJECT} : {len(project.mapLayers())} couches", flush=True)
    # In this order: a layer that outlives the application takes the process down.
    project.clear()
    del project
    app.exitQgis()


if __name__ == "__main__":
    main()
