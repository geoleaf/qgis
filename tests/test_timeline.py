# SPDX-License-Identifier: GPL-2.0-or-later
"""What a dated map asks for."""

from geoleaf_studio.profile.draft import DraftFile, empty_draft, with_files
from geoleaf_studio.profile.needs import fields_needed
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


def test_the_attributes_that_hold_the_dates_are_needed() -> None:
    def needed(time: object) -> set[str]:
        config = DraftFile("layers/a/a_config.json", {"id": "a", "time": time})
        return fields_needed(with_files(empty_draft("x"), [config]), "a")

    assert needed({"field": "le"}) == {"le"}
    assert needed({"start": "debut", "end": "fin"}) == {"debut", "fin"}
    assert needed({"columns": {"2020": "p20", "2021": "p21"}, "as": "p"}) == {"p20", "p21"}
    assert needed(TIME) == needed("1950") == set()
