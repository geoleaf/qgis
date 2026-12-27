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
- Single and categorized symbols, simple labels and scale thresholds are carried over; anything
  else is listed after the export.
- Areas whose symbol cannot be carried over are drawn as an outline with a faint fill, so that they
  never hide the basemap.
- English interface with a French translation.
