# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads vector layers of a project: every named style, and the data as WGS 84 GeoJSON.

The project is never touched: styles are switched on a clone of the layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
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

from ..output.folder import settle, staging, write_documents
from ..profile.build import first_draft
from ..profile.compile import compile_profile
from ..profile.descriptor import load_descriptor
from ..profile.draft import DataAsset, Draft
from ..profile.inspect_data import summarize
from ..profile.json_text import parse_object
from ..profile.paths import identifier, layer_data_dir
from ..profile.spec import LayerSpec, StyleSpec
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


def _data(layer: QgsVectorLayer, project: QgsProject, layer_id: str, root: Path) -> DataAsset:
    path = f"{layer_data_dir(layer_id)}/{layer_id}.geojson"
    target = root / path
    target.parent.mkdir(parents=True)
    write_data(layer, project, target)
    content = target.read_bytes()
    return DataAsset(path, len(content), summary=summarize(parse_object(content)))


def read_profile(
    name: str, layers: Sequence[QgsVectorLayer], project: QgsProject, data_root: Path
) -> tuple[Draft, list[LayerSpec]]:
    """The draft of a profile of these layers, top first; their data goes under `data_root`."""
    if not layers:
        raise ExportError(QCoreApplication.translate("Reader", "No layer is ticked."))
    specs: list[LayerSpec] = []
    assets: list[DataAsset] = []
    boxes: list[QgsRectangle] = []
    for rank, layer in enumerate(layers):
        if layer.geometryType() not in _GEOMETRY:
            raise ExportError(
                QCoreApplication.translate("Reader", "The layer “{layer}” has no geometry.").format(
                    layer=layer.name()
                )
            )
        layer_id = identifier(layer.name(), (s.id for s in specs))
        assets.append(_data(layer, project, layer_id, data_root))
        config = {"data": {"directory": "data", "file": f"{layer_id}.geojson"}}
        geometry = _GEOMETRY[layer.geometryType()]
        styles, order = read_styles(layer), len(layers) - rank
        specs.append(LayerSpec(layer_id, layer.name(), geometry, styles, config, order))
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
    draft = first_draft(name, bounds, specs)
    return replace(draft, assets={a.path: a for a in assets}), specs


def export_profile(
    name: str, layers: Sequence[QgsVectorLayer], project: QgsProject, parent: Path
) -> tuple[Path, list[LayerSpec]]:
    """Writes the profile of these layers in a new folder of `parent`."""
    with staging(parent) as folder:
        draft, specs = read_profile(name, layers, project, folder)
        write_documents(folder, compile_profile(draft, load_descriptor()))
        settle(folder, parent / draft.id)
    return parent / draft.id, specs
