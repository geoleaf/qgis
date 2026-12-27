# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads vector layers of a project: every named style, and the data as WGS 84 GeoJSON.

The project is never touched: styles are switched on a clone of the layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication

from ..profile.build import LayerSpec, ProfileSpec, StyleSpec, identifier
from .style import read_style

WGS84 = "EPSG:4326"
_GEOMETRY = {
    Qgis.GeometryType.Point: "point",
    Qgis.GeometryType.Line: "polyline",
    Qgis.GeometryType.Polygon: "polygon",
}


class ExportError(RuntimeError):
    """The export cannot go on; the message is for the user, in their language."""


def read_styles(layer: QgsVectorLayer) -> tuple[StyleSpec, ...]:
    """Every named style, the current one first. Its name is read, never assumed: QGIS
    translates the one it creates."""
    current = layer.styleManager().currentStyle()
    names = sorted(layer.styleManager().styles(), key=lambda name: name != current)
    clone = layer.clone()
    out: list[StyleSpec] = []
    for name in names:
        clone.styleManager().setCurrentStyle(name)
        content, lost = read_style(clone)
        out.append(StyleSpec(identifier(name, (s.id for s in out)), name, content, lost))
    return tuple(out)


def _to_wgs84(layer: QgsVectorLayer, project: QgsProject) -> QgsCoordinateTransform:
    if not layer.crs().isValid():
        raise ExportError(
            QCoreApplication.translate(
                "Reader", "The layer “{layer}” has no coordinate reference system."
            ).format(layer=layer.name())
        )
    return QgsCoordinateTransform(layer.crs(), QgsCoordinateReferenceSystem(WGS84), project)


def write_data(layer: QgsVectorLayer, project: QgsProject, target: Path) -> None:
    """Writes the features the layer shows, its filter applied."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GeoJSON"
    options.fileEncoding = "UTF-8"
    options.layerOptions = ["RFC7946=YES", "COORDINATE_PRECISION=6"]
    options.ct = _to_wgs84(layer, project)
    result = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer, str(target), project.transformContext(), options
    )
    if result[0] != QgsVectorFileWriter.WriterError.NoError:
        raise ExportError(
            QCoreApplication.translate(
                "Reader", "The data of “{layer}” could not be written: {reason}"
            ).format(layer=layer.name(), reason=result[1])
        )


def read_profile(
    name: str, layers: Sequence[QgsVectorLayer], project: QgsProject, data_root: Path
) -> ProfileSpec:
    """Describes the profile of these layers, top first, and writes their data under `data_root`."""
    if not layers:
        raise ExportError(QCoreApplication.translate("Reader", "No layer is ticked."))
    specs: list[LayerSpec] = []
    boxes: list[QgsRectangle] = []
    for layer in layers:
        if layer.geometryType() not in _GEOMETRY:
            raise ExportError(
                QCoreApplication.translate("Reader", "The layer “{layer}” has no geometry.").format(
                    layer=layer.name()
                )
            )
        layer_id = identifier(layer.name(), (s.id for s in specs))
        folder = data_root / "layers" / layer_id / "data"
        folder.mkdir(parents=True)
        file_name = f"{layer_id}.geojson"
        write_data(layer, project, folder / file_name)
        specs.append(
            LayerSpec(
                layer_id,
                layer.name(),
                _GEOMETRY[layer.geometryType()],
                file_name,
                read_styles(layer),
            )
        )
        if layer.featureCount():
            boxes.append(_to_wgs84(layer, project).transformBoundingBox(layer.extent()))
    if not boxes:
        raise ExportError(
            QCoreApplication.translate("Reader", "The ticked layers have no feature.")
        )
    extent = QgsRectangle(boxes[0])
    for box in boxes[1:]:
        extent.combineExtentWith(box)
    bounds = (extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum())
    return ProfileSpec(identifier(name), name, bounds, tuple(specs))
