# SPDX-License-Identifier: GPL-2.0-or-later
"""What validation found, in words: one sentence per cause. After the studio of GeoLeaf-JS."""

from __future__ import annotations

from qgis.PyQt.QtCore import QObject

from ..profile.findings import Issue
from .numbers import size_text

_SIZES = frozenset({"heavy-file", "heavy-profile"})


class IssueText(QObject):  # type: ignore[misc]
    """Says each finding; `{0}` is what it names."""

    def _refusals(self) -> dict[str, str]:
        return {
            "schema-required": self.tr("Required field: {0}"),
            "schema-additionalProperties": self.tr("Unknown key: {0}"),
            "schema-type": self.tr("Expected type: {0}"),
            "schema-enum": self.tr("Value not in the list ({0})"),
            "type": self.tr("Expected type: {0}"),
            "enum": self.tr("Value not in the list ({0})"),
            "range": self.tr("Value out of bounds ({0})"),
            "missing": self.tr("Referenced file missing: {0}"),
            "two-sources": self.tr("Two sources of data for one layer"),
            "invalid-id": self.tr("Invalid identifier: {0}"),
            "unsafe-id": self.tr("Reserved name: {0}"),
            "duplicate-id": self.tr("Duplicate identifier: {0}"),
            "menu-duplicate": self.tr("This function has two places in the menu: {0}"),
            "menu-default": self.tr("The tab to open first is not in the menu: {0}"),
            "field": self.tr("Attribute not in the data: {0}"),
            "scheme": self.tr("Address of a kind that is refused"),
            "credentials": self.tr("Address that holds a user name or a password: {0}"),
            "projected": self.tr("Data outside the globe ({0}): check the CRS of the layer"),
            "password": self.tr("Holds a password: it would be published"),
            "secret": self.tr("Address that holds a password or a key: {0}"),
            "local-path": self.tr("Path of this computer: it would be published, and lead nowhere"),
        }

    def _warnings(self) -> dict[str, str]:
        return {
            "plugin": self.tr("Needs the GeoLeaf plugin {0}"),
            "key": self.tr("Access key in an address: every visitor can read it ({0})"),
            "http": self.tr("Address without encryption: {0}"),
            "root-path": self.tr("Path from the root of the server: {0}"),
            "heavy-file": self.tr("Heavy file: {0}"),
            "heavy-profile": self.tr("Heavy profile: {0}"),
            "start-view": self.tr("No data in the view the map starts on"),
            "default-style": self.tr("The default style is not in the list of styles: {0}"),
            "title-field": self.tr("The title attribute {0} is not in the list of attributes"),
            "cluster-steps": self.tr("Cluster steps ignored: each must start above the last"),
            "cluster-contrast": self.tr("Number hard to read on a cluster ({0})"),
            "maybe-path": self.tr("May be a path of this computer: check it"),
            "style-behind": self.tr(
                "{0}: its classes changed in QGIS; take its styles too, or the map shows wrong ones"
            ),
            "cors": self.tr(
                "{0}: its service is closed to other sites (CORS), visitors may not see it"
            ),
            "service-silent": self.tr("{0}: its service did not answer"),
            "service-answer": self.tr("{0}: its service did not give an image"),
            "credit": self.tr("{0}: nothing says where the data comes from"),
            "maybe-secret": self.tr("Address that may hold a key or name an account: check it"),
            "retired": self.tr("Setting removed by GeoLeaf 4, left out of the profile: {0}"),
            "retired-ignored": self.tr("Setting that GeoLeaf 4 no longer reads: {0}"),
            "private-file": self.tr("Holds a path of this computer or a password: look at it"),
            "local-path-data": self.tr("{0} value(s) hold a path of this computer or a password"),
        }

    def known(self) -> dict[str, str]:
        return {**self._refusals(), **self._warnings()}

    def of(self, issue: Issue) -> str:
        """The sentence, without the file it is about."""
        detail = issue.detail
        if issue.key in _SIZES and detail.isdigit():
            detail = size_text(int(detail))
        text = self.known().get(issue.key, self.tr("Refused by GeoLeaf: {0}"))
        return str(text).format(detail or issue.key)
