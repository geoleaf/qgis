# GeoLeaf Studio for QGIS

A QGIS plugin that writes a **complete GeoLeaf-JS profile** from the layers and styles of a QGIS project.
It does in QGIS what the studio plugin of GeoLeaf-JS does in the browser.

Tick the layers and the styles, set up the map, see it in your browser, then write it to a folder or a zip,
or send it to a server. What GeoLeaf cannot draw is always listed.

**User guide: [English](docs/guide.en.md) · [Français](docs/guide.md)**

## Install

You need QGIS 4. In the plugin manager, choose **Install from ZIP**, pick `geoleaf_studio-<version>.zip`,
then open the menu **Web > GeoLeaf Studio**.

The plugin is experimental, and has been tried on Windows only so far. Report a problem in the
[issue tracker](https://github.com/geoleaf/qgis/issues).

From this repository, under WSL with QGIS on Windows: `make install`.

## Develop

| Command          | What it does                                                                   |
| ---------------- | ------------------------------------------------------------------------------ |
| `make hooks`     | Once after the clone: installs the tools and the pre-commit hook               |
| `make check`     | Every check of the hook, on the whole repository, tests without QGIS included  |
| `make test-qgis` | Tests in the Python of QGIS, without a window                                  |
| `make i18n`      | Collects the texts to translate; fails while one is missing                    |
| `make package`   | Builds the zip in `dist/` and applies the rules of the official repository     |
| `make release`   | The same, and refuses what prevents a publication                              |
| `make demo`      | Builds the [demonstration QGIS project](demo/README.md) in Documents           |
| `make parity`    | Compares the verdicts of the validator with AJV, on sound and damaged profiles |
| `make contract`  | Copies the schemas, the descriptor and the reference styles of GeoLeaf-JS      |
| `make engine`    | Pins the engine the preview downloads                                          |

You need [uv](https://docs.astral.sh/uv/). The texts of the plugin are written in English in the code, and
translated in `geoleaf_studio/i18n/`. The working documents, in `docs/`, are in French; one of them tells how to
[follow a new version of GeoLeaf-JS](docs/reference/mise-a-jour-contrat.md).

## Licence

GPL v2 or later (`LICENSE`). The files of `geoleaf_studio/contract/` and `tests/fixtures/qml-oracle/` come from
GeoLeaf-JS, under the MIT licence: its notice is in `geoleaf_studio/contract/LICENSE-GEOLEAF-JS`.
