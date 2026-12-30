# Changelog

Changes visible to users, in the [Keep a Changelog](https://keepachangelog.com/) format.

## [Unreleased]

## [0.9.8] - 2026-12-30

### Changed

- Profiles are written for GeoLeaf 4.0.1, and the preview shows its new interface: tabs, a ribbon and panels
  beside the map. Settings that version 4 removed are no longer offered.
- A profile made for GeoLeaf 3, or kept in a project by a former version of the plugin, goes out: the settings
  version 4 refuses are left out of it, and named at the opening, by the check and in the report of the export.
  Those it only ignores stay, and are named too.

### Added

- The time bar shows in the preview: a dated layer plays there as on the map put online.
- The dates of a QGIS layer go out: a date field, a start and an end, or a fixed period play on the time bar of the
  map. The attributes they need go out too. Other temporal modes are told as not carried over.
- The menu of the map can be made here, in the Map tab: it starts from the one GeoLeaf arranges by itself, each
  function is chosen by its name, and one button goes back to the first state.
- An opened profile keeps its menu file, whose settings are in the Map tab. A function placed twice, or a
  first tab the menu does not have, is said.

### Fixed

- A date without a time stays one in a FlatGeobuf file, instead of gaining midnight.
- In the preview, on a phone, buttons such as the table showed the name of a key instead of their own.
- A profile whose layers share one data file opens and goes out again, instead of being told incomplete.

### Security

- An archive made to fill the memory is refused before it is read: what its documents and its data would take is
  counted first. It could take 4 GB. The limits are those of the studio of GeoLeaf.

## [0.9.7] - 2026-12-29

### Changed

- The plugin has a contact address, and its presentation page is in English.

## [0.9.6] - 2026-12-27

### Fixed

- The basemap is chosen in the layer list, on the right, as in the profiles of GeoLeaf, and no longer with
  buttons over the map. Both settings are in the Map tab.
- The layers of a group named “POI”, “Route” or “Basemap” are no longer missing from the layer list.

## [0.9.5] - 2026-12-27

### Changed

- Once a profile went out, a new name keeps its identifier, and so its folder here and on a server.
  The identifier has a field of its own in the Project tab.
- The report of an export scrolls, and no longer stretches the window.
- A setting that is yes or no says which one it is, ticked or not.
- Losses are told with the words of QGIS, and sizes with the units of its language.

### Fixed

- An export no longer replaces a folder or an archive that any layer of the project reads, ticked or not.
- Addresses with a password or a key under other names (`pass`, `mdp`, `api-cle`…) are refused, inside a
  link in HTML too; those that may hold one, an access key in the
  middle of a text included, are pointed out.
- The data of an opened profile is searched for paths of your computer and passwords.
- An archive with a hidden second list of files is refused at once.
- A WFS service that does not say how many features it has no longer stops the ticking.
- Notes added to the `README.md` of a profile are named at the opening and before it is written again, and a list of
  servers that cannot be read is never emptied.

## [0.9.0] - 2026-12-27

### Added

- Tick the layers of a QGIS project, by group if you like, and export them as a GeoLeaf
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
- The title, summary, language, start view, layer groups, map themes, attribute names and credits come
  from the QGIS project, and follow it until you change them.
- A Validation tab lists what to fix before the export and leads to the setting concerned.
- Passwords and paths of your computer never go out in the settings, and are pointed out in the data.
- Export to a folder or a zip, with a README. A former profile is replaced only if you agree, all or
  nothing, and the files you added to it are kept.
- Every GeoLeaf setting has a field, in the Project, Map and Modules tabs and under each layer and
  style: what is off shows its default, a search finds a key, and each change can be undone.
- Colours, scales and attributes are chosen with the fields of QGIS.
- XYZ, WMS and WMTS layers go out by their address, as a basemap or as an image among the layers.
- WFS, OGC API and online GeoJSON layers are read at their service when it lets a browser do so, and
  copied otherwise, with the reason.
- An address that holds a password or an access key never goes out; a service closed to other sites
  is pointed out.
- Send a profile to a server over SFTP, through another server or a VPN if need be. The map in service
  stays whole wherever the line is cut, and sending again picks up what is missing.
- Your SSH settings, keys and agent are used: no password is asked nor kept, and the key of a server
  is shown to you the first time, then checked every time.
- Dated layers and basemaps, and the timeline that plays them, have their settings (GeoLeaf 3.34).
- English interface with a French translation.
- Open an existing profile, from a folder or a zip, wherever it was made. Written again without a
  change, it keeps its very bytes; what is left aside is named.
- Choose, layer by layer, what an opened profile takes from QGIS: its data, its styles, its name and
  attributes. A layer whose source has gone can be tied to another one.
- Go back and forth with the GeoLeaf studio: what was changed there comes back as settings of yours,
  and a change made on both sides keeps yours and says so.
- Before a profile is replaced, the changes are summed up, with a warning when it was changed
  elsewhere in the meantime.
- Preview the map in the browser, with the very GeoLeaf that will show it: the page follows your
  changes, stays where you were, and what it finds wrong comes back to the window. GeoLeaf is
  downloaded once, if you agree; the preview answers this computer only and closes with QGIS.
