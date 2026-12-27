# SPDX-License-Identifier: GPL-2.0-or-later
"""The attributes a visitor sees, from the form of a QGIS layer: names, order, title, credits."""

from __future__ import annotations

from collections.abc import Iterator

from qgis.core import QgsAttributeEditorField, QgsEditFormConfig, QgsField, QgsVectorLayer
from qgis.PyQt.QtCore import QMetaType

from ..profile.json_text import Json
from ..profile.spec import Loss
from .classes import plain_field

IN_POPUP = 6
"""How many attributes the bubble shows; the side panel has them all."""
_Type = QMetaType.Type
_DATES = {_Type.QDate, _Type.QDateTime}
_UNREADABLE = {_Type.QByteArray, _Type.QVariantMap, _Type.QVariantList}
_AS_STORED = {
    "ValueMap": "value-map",
    "ValueRelation": "value-map",
    "RelationReference": "value-map",
    "ExternalResource": "field-file",
}
"""The widgets of QGIS that show something else than the value the attribute holds."""


def _kind(field: QgsField, widget: str, multiline: bool) -> tuple[str, str]:
    """What a value is, and what GeoLeaf shows it with."""
    if field.type() == _Type.QStringList:
        return "string[]", "list"
    if field.type() == _Type.Bool:
        return "boolean", "checkbox"
    if field.isNumeric():
        return "number", "number"
    if field.type() in _DATES:
        return "string", "date"
    return "string", "longtext" if widget == "TextEdit" and multiline else "text"


def _why_not(field: QgsField, hidden: bool) -> str:
    """Why an attribute that goes out does not show; empty when it does."""
    if field.type() in _UNREADABLE:
        return "field-kind"
    if hidden:
        return "field-hidden"
    return "field-name" if "." in field.name() else ""


def _in_form_order(layer: QgsVectorLayer) -> Iterator[int]:
    """The attributes in the order of a form drawn by hand, else in that of the layer."""
    config, fields = layer.editFormConfig(), layer.fields()
    if config.layout() == QgsEditFormConfig.EditorLayout.TabLayout:
        root = config.invisibleRootContainer()
        for element in root.findElements(QgsAttributeEditorField.AeTypeField):
            if fields.indexOf(element.name()) >= 0:
                yield fields.indexOf(element.name())
        return
    yield from range(fields.count())


def title_of(layer: QgsVectorLayer) -> str:
    """The attribute that names a feature, empty when QGIS works it out."""
    held = plain_field(layer.displayExpression(), layer.fields()) if layer.fields() else None
    return str(held.name()) if held is not None else ""


def attributes_of(layer: QgsVectorLayer, shown: tuple[str, ...] | None) -> tuple[Json, list[Loss]]:
    """The `attributes` of a layer, empty when nothing is to be shown. `shown` are the attributes
    the user kept, `None` for all; the ones worked out for a style never show."""
    fields, title, lost = layer.fields(), title_of(layer), []
    kept = [i for i, f in enumerate(fields) if shown is None or f.name() in shown]
    ranks = [i for i in dict.fromkeys(_in_form_order(layer)) if i in kept]
    if fields.indexOf(title) in kept:  # the title comes first
        ranks = list(dict.fromkeys([fields.indexOf(title), *ranks]))
    lost += [Loss("field-hidden", fields.at(i).name()) for i in kept if i not in ranks]
    out: list[Json] = []
    for i in ranks:
        field, setup = fields.at(i), layer.editorWidgetSetup(i)
        name = field.name()
        why = _why_not(field, setup.type() == "Hidden" and name != title)
        if why:
            lost.append(Loss(why, name))
            continue
        if setup.type() in _AS_STORED:
            lost.append(Loss(_AS_STORED[setup.type()], field.displayName()))
        multiline = bool(setup.config().get("IsMultiline"))
        primitive, widget = _kind(field, setup.type(), multiline)
        surfaces = ["popup", "sidepanel"] if len(out) < IN_POPUP else ["sidepanel"]
        look: Json = {"label": True}
        if name == title:
            surfaces, look = ["tooltip", *surfaces], {"emphasis": "title"}
        out.append(
            {
                "field": f"properties.{name}",
                "label": field.displayName(),
                "primitive": primitive,
                "widget": widget,
                "display": {"surfaces": surfaces, "presentation": look},
            }
        )
    if not out:
        return {}, lost
    names = {f["field"] for f in out}
    head: Json = {"titleField": f"properties.{title}"} if f"properties.{title}" in names else {}
    if not head and layer.displayExpression():
        lost.append(Loss("title-field", title) if title else Loss("title-expression"))
    return {**head, "fields": out}, lost


def credits_of(layer: QgsVectorLayer) -> Json:
    """Where the data comes from and under which licence, as the metadata of the layer say."""
    held = layer.metadata()
    source = layer.serverProperties().attribution() or "; ".join(filter(None, held.rights()))
    licence = "; ".join(filter(None, held.licenses()))
    said = {"attribution": source.strip(), "licence": licence.strip()}
    return {key: text for key, text in said.items() if text}
