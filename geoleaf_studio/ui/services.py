# SPDX-License-Identifier: GPL-2.0-or-later
"""What the window says of the services: why one is refused, why its features are copied."""

from __future__ import annotations

from qgis.PyQt.QtCore import QObject

from ..profile.spec import BASEMAP, IMAGE, SERVED


class ServiceText(QObject):  # type: ignore[misc]
    """Words for the codes of the readers. An address is never shown."""

    def _refusals(self) -> dict[str, str]:
        return {
            "credentials": self.tr("its address needs a user name or a password"),
            "key": self.tr("its address holds an access key, which every visitor could read"),
            "http": self.tr("its address does not start with https://"),
            "address": self.tr("its address cannot be read"),
            "query": self.tr("its address holds parameters GeoLeaf would lose"),
        }

    def refused(self, why: str | None) -> str:
        """Why an image cannot go out."""
        known = {
            **self._refusals(),
            "grid": self.tr("its tiles do not follow the grid of web maps"),
            "local": self.tr("it is a file of this computer: only served images can go out"),
            "provider": self.tr("GeoLeaf does not read this kind of source"),
            "invalid": self.tr("QGIS cannot read it"),
        }
        text = known.get(why or "", self.tr("GeoLeaf does not read this kind of source"))
        return str(self.tr("Cannot go out: {reason}.")).format(reason=text)

    def copied(self, why: str) -> str:
        """Why the features of a service are copied rather than read there."""
        known = {
            **self._refusals(),
            "changed": self.tr("QGIS filters, joins or computes some of its content"),
            "style": self.tr("a style needs a value worked out for each feature"),
            "silent": self.tr("it did not answer"),
            "not-json": self.tr("it does not give GeoJSON"),
            "partial": self.tr("it gives only a part of the features at once"),
            "fields": self.tr("it names the attributes otherwise"),
            "misplaced": self.tr("it swaps longitude and latitude"),
            "cors": self.tr("it is closed to other sites (CORS)"),
        }
        text = str(self.tr("A copy of the service: {reason}."))
        return text.format(reason=known.get(why, why))

    def way(self, form: str) -> str:
        """What a way out means, for those that copy nothing."""
        known = {
            BASEMAP: self.tr(
                "Read at its service, under every layer; one basemap shows at a time."
            ),
            IMAGE: self.tr("Read at its service, and ranked among the layers."),
            SERVED: self.tr("Read at its service: the map follows its changes."),
        }
        return str(known.get(form, ""))
