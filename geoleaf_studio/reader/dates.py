# SPDX-License-Identifier: GPL-2.0-or-later
"""The dates of a layer: its temporal settings in QGIS, as the `time` block of GeoLeaf.

Three settings have their like: a date per feature, a start and an end, a period for the whole
layer. Any other is told as a loss, and the layer then shows at every date.
"""

from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsDateTimeRange,
    QgsExpression,
    QgsFeatureRequest,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsVectorLayerTemporalProperties,
)
from qgis.PyQt.QtCore import QDateTime, QMetaType, Qt, QTime

from ..profile.json_text import Json
from ..profile.spec import Loss

REMOTE = frozenset({"WFS", "OAPIF", "arcgisfeatureserver"})
"""The providers that would answer a question with a request."""
_DATED = (QMetaType.Type.QDate, QMetaType.Type.QDateTime)
_Mode = Qgis.VectorTemporalMode
Dates = tuple[Json | None, tuple[Loss, ...]]


def dates_of(layer: QgsVectorLayer) -> Dates:
    """The dates of a layer of features, `None` when it shows at every date, and what is lost."""
    given = layer.temporalProperties()
    if not given.isActive():
        return None, ()
    if given.mode() == _Mode.FixedTemporalRange:
        return _period(given.fixedTemporalRange())
    if given.mode() == _Mode.FeatureDateTimeInstantFromField:
        return _instant(layer, given)
    if given.mode() == _Mode.FeatureDateTimeStartAndEndFromFields:
        return _span(layer, given)
    return None, (Loss("dates-mode"),)


def dates_of_image(layer: QgsRasterLayer) -> Dates:
    """The same for an image: only a period for the whole of it has its like."""
    given = layer.temporalProperties()
    if not given.isActive():
        return None, ()
    if given.mode() == Qgis.RasterTemporalMode.FixedTemporalRange:
        return _period(given.fixedTemporalRange())
    return None, (Loss("dates-image"),)


def _instant(layer: QgsVectorLayer, given: QgsVectorLayerTemporalProperties) -> Dates:
    name = given.startField()
    if not _is_dated(layer, name):
        return None, (Loss("dates-field", name),)
    lost = _undated(layer, name)
    if given.accumulateFeatures():
        return {"field": name, "cumulative": True}, lost
    if given.fixedDuration() > 0:
        lost = (*lost, Loss("dates-duration"))
    return {"field": name}, lost


def _span(layer: QgsVectorLayer, given: QgsVectorLayerTemporalProperties) -> Dates:
    """QGIS reads no accumulation here. Without an end, what has begun stays."""
    start, end = given.startField(), given.endField()
    for name in (start, end) if end else (start,):
        if not _is_dated(layer, name):
            return None, (Loss("dates-field", name),)
    lost = _undated(layer, start)
    if not end:
        return {"field": start, "cumulative": True}, lost
    excluded = given.limitMode() == Qgis.VectorTemporalLimitMode.IncludeBeginExcludeEnd
    if excluded and _kind(layer, end) == QMetaType.Type.QDate:
        lost = (*lost, Loss("dates-last-day", end))
    return {"start": start, "end": end}, lost


def _kind(layer: QgsVectorLayer, name: str) -> QMetaType.Type | None:
    rank = layer.fields().lookupField(name)
    return layer.fields().at(rank).type() if rank >= 0 else None


def _is_dated(layer: QgsVectorLayer, name: str) -> bool:
    return bool(name) and _kind(layer, name) in _DATED


def _undated(layer: QgsVectorLayer, name: str) -> tuple[Loss, ...]:
    """Features without a date always show in QGIS, and never in GeoLeaf. A service is not asked:
    it is told to be on the safe side."""
    if layer.providerType() not in REMOTE:
        request = QgsFeatureRequest()
        request.setFilterExpression(f"{QgsExpression.quotedColumnRef(name)} IS NULL")
        request.setFlags(Qgis.FeatureRequestFlag.NoGeometry)
        request.setLimit(1)
        if next(layer.getFeatures(request), None) is None:
            return ()
    return (Loss("dates-missing", name),)


def _period(given: QgsDateTimeRange) -> Dates:
    """The period of a whole layer; with no end, it stays shown to the last date."""
    begin, end = given.begin(), given.end()
    if given.isInfinite():
        return None, ()
    if not begin.isValid() or given.isEmpty():
        return None, (Loss("dates-period"),)
    if not end.isValid():
        return {"from": _written(begin), "cumulative": True}, ()
    if not given.includeEnd() and _is_midnight(end):
        end = end.addDays(-1)  # a day written is a whole day, its end included
    return {"from": _written(begin), "to": _written(end)}, ()


def _is_midnight(moment: QDateTime) -> bool:
    return bool(moment.time() == QTime(0, 0))


def _written(moment: QDateTime) -> str:
    """The day alone when there is no time of day: the axis then counts in days."""
    if _is_midnight(moment):
        return str(moment.date().toString(Qt.DateFormat.ISODate))
    return str(moment.toString("yyyy-MM-ddTHH:mm:ss"))
