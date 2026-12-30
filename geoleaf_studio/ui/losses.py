# SPDX-License-Identifier: GPL-2.0-or-later
"""What GeoLeaf does not receive of a style, in words the user can act on."""

from __future__ import annotations

from collections.abc import Iterable

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QObject

from ..profile.spec import Loss


class LossText(QObject):  # type: ignore[misc]
    """Says each kind of loss; `{0}` is what QGIS calls the thing lost."""

    def _classes(self) -> dict[str, str]:
        return {
            "renderer": self.tr("Rendering “{0}” has no equivalent: the layer gets a plain look"),
            "rule-scale": self.tr(
                "“{0}”: a rule cannot have scales of its own, it shows at every scale"
            ),
            "several-rules": self.tr(
                "{0} feature(s) drawn by several rules: only the top one shows"
            ),
            "map-variable": self.tr("{0} changes with the view: it is not known at export"),
            "draw-order": self.tr("Drawing order of the features"),
            "blend-mode": self.tr("Blending mode"),
            "effect": self.tr("Effect “{0}”"),
            "diagrams": self.tr("Diagrams"),
            "reference-scale": self.tr("Reference scale: sizes stay the same at every scale"),
        }

    def _symbols(self) -> dict[str, str]:
        return {
            "symbol-layer": self.tr("Symbol layer “{0}”"),
            "extra-layers": self.tr("{0} symbol layer(s) too many"),
            "data-defined": self.tr("Value driven by data ({0}): GeoLeaf takes a fixed one"),
            "unit": self.tr("Size in “{0}”: it would follow the map, a fixed one is used"),
            "offset": self.tr("Offset ({0})"),
            "line-style": self.tr("Line style “{0}”"),
            "line-ends": self.tr("Line ends that differ between classes"),
            "casing-by-class": self.tr("Line casing: GeoLeaf draws one for a whole layer only"),
            "line-trim": self.tr("Line shortened at its ends: drawn whole"),
            "line-inside": self.tr("Outline drawn inside the surface only: it is centred"),
            "line-rings": self.tr("Outline of some rings only: all are drawn"),
            "brush": self.tr("Fill pattern “{0}”"),
            "brush-dense": self.tr("Fill pattern “{0}”: drawn as an even, lighter fill"),
            "hatch-dash": self.tr("Dashed hatching: drawn with solid lines"),
            "hatch-diagonal": self.tr("Diagonal hatching: GeoLeaf draws it as short dashes"),
            "hatch-legend": self.tr("Horizontal or vertical hatching: its legend box stays empty"),
            "hatch-dots": self.tr("Point pattern: drawn as small dots, evenly spaced"),
            "hatch-background": self.tr("Fill {0} under a hatching: only the hatching is drawn"),
            "marker-shape": self.tr("Marker “{0}”: drawn as a disc"),
        }

    def _layers(self) -> dict[str, str]:
        return {
            "service-style": self.tr("Style “{0}” of the service: GeoLeaf takes its first one"),
            "service-crs": self.tr("GeoLeaf asks the service in EPSG:3857, not in {0}: check it"),
            "service-headers": self.tr("Headers QGIS sends to the service: visitors send none"),
            "image-colours": self.tr("Corrections of colour: the image shows as served"),
            "image-last-zoom": self.tr("No image beyond zoom {0}: the layer disappears there"),
            "basemap-grid": self.tr("“{0}”: tiles counted from the south; send it as an image"),
            "basemap-opacity": self.tr("“{0}”: a basemap is opaque; send it as an image"),
            "basemap-scale": self.tr("“{0}”: a basemap shows at every scale"),
            "theme-basemap": self.tr(
                "Map theme “{0}”: its basemap is not the first one, and a theme cannot choose it"
            ),
            "field-name": self.tr("Attribute “{0}”: not shown, GeoLeaf cannot read a dotted name"),
            "value-map": self.tr("Attribute “{0}”: the stored code shows, not its label"),
            "field-kind": self.tr("Attribute “{0}”: not shown, GeoLeaf has no field for its kind"),
            "field-hidden": self.tr(
                "Attribute “{0}”: hidden by the form of QGIS, but its values go out: untick it to "
                "keep them"
            ),
            "field-file": self.tr("Attribute “{0}”: a file it names stays on this computer"),
            "title-field": self.tr("Title “{0}”: its attribute is not ticked"),
            "style-gone": self.tr("Style “{0}”: no longer in the project"),
            "theme-layers": self.tr("Map theme “{0}”: some of its layers do not go out"),
            "theme-empty": self.tr("Map theme “{0}”: left out, none of its layers goes out"),
            "title-expression": self.tr("Title worked out by an expression: features have none"),
            "theme-classes": self.tr("Map theme “{0}”: its own choice of classes is not taken"),
            "theme-style": self.tr("Map theme “{0}”: a style it uses is not ticked"),
        }

    def _dates(self) -> dict[str, str]:
        return {
            "dates-mode": self.tr(
                "Dates by duration, by expression or by redrawing: the layer shows at every date"
            ),
            "dates-field": self.tr(
                "Dates: “{0}” is not a date attribute, the layer shows at every date"
            ),
            "dates-duration": self.tr("Duration of the events: each one shows on its date only"),
            "dates-missing": self.tr(
                "Features without a date in “{0}”: QGIS always shows them, GeoLeaf never does"
            ),
            "dates-last-day": self.tr("Day of the end in “{0}”: it is shown too"),
            "dates-period": self.tr(
                "Period without a start, or empty: the layer shows at every date"
            ),
            "dates-image": self.tr("Dates of the image: it shows at every date, as served"),
            "basemap-dates": self.tr("“{0}”: a basemap shows at every date; send it as an image"),
        }

    def _icons(self) -> dict[str, str]:
        return {
            "icons-one-style": self.tr(
                "This marker can go out as an icon if a single style of the layer is ticked"
            ),
            "icons-taxonomy": self.tr(
                "This marker stays a disc: the profile has icons of its own, which are kept"
            ),
            "icons-served": self.tr(
                "This marker stays a disc: only a copy of the features can carry an icon"
            ),
            "icon-overlap": self.tr("Icon “{0}”: darker where its see-through shapes overlap"),
        }

    def _labels(self) -> dict[str, str]:
        return {
            "labeling": self.tr("Labels of type “{0}”"),
            "label-font": self.tr("Label font “{0}”: GeoLeaf uses that of the basemap"),
            "label-size": self.tr("Label size {0}: 72 pt at most"),
            "label-wrap": self.tr("Long labels are cut into lines"),
            "label-line": self.tr("Labels along the lines ({0}): set flat, on each stretch"),
            "label-parts": self.tr("Labels are repeated on each part of a surface"),
            "label-placement": self.tr("Label placement ({0}): at a fixed side of the point"),
            "label-rotation": self.tr("Label rotation"),
            "label-rule-look": self.tr("Labels “{0}”: they take the look of the first rule"),
            "label-rule-scale": self.tr("Label rules with different scales: the widest are kept"),
            "several-labels": self.tr("{0} feature(s) with several labels: only the first shows"),
            "label-data-defined": self.tr("Label settings driven by data"),
            "label-background": self.tr("Label background"),
            "label-shadow": self.tr("Label shadow"),
            "label-callout": self.tr("Label callouts"),
            "label-html": self.tr("HTML in the labels: shown as plain text"),
            "label-geometry": self.tr("Labels placed by a geometry generator"),
            "label-halo-opacity": self.tr("See-through label buffer: drawn opaque"),
            "label-spacing": self.tr("Letter or word spacing of the labels"),
            "label-vertical": self.tr("Vertical labels: written flat"),
            "label-mask": self.tr("Label mask"),
            "label-blend": self.tr("Blending mode of the labels"),
            "label-overlap": self.tr("Labels allowed to overlap: GeoLeaf hides one of them"),
            "label-limits": self.tr("Labels hidden by size or number"),
        }

    def _placements(self) -> dict[str, str]:
        return {
            "AroundPoint": self.tr("around the point"),
            "OverPoint": self.tr("offset from the point"),
            "OrderedPositionsAroundPoint": self.tr("cartographic"),
            "Line": self.tr("parallel"),
            "Curved": self.tr("curved"),
            "PerimeterCurved": self.tr("curved along the outline"),
            "Horizontal": self.tr("horizontal"),
            "Free": self.tr("free"),
            "OutsidePolygons": self.tr("outside the surfaces"),
            "offset": self.tr("offset"),
        }

    def _named(self, loss: Loss) -> str:
        """What is lost, by the name the windows of QGIS give it."""
        if loss.kind in ("label-placement", "label-line"):
            return self._placements().get(loss.detail, loss.detail)
        known = {
            "renderer": QgsApplication.rendererRegistry().rendererMetadata,
            "symbol-layer": QgsApplication.symbolLayerRegistry().symbolLayerMetadata,
            "data-defined": QgsApplication.symbolLayerRegistry().symbolLayerMetadata,
            "offset": QgsApplication.symbolLayerRegistry().symbolLayerMetadata,
            "effect": QgsApplication.paintEffectRegistry().effectMetadata,
        }.get(loss.kind)
        found = known(loss.detail) if known and loss.detail else None
        return str(found.visibleName()) if found is not None else loss.detail

    def known(self) -> dict[str, str]:
        return {
            **self._layers(),
            **self._classes(),
            **self._symbols(),
            **self._dates(),
            **self._icons(),
            **self._labels(),
        }

    def of(self, losses: Iterable[Loss]) -> list[str]:
        """One line for each, without repeating one."""
        texts = self.known()
        lines = [texts.get(x.kind, x.kind + " {0}").format(self._named(x)) for x in losses]
        return list(dict.fromkeys(lines))
