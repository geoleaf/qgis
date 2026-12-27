# SPDX-License-Identifier: GPL-2.0-or-later
"""What a dated map asks for."""

from geoleaf_studio.profile.source import plugins_of_basemaps, plugins_required

TIME = {"from": "1950", "to": "1965"}


def test_a_dated_layer_or_basemap_needs_the_timeline() -> None:
    assert plugins_required({"id": "a", "time": TIME}) == ["timeline"]
    assert plugins_required({"id": "a", "time": TIME, "plugin": "flatgeobuf"}) == [
        "flatgeobuf",
        "timeline",
    ]
    assert plugins_required({"id": "a", "time": "1950"}) == []
    assert plugins_of_basemaps({"basemaps": {"a": {}, "b": {"time": TIME}}}) == ["timeline"]
    assert plugins_of_basemaps({"basemaps": {"a": {}}}) == plugins_of_basemaps(None) == []
