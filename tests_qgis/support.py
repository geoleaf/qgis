# SPDX-License-Identifier: GPL-2.0-or-later
"""What the tests under QGIS share: a small layer, a stand-in for QGIS, an export to the end."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsGeometry,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsRendererCategory,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtWidgets import QMainWindow

from geoleaf_studio.output.folder import look_at, look_at_file, target_in
from geoleaf_studio.reader.task import Destination
from geoleaf_studio.ui.studio import Studio

PATIENCE = 60  # seconds


def cities(project: QgsProject) -> QgsVectorLayer:
    """Three points in Lambert 93: categorized and labelled in one style, starred in the other."""
    uri = "Point?crs=EPSG:2154&field=nom:string&field=rang:int&field=note:string"
    layer = QgsVectorLayer(uri, "Villes à voir", "memory")
    rows = [
        ("Paris", 1, 652000, 6862000),
        ("Lyon", 2, 842000, 6520000),
        ("Brest", 3, 146000, 6837000),
    ]
    for name, rank, x, y in rows:
        feature = QgsFeature(layer.fields())
        feature.setAttributes([name, rank])
        feature.setGeometry(QgsGeometry.fromWkt(f"POINT({x} {y})"))
        layer.dataProvider().addFeature(feature)
    layer.updateExtents()
    colors = {1: "200,0,0,255", 2: "0,0,200,255"}
    symbols = {
        k: QgsMarkerSymbol.createSimple({"color": v, "size": "3", "outline_width": "0.2"})
        for k, v in colors.items()
    }
    categories = [QgsRendererCategory(k, s, f"Rang {k}") for k, s in symbols.items()]
    layer.setRenderer(QgsCategorizedSymbolRenderer("rang", categories))
    settings, text = QgsPalLayerSettings(), QgsTextFormat()
    settings.fieldName = "nom"
    text.setSize(11)
    settings.setFormat(text)
    settings.scaleVisibility, settings.minimumScale, settings.maximumScale = True, 9000000, 0
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    layer.setScaleBasedVisibility(True)
    layer.setMinimumScale(20000000)
    layer.setMaximumScale(1000)
    layer.styleManager().addStyleFromLayer("étoiles")
    layer.styleManager().setCurrentStyle("étoiles")
    layer.renderer().updateSymbols(QgsMarkerSymbol.createSimple({"name": "star"}))
    layer.styleManager().setCurrentStyle(layer.styleManager().styles()[0])
    layer.setSubsetString("rang < 3")
    project.addMapLayer(layer)
    return layer


class FakeIface:
    """What the plugin asks of QGIS, on a bare window: counts what is added and removed."""

    def __init__(self) -> None:
        self.window = QMainWindow()
        self.actions: list[object] = []

    def mainWindow(self) -> QMainWindow:
        return self.window

    def addPluginToWebMenu(self, _: str, action: object) -> None:
        self.actions.append(action)

    def removePluginWebMenu(self, _: str, action: object) -> None:
        self.actions.remove(action)

    def addDockWidget(self, area: object, dock: object) -> None:
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock: object) -> None:
        self.window.removeDockWidget(dock)


def wait(until: Callable[[], bool]) -> None:
    """Lets QGIS live until something is true."""
    end = time.monotonic() + PATIENCE
    while not until():
        assert time.monotonic() < end, "trop long"
        QCoreApplication.processEvents()
        time.sleep(0.002)


def export(studio: Studio, parent: Path, zipped: bool = False) -> tuple[Any, Any]:
    """The result and the error of an export run to its end, over what is there."""
    out: list[Any] = []
    name = studio.draft.id
    path = parent / f"{name}.zip" if zipped else target_in(parent, name)
    to = Destination(path, zipped, look_at_file(path) if zipped else look_at(path))
    studio.export(to, "essai", lambda *found: out.extend(found))
    wait(lambda: bool(out))
    return out[0], out[1]


def studio_of(project: QgsProject, layers: list[QgsVectorLayer], name: str) -> Studio:
    """A studio where these layers are ticked."""
    studio = Studio(project)
    studio.set_label(name)
    studio.tick([layer.id() for layer in layers], True)
    return studio


def disc(color: str, **more: str) -> QgsMarkerSymbol:
    return QgsMarkerSymbol.createSimple({"color": color, "name": "circle", **more})


def image(size: int) -> QImage:
    out = QImage(size, size, QImage.Format.Format_ARGB32)
    out.fill(QColor("white"))
    return out
