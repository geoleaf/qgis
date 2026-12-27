# SPDX-License-Identifier: GPL-2.0-or-later
"""The styles against the reference pairs of the studio of GeoLeaf-JS: each `.qml` beside the style
written by hand for it. A difference is named here with its reason, or it is a failure; a named
one that no longer shows is a failure too, and so is one whose value has moved: what the reader
gives for each is held in `tests/fixtures/reference-held.json`.

After `qml-oracle.test.ts` in GeoLeaf-JS (MIT, © 2026 Mattieu Pottier).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from qgis.core import QgsVectorLayer

from geoleaf_studio.profile.validate import checker
from geoleaf_studio.reader.layers import read_styles, style_links, style_names

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
ORACLE, HELD = FIXTURES / "qml-oracle", FIXTURES / "reference-held.json"
HALF = {"scaleConfig:half": "seuils de l'oracle divisés par deux pour un ancien calcul d'échelle"}
HALF_LABELS = {"labelScale:half": HALF["scaleConfig:half"]}
HIDDEN = {"label.visibleByDefault": "étiquettes masquées par choix de la vitrine ; QGIS les montre"}
CAPITALS = {"label.field": "QGIS écrit l'étiquette en majuscules : elle sort en attribut calculé"}
BESIDE = {"label.offset": "QGIS pose l'étiquette à côté du point, l'oracle dessus"}
DASHES = {"style.dashArray": "tirets de l'oracle en pixels ; GeoLeaf les lit en largeurs de trait"}
BIG = {"style.radius": "points grossis à la main dans l'oracle", "style.weight": "trait nul"}
EDGE = {"style.paint": "contour du point translucide : GeoLeaf ne le lit que dans `paint`"}
EVEN = "motif serré : un fond uni de même encre, GeoLeaf n'en dessine que 2 %"
BY_HAND = "largeurs et couleurs retouchées à la main dans l'oracle"
EXPECTED: dict[str, dict[str, str]] = {
    "aires_protegees_nationales_sib/defaut": {**HALF, **HALF_LABELS, **HIDDEN},
    "cultures/defaut": BIG,
    "departements/defaut": {"scaleConfig": "seuils choisis à la main dans l'oracle", **DASHES},
    "hebergements/defaut": BIG,
    "pays/defaut": {"style.casing": "liseré désactivé écrit dans l'oracle", **DASHES},
    "pluviometrie_aout/defaut": {
        "legend": "libellés réécrits à la main dans l'oracle",
        **dict.fromkeys(("style.hatch", "style.fillColor", "style.fillOpacity"), EVEN),
    },
    "provinces/defaut": {**HALF, **HALF_LABELS, **HIDDEN, **CAPITALS, **DASHES},
    "provinces/par_population": {
        "when": "champ renommé dans l'oracle pour lire la colonne jointe",
        "legend": "les plages de l'oracle portent toutes le nom de la couche",
        **HIDDEN,
        **CAPITALS,
    },
    "reseau_ferroviaire/defaut": {
        **HALF,
        **DASHES,
        **dict.fromkeys(("style.casing", "style.color", "style.weight"), BY_HAND),
    },
    "routes_principales/defaut": {
        **HALF,
        **HALF_LABELS,
        **HIDDEN,
        **CAPITALS,
        **dict.fromkeys(("style.casing", "style.weight"), BY_HAND),
    },
    "sites_de_conservation_wdpa/defaut": {**HALF, **HALF_LABELS, **HIDDEN, **BESIDE, **EDGE},
    "villes_principales/defaut": {**HALF, **HALF_LABELS, **BESIDE},
    "villes_principales/population": {
        "scaleConfig": "l'oracle borne une couche que QGIS montre à toute échelle",
        **HALF_LABELS,
        **HIDDEN,
        **BESIDE,
    },
    "zones_de_conservation_wdpa/defaut": {
        **HALF,
        "style.hatch": "trame espacée à la main dans l'oracle, et penchée dans l'autre sens que Qt",
    },
}


def bare(name: Any) -> Any:
    return name.removeprefix("properties.") if isinstance(name, str) else name


def normal(when: dict[str, Any]) -> Any:
    """A condition by what it means: the oracle writes a range as `>=` and `<`."""
    both = when.get("all")
    if both and [c["operator"] for c in both] == [">=", "<"]:
        return bare(both[0]["field"]), "range", [c["value"] for c in both]
    if both:
        return "all", [normal(c) for c in both]
    kind = "range" if when["operator"] == "between" else when["operator"]
    return bare(when["field"]), kind, when.get("value")


def drawn(base: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
    out = {**base, **style} if style.get("extends") == "base" else dict(style)
    if out.get("hatch", {}).get("renderMode") == "pattern_only":
        out.pop("fillColor", None)
        out.pop("fillOpacity", None)
    if out.get("fillOpacity") == 0:
        out.pop("fillColor", None)
    return {k: v for k, v in out.items() if k not in ("extends", "shape")}


def looks(oracle: dict[str, Any], mine: dict[str, Any]) -> set[str]:
    return {
        f"style.{key}"
        for key in {*oracle, *mine}
        if oracle.get(key) != mine.get(key)
        and not (key not in oracle and key in ("lineJoin", "lineCap"))
    }


def scales(name: str, oracle: dict[str, Any], mine: dict[str, Any]) -> set[str]:
    def bounds(style: dict[str, Any]) -> list[Any]:
        return [(style.get(name) or {}).get(k) or None for k in ("minScale", "maxScale")]

    held, got = bounds(oracle), bounds(mine)
    if held == got:
        return set()
    half = held == [v and v / 2 for v in got]
    return {f"{name}:half" if half else name}


def aspects(oracle: dict[str, Any], mine: dict[str, Any]) -> set[str]:
    base, out = oracle.get("style", {}), set()
    # What draws nothing is not in the oracle: nulls, and what no class holds.
    rules = [
        r for r in mine.get("styleRules", []) if r["style"].get("fillOpacity") != 0 or "legend" in r
    ]
    named = oracle.get("styleRules", [])
    if len(rules) != len(named):
        out.add(f"rules {len(named)} {len(rules)}")
    if not named:
        out |= looks(drawn({}, base), drawn({}, mine["style"]))
    for held, got in zip(named, rules, strict=False):
        if normal(held["when"]) != normal(got["when"]):
            out.add("when")
        if held.get("legend", {}).get("label") != got.get("legend", {}).get("label"):
            out.add("legend")
        out |= looks(drawn(base, held["style"]), drawn({}, got["style"]))
    out |= scales("scaleConfig", oracle, mine) | scales("labelScale", oracle, mine)
    held, got = block(oracle), block(mine)
    return out | {f"label.{k}" for k in {*held, *got} if held.get(k) != got.get(k)}


def block(style: dict[str, Any]) -> dict[str, Any]:
    """The labels of a style; under the same key, a text is only the name of the style."""
    held = style.get("label")
    return held if isinstance(held, dict) else {}


def opened(path: Path) -> QgsVectorLayer:
    """The style on an empty layer of the geometry and the attributes it names."""
    oracle = json.loads(path.with_suffix(".json").read_text("utf-8"))
    text = path.read_text("utf-8")
    kinds = {"0": "Point", "1": "LineString", "2": "Polygon"}
    kind = kinds[text.split("<layerGeometryType>")[1][0]]
    fields = {}
    for rule in oracle.get("styleRules", []):
        for part in rule["when"].get("all", [rule["when"]]):
            value = part["value"]
            whole = "double" if isinstance(value, int | float) else "string"
            fields[bare(part["field"])] = whole
    for name in block(oracle).get("field"), *_attributes(text):
        if name:
            fields.setdefault(bare(name), "string")
    uri = "&".join(f"field={name}:{whole}" for name, whole in fields.items())
    layer = QgsVectorLayer(f"{kind}?crs=EPSG:4326&{uri}", "Couche", "memory")
    assert layer.loadNamedStyle(str(path))[1], path
    return layer


def _attributes(text: str) -> list[str]:
    found = [*text.split('attr="')[1:], *text.split('fieldName="')[1:]]
    return [part.split('"')[0] for part in found if part.split('"')[0].isidentifier()]


def value(aspect: str, mine: dict[str, Any]) -> Any:
    """What the reader gives for an aspect, on the default style and in each rule."""
    name, _, key = aspect.partition(".")
    name = name.partition(":")[0]
    rules = mine.get("styleRules", [])
    if name == "style":
        return [mine["style"].get(key), *(r["style"].get(key) for r in rules)]
    if name == "label" and key:
        return block(mine).get(key)
    if name in ("when", "legend"):
        return [r.get(name) for r in rules] or mine.get(name)
    return mine.get(name)


def test_reference_styles() -> None:
    judge, wrong = checker("style"), []
    held, got = json.loads(HELD.read_text("utf-8")), {}
    for path in sorted(ORACLE.glob("*/*.qml")):
        layer, name = opened(path), f"{path.parent.name}/{path.stem}"
        _, reading = read_styles(layer, style_links(style_names(layer)))[0]
        refused = judge.check({"id": "x", **reading.content})
        assert not refused, f"{name} : {refused}"
        oracle = json.loads(path.with_suffix(".json").read_text("utf-8"))
        found = aspects(oracle, reading.content)
        if found != set(EXPECTED.get(name, {})):
            wrong.append(f"{name} : {sorted(found)}")
        if reading.content.get("styleRules"):  # a feature of no class shows nothing
            assert reading.content["style"]["opacity"] == 0, name
        given = {a: value(a, reading.content) for a in sorted(EXPECTED.get(name, {}))}
        got[name] = {a: v for a, v in given.items() if v is not None}
    assert len(got) == 15 and not wrong, "\n".join(["", *wrong])
    moved = {n: {a: v for a, v in f.items() if held.get(n, {}).get(a) != v} for n, f in got.items()}
    assert got == held, json.dumps(moved, ensure_ascii=False)
