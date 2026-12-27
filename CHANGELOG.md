# Changelog

Changes visible to users, in the [Keep a Changelog](https://keepachangelog.com/) format.

## [Unreleased]

### Added

- Tick the vector layers of a QGIS project, by group if you like, and export them as a GeoLeaf
  profile in a folder.
- Choose which named styles go out with each layer, and the default one.
- Choose the attributes, the precision and the format of the data (GeoJSON or FlatGeobuf); the
  likely size is shown beforehand.
- The export runs in the background and can be cancelled: nothing partial is left behind.
- Every choice can be undone, and is kept with the QGIS project.
- Single, categorized, graduated and rule-based styles are carried over, with their strokes, dashes,
  line casings, hatchings, scale thresholds and legend. QGIS works out rules and expressions for
  each feature, so the classes are its own.
- Labels keep their text, whatever expression, number format or capitals they use.
- Markers that are not discs, SVG symbols included, go out as icons when a layer has one style ticked.
- What GeoLeaf cannot draw is listed in plain words, layer by layer and style by style, before and
  after the export.
- Areas whose symbol cannot be carried over are drawn as an outline with a faint fill, so that they
  never hide the basemap.
- English interface with a French translation.
