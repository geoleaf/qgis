# SPDX-License-Identifier: GPL-2.0-or-later
"""The sentences of the README, in the language of QGIS."""

from __future__ import annotations

import hashlib

from qgis.PyQt.QtCore import QObject

from ..profile.compile import Compiled
from ..profile.paths import PROFILE_FILE
from ..profile.readme import ReadmeWords, readme


class ReadmeText(QObject):  # type: ignore[misc]
    """After the studio of GeoLeaf-JS (MIT, © 2026 Mattieu Pottier)."""

    def words(self) -> ReadmeWords:
        return ReadmeWords(
            title=self.tr("Profile {label} ({id})"),
            intro=self.tr(
                "GeoLeaf profile exported from QGIS. Its compiled bundle is `{bundle}`: "
                "the application reads it in one request."
            ),
            plugins=self.tr("Required plugins"),
            none=self.tr("None."),
            credits=self.tr("Credits"),
            deposit=self.tr("Deposit the profile"),
            local=self.tr(
                "Copy the `{id}/` folder under the application's `profiles/`, then name it in "
                "`geoleaf.config.json`:"
            ),
            switcher=self.tr(
                "To offer it in the profile switcher, add `{id}` to `data.availableProfiles`."
            ),
            remote=self.tr("Serving from another server"),
            remote_body=self.tr(
                "The folder can be served by any web server: `data.profilesBasePath` gives its "
                "absolute address, and that server must allow reads from the application's origin "
                "(CORS)."
            ),
        )


def own_readme(profile: Compiled) -> str:
    """The digest of the README the plugin writes for a profile, empty without `profile.json`."""
    if PROFILE_FILE not in profile.documents:
        return ""
    text = readme(profile, ReadmeText().words())
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
