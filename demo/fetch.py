# SPDX-License-Identifier: GPL-2.0-or-later
"""Freezes the open data of the demo project into `demo/sources/`: `make demo-data`.

Run by hand, seldom: the files are versioned so that a test gives the same result every day.
Outlines are simplified, coordinates rounded. Sources and licences: `demo/README.md`.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shapely import force_2d
from shapely.geometry import mapping, shape

SOURCES = Path(__file__).resolve().parent / "sources"
API = "https://geo.api.gouv.fr/departements/973/communes"
WFS = "https://data.geopf.fr/wfs/ows"
GUYANE = "BBOX(geometrie,-54.7,2.0,-51.5,6.0,'CRS:84')"
CAYENNE = "BBOX(geometrie,-52.5,4.6,-52.0,5.1,'CRS:84')"
TIMEOUT = 50

Json = dict[str, Any]


def get(url: str, **query: str | int) -> Json:
    full = f"{url}?{urllib.parse.urlencode(query)}"
    with urllib.request.urlopen(full, timeout=TIMEOUT) as answer:  # noqa: S310  constant https
        found: Json = json.load(answer)
    return found


def wfs(name: str, where: str, count: int = 5000) -> list[Json]:
    """The features of an IGN layer; refuses a truncated answer."""
    answer = get(
        WFS,
        SERVICE="WFS",
        VERSION="2.0.0",
        REQUEST="GetFeature",
        TYPENAMES=name,
        OUTPUTFORMAT="application/json",
        SRSNAME="CRS:84",
        COUNT=count,
        CQL_FILTER=where,
    )
    features: list[Json] = answer["features"]
    if answer.get("numberMatched", len(features)) > len(features):
        raise SystemExit(f"{name} : réponse tronquée, {answer['numberMatched']} entités")
    return features


def save(name: str, features: list[Json], fields: dict[str, str], tolerance: float) -> None:
    """Keeps the chosen fields, renamed, and a light geometry in two dimensions."""
    out = []
    for feature in features:
        flat = force_2d(shape(feature["geometry"]))
        light = flat.simplify(tolerance)
        if light.is_empty:
            continue
        text = json.dumps(mapping(light))
        geometry = json.loads(text, parse_float=lambda v: round(float(v), 5))
        properties = {new: feature["properties"].get(old) for old, new in fields.items()}
        out.append({"type": "Feature", "properties": properties, "geometry": geometry})
    out.sort(key=lambda f: json.dumps(f, sort_keys=True))
    lines = ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in out)
    path = SOURCES / f"{name}.geojson"
    head = '{"type":"FeatureCollection","features":[\n'
    path.write_text(f"{head}{lines}\n]}}\n", encoding="utf-8", newline="\n")
    print(f"{path.name} : {len(out)} entités, {path.stat().st_size / 1024:.0f} Ko")


def communes() -> None:
    wanted = "nom,code,population,surface,codeEpci"
    found = get(API, format="geojson", geometry="contour", fields=wanted)["features"]
    fields = {"nom": "nom", "code": "insee", "population": "population"}
    save("communes", found, {**fields, "surface": "surface_ha", "codeEpci": "epci"}, 0.002)


def roads() -> None:
    found = wfs("BDTOPO_V3:troncon_de_route", f"importance IN ('1','2','3') AND {GUYANE}")
    fields = {"nature": "nature", "importance": "importance", "cpx_numero": "numero"}
    save("routes", found, {**fields, "largeur_de_chaussee": "largeur"}, 0.0005)


def rivers() -> None:
    found = wfs("BDTOPO_V3:cours_d_eau", f"importance IN ('1','2','3') AND {GUYANE}")
    save("cours_eau", found, {"toponyme": "nom", "importance": "importance"}, 0.003)


def airfields() -> None:
    found = wfs("BDTOPO_V3:aerodrome", GUYANE)
    fields = {"toponyme": "nom", "categorie": "categorie", "nature": "nature"}
    save("aerodromes", found, {**fields, "usage": "usage"}, 0.0001)


def places() -> None:
    found = wfs("BDTOPO_V3:zone_d_activite_ou_d_interet", CAYENNE)
    for feature in found:
        feature["geometry"] = mapping(shape(feature["geometry"]).representative_point())
    fields = {"toponyme": "nom", "categorie": "categorie", "nature": "nature"}
    save("lieux", found, fields, 0)


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    tasks: list[Callable[[], None]] = [communes, roads, rivers, airfields, places]
    with ThreadPoolExecutor(len(tasks)) as pool:
        for done in [pool.submit(task) for task in tasks]:
            done.result()


if __name__ == "__main__":
    main()
