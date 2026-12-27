# SPDX-License-Identifier: GPL-2.0-or-later
"""What a QGIS project says beyond its layers: where it opens, its groups, its map themes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsLayerTreeLayer,
    QgsMapThemeCollection,
    QgsProject,
    QgsReferencedRectangle,
    QgsVectorLayer,
)

from ..profile.build import MAIN_THEME, Bounds, ProjectSpec, Section, ThemeSpec
from ..profile.paths import identifier
from ..profile.spec import LayerLink, Loss
from .layers import WGS84, clamped, stand_in

DEFAULT_SECTION = "geojson-default"
"""Where GeoLeaf lists the layers that name no section."""
_LANGUAGES = frozenset({"de", "en", "es", "fr", "it", "pt"})
Links = Mapping[str, LayerLink]


def _node(project: QgsProject, link: LayerLink) -> QgsLayerTreeLayer | None:
    return project.layerTreeRoot().findLayer(link.source)


def _groups(node: Any) -> list[Any]:
    """The groups that hold a node, outermost first."""
    out, group = [], node.parent() if node is not None else None
    while group is not None and group.parent() is not None:  # the root has no parent
        out.append(group)
        group = group.parent()
    return out[::-1]


def sections_of(project: QgsProject, links: Links, unnamed: str) -> dict[str, Section]:
    """The section of each layer: its group in QGIS, named with those around it, as GeoLeaf has one
    level only. `unnamed` is the title of the layers outside any group."""
    order = {la.id(): rank for rank, la in enumerate(project.layerTreeRoot().layerOrder())}
    made: dict[str, Section] = {}
    out: dict[str, Section] = {}
    for layer in sorted(links, key=lambda i: order.get(links[i].source, len(order))):
        groups = _groups(_node(project, links[layer]))
        title = " / ".join(g.name() for g in groups)
        if title not in made:
            taken = [s.id for s in made.values()]
            opened = all(g.isExpanded() for g in groups)
            named = Section(identifier(title, taken), title, opened) if title else None
            made[title] = named or Section(DEFAULT_SECTION, unnamed)
        out[layer] = made[title]
    return out


def _style(link: LayerLink, name: str) -> str:
    """The identifier of a named style, the default one when it does not go out."""
    return next((s.id for s in link.styles if s.name == name), link.styles[0].id)


def _themes(project: QgsProject, links: Links, label: str) -> tuple[list[ThemeSpec], list[Loss]]:
    """What the project shows now, then its map themes."""
    nodes = {i: _node(project, link) for i, link in links.items()}
    main = tuple(
        (i, node is None or node.isVisible(), links[i].styles[0].id) for i, node in nodes.items()
    )
    out, lost = [ThemeSpec(MAIN_THEME, label, main)], []
    collection: QgsMapThemeCollection = project.mapThemeCollection()
    by_source = {link.source: (i, link) for i, link in links.items()}
    for name in collection.mapThemes():
        shown: dict[str, str] = {}
        left = 0
        for record in collection.mapThemeState(name).layerRecords():
            layer = record.layer()
            held = by_source.get(layer.id()) if layer is not None else None
            if layer is None or not record.isVisible:
                continue
            if held is None:
                left += 1
                continue
            shown[held[0]] = _style(held[1], record.currentStyle)
            if record.currentStyle not in {s.name for s in held[1].styles}:
                lost.append(Loss("theme-style", name))
            elif record.usingLegendItems and record.checkedLegendItems != _ticked(
                stand_in(layer, record.currentStyle)
            ):
                lost.append(Loss("theme-classes", name))
        if left:
            lost.append(Loss("theme-layers" if shown else "theme-empty", name))
        if shown:
            taken = [t.id for t in out]
            layers = tuple((i, True, shown[i]) for i in links if i in shown)
            out.append(ThemeSpec(identifier(name, taken), name, layers))
    return out, lost


def _ticked(layer: QgsVectorLayer) -> set[str]:
    """The classes a style shows by itself, by their key in the legend."""
    renderer = layer.renderer()
    keys = [item.ruleKey() for item in renderer.legendSymbolItems() if item.isCheckable()]
    return {key for key in keys if renderer.legendSymbolItemChecked(key)}


def _view(project: QgsProject) -> Bounds | None:
    """The extent the project is set to open on, else its full extent when one is set."""
    settings = project.viewSettings()
    for box in (settings.defaultViewExtent(), settings.presetFullExtent()):
        found = _degrees(box, project)
        if found:
            return found
    return None


def _degrees(box: QgsReferencedRectangle, project: QgsProject) -> Bounds | None:
    if box.isNull() or box.isEmpty() or not box.crs().isValid():
        return None
    try:
        to = QgsCoordinateTransform(box.crs(), QgsCoordinateReferenceSystem(WGS84), project)
        found = to.transformBoundingBox(box)
    except QgsCsException:
        return None
    return clamped(found)


def project_of(project: QgsProject, links: Links, label: str, unnamed: str) -> ProjectSpec:
    """The project around these layers, given top first. `label` is that of the profile. No extent
    is asked of the layers: a remote one would cost a request."""
    themes, lost = _themes(project, links, label)
    sections = sections_of(project, links, unnamed)
    language = QgsApplication.locale()[:2]
    return ProjectSpec(
        bounds=_view(project),
        description=project.metadata().abstract().strip(),
        language=language if language in _LANGUAGES else "en",
        sections=tuple(dict.fromkeys(sections.values())),
        themes=tuple(themes),
        lost=tuple(dict.fromkeys(lost)),
    )
