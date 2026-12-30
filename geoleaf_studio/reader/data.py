# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes the features a layer shows, in degrees, as GeoJSON or FlatGeobuf.

A job is prepared on the main thread, where the project may be read, and written from another: it
holds its own copy of what it needs, never the layer. Its filter comes with the feature source.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsCsException,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsJsonExporter,
    QgsProject,
    QgsRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QMetaType, Qt

from ..profile.advice import PRIVATE, is_private
from ..profile.draft import DataAsset
from ..profile.json_text import Json
from ..profile.spec import FLATGEOBUF, LayerLink
from .computed import Computed
from .dates import REMOTE
from .evaluation import Evaluation
from .layers import WGS84, data_file, to_wgs84

SAMPLE = 200
_REPORT_EVERY = 500
_BINARY = QMetaType.Type.QByteArray
_WHOLE, _TEXT = QMetaType.Type.Int, QMetaType.Type.QString
_WORKED_OUT = 40
"""Bytes an attribute worked out by QGIS takes, on average, with its name."""


class DataWriteError(Exception):
    """The data of a layer could not be written; `reason` comes from QGIS."""

    def __init__(self, layer: str, reason: str) -> None:
        super().__init__(f"{layer}: {reason}")
        self.layer = layer
        self.reason = reason


class CancelledError(Exception):
    """The user cancelled the export."""


@dataclass
class DataJob:
    """What it takes to write the data of one layer, away from the project."""

    layer_id: str
    label: str
    link: LayerLink
    source: QgsVectorLayerFeatureSource
    fields: QgsFields
    kept: list[int]
    transform: QgsCoordinateTransform
    context: QgsCoordinateTransformContext
    wkb: Qgis.WkbType
    count: int
    computed: tuple[Computed, ...]
    expressions: QgsExpressionContext


@dataclass
class _Tally:
    """What the written file holds, counted on the way."""

    count: int = 0
    dropped: int = 0
    box: QgsRectangle = field(default_factory=QgsRectangle)
    types: dict[str, int] = field(default_factory=dict)
    private: dict[str, int] = field(default_factory=dict)

    def read(self, name: str, value: object) -> None:
        """Counts a value that should not leave this computer."""
        texts = value if isinstance(value, list) else [value]
        for text in texts:
            # Whatever is private holds one of these; most values hold none.
            if isinstance(text, str) and any(c in text for c in "/\\=") and is_private(text):
                self.private[name] = self.private.get(name, 0) + 1
                return

    def add(self, geometry: QgsGeometry) -> None:
        self.count += 1
        kind = "null"
        if not geometry.isNull():
            kind = QgsWkbTypes.displayString(geometry.wkbType())
            box = geometry.boundingBox()
            if self.box.isNull():
                self.box = QgsRectangle(box)
            else:
                self.box.combineExtentWith(box)
        self.types[kind] = self.types.get(kind, 0) + 1

    def summary(self, names: list[str]) -> Json:
        box = self.box
        corners = [box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()]
        return {
            "count": self.count,
            "bbox": None if box.isNull() else corners,
            "geometryTypes": self.types,
            "fields": [{"name": n, "values": []} for n in names],
            "fieldsOmitted": 0,
        }


def kept_fields(layer: QgsVectorLayer, link: LayerLink) -> list[int]:
    """The indices of the attributes that go out; bytes have no place in a profile."""
    return [
        i
        for i, f in enumerate(layer.fields())
        if f.type() != _BINARY and (link.fields is None or f.name() in link.fields)
    ]


@dataclass(frozen=True)
class Going:
    """The data to write: the layer in the profile, how it goes out, what its styles add."""

    layer_id: str
    link: LayerLink
    computed: tuple[Computed, ...] = ()


def prepare(layer: QgsVectorLayer, going: Going, project: QgsProject) -> DataJob:
    """Takes from the project what writing needs. To call on the main thread."""
    scopes = QgsExpressionContextUtils.globalProjectLayerScopes(layer)
    return DataJob(
        going.layer_id,
        layer.name(),
        going.link,
        QgsVectorLayerFeatureSource(layer),
        QgsFields(layer.fields()),
        kept_fields(layer, going.link),
        to_wgs84(layer, project),
        project.transformContext(),
        layer.wkbType(),
        max(layer.featureCount(), 0),
        going.computed,
        QgsExpressionContext(scopes),
    )


def _flat(geometry: QgsGeometry, multi: bool) -> QgsGeometry:
    """Straight segments in two dimensions, in the one kind FlatGeobuf wants or the plainest."""
    out = QgsGeometry(geometry.constGet().segmentize()) if geometry.constGet() else geometry
    inner = out.get()
    if inner is not None:
        inner.dropZValue()
        inner.dropMValue()
    if multi:
        out.convertToMultiType()
    elif out.isMultipart() and out.constGet().numGeometries() == 1:
        out.convertToSingleType()
    return out


def _plain(value: Any) -> Any:
    """A value as a file takes it: an object becomes its JSON text."""
    return json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, dict) else value


def _day(value: Any) -> Any:
    """A day as its text: FlatGeobuf would add midnight to it, and the map count in seconds."""
    return value.toString(Qt.DateFormat.ISODate) if isinstance(value, QDate) else value


def _features(job: DataJob, fields: QgsFields, tally: _Tally) -> Iterator[QgsFeature]:
    multi = job.link.format == FLATGEOBUF
    request = QgsFeatureRequest()
    if not job.computed:  # an expression may read any attribute
        request.setSubsetOfAttributes(job.kept)
    world = Evaluation(job.expressions, job.fields)
    readers = [c.reader(world) for c in job.computed]
    names = [job.fields.at(i).name() for i in job.kept]
    for feature in job.source.getFeatures(request):
        world.on(feature)
        worked_out = [read(feature) for read in readers]
        geometry = feature.geometry()
        if not geometry.isNull():
            geometry = _flat(geometry, multi)
            try:
                geometry.transform(job.transform)
            except QgsCsException:
                tally.dropped += 1
                continue
        kept = [_plain(feature.attribute(i)) for i in job.kept]
        kept = [_day(value) for value in kept] if multi else kept
        for name, value in zip(
            [*names, *(c.name for c in job.computed)], [*kept, *worked_out], strict=True
        ):
            tally.read(name, value)
        out = QgsFeature(fields)
        out.setAttributes([*kept, *worked_out])
        out.setGeometry(geometry)
        tally.add(geometry)
        yield out


def _options(job: DataJob) -> QgsVectorFileWriter.SaveVectorOptions:
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.fileEncoding = "UTF-8"
    options.layerName = job.layer_id
    if job.link.format == FLATGEOBUF:
        options.driverName = "FlatGeobuf"
        options.layerOptions = ["SPATIAL_INDEX=YES"]
    else:
        options.driverName = "GeoJSON"
        options.layerOptions = ["RFC7946=YES", f"COORDINATE_PRECISION={job.link.precision}"]
    return options


def write(job: DataJob, root: Path, report: Callable[[int], bool]) -> DataAsset:
    """Writes the file under `root`. `report` gets the features done and says whether to go on.

    It is written on this computer first: in small pieces over a network, it takes minutes."""
    path = data_file(job.layer_id, job.link)
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="geoleaf-", ignore_cleanup_errors=True) as near:
        summary = _write(job, Path(near) / target.name, report)
        shutil.copyfile(Path(near) / target.name, target)
    return DataAsset(path, target.stat().st_size, summary=summary)


def _write(job: DataJob, target: Path, report: Callable[[int], bool]) -> Json:
    """Writes the file and says what it holds."""
    fields = QgsFields()
    for i in job.kept:
        field_out = QgsField(job.fields.at(i))
        day = job.link.format == FLATGEOBUF and field_out.type() == QMetaType.Type.QDate
        if day or field_out.type() == QMetaType.Type.QVariantMap:
            field_out = QgsField(field_out.name(), _TEXT)
        fields.append(field_out)
    for computed in job.computed:
        fields.append(QgsField(computed.name, _WHOLE if computed.whole else _TEXT))
    if job.link.format == FLATGEOBUF:  # one kind for the whole file
        wkb = QgsWkbTypes.multiType(QgsWkbTypes.flatType(QgsWkbTypes.linearType(job.wkb)))
    else:
        wkb = Qgis.WkbType.Unknown  # each feature keeps its own
    crs = QgsCoordinateReferenceSystem(WGS84)
    writer = QgsVectorFileWriter.create(str(target), fields, wkb, crs, job.context, _options(job))
    tally = _Tally()
    try:
        for done, feature in enumerate(_features(job, fields, tally)):
            if done % _REPORT_EVERY == 0 and not report(done):
                raise CancelledError
            if writer.hasError() or not writer.addFeature(feature):
                break
        writer.flushBuffer()
        reason = writer.errorMessage() if writer.hasError() else ""
    finally:
        del writer  # closes the file, which Windows wants before the folder can go
    if reason:
        raise DataWriteError(job.label, reason)
    summary = {**tally.summary([f.name() for f in fields]), "dropped": tally.dropped}
    if tally.private:
        summary[PRIVATE] = tally.private
    return summary


def estimate(
    layer: QgsVectorLayer, link: LayerLink, project: QgsProject, worked_out: int
) -> int | None:
    """The likely size of the GeoJSON, from a sample; `None` where it would cost a request.
    `worked_out` is the number of attributes QGIS adds for the styles."""
    count = layer.featureCount()
    if layer.providerType() in REMOTE or count < 0:
        return None
    exporter = QgsJsonExporter(None, link.precision)
    exporter.setSourceCrs(QgsCoordinateReferenceSystem(WGS84))
    transform, kept = to_wgs84(layer, project), kept_fields(layer, link)
    names = [layer.fields().at(i).name() for i in kept]
    sizes = []
    for feature in layer.getFeatures(QgsFeatureRequest().setLimit(SAMPLE)):
        geometry = _flat(feature.geometry(), False)
        try:
            geometry.transform(transform)
        except QgsCsException:
            continue
        values = {n: str(feature.attribute(i)) for n, i in zip(names, kept, strict=True)}
        shape = geometry.asJson(link.precision)
        sizes.append(len(shape) + len(json.dumps(values, ensure_ascii=False).encode()) + 60)
    extra = worked_out * _WORKED_OUT
    return round((sum(sizes) / len(sizes) + extra) * count) if sizes else 0
