# GeoLeaf Studio for QGIS: user guide

[Version française](guide.md)

GeoLeaf Studio turns a QGIS project into a **GeoLeaf profile**: a folder of files a GeoLeaf-JS page reads to show
the map. There is nothing to program, and your QGIS project is never changed.

- [Install](#install)
- [Your first profile](#your-first-profile)
- [Choose what goes out of a layer](#choose-what-goes-out-of-a-layer)
- [Set up the map](#set-up-the-map)
- [Look before you export](#look-before-you-export)
- [Update a profile](#update-a-profile)
- [Send to a server](#send-to-a-server)
- [Limits](#limits)
- [Troubleshooting](#troubleshooting)

## Install

You need QGIS 4.

1. Menu **Plugins > Manage and Install Plugins**, tab **Install from ZIP**.
2. Choose `geoleaf_studio-<version>.zip`, then **Install Plugin**.
3. Open the window from the menu **Web > GeoLeaf Studio**. Dock it where you like.

## Your first profile

1. Open your QGIS project. The name, language, start view, groups, map themes and credits come from it, and
   follow it until you change them.
2. **Layers** tab: tick the layers to publish, one by one or by group.
3. **Export** tab: choose a folder, then **Export the profile**.

The profile is a subfolder named after the identifier of the profile. Put it in the `profiles/` folder of your
GeoLeaf site; its `README.md` says how to declare it and which plugins to install.

The identifier follows the name until the profile goes out. After an export, only its own field changes it, in the **Project** tab: another identifier makes a new map beside the former one.

The report lists what could not be carried over, layer by layer and style by style.

## Choose what goes out of a layer

![The Layers tab with a layer selected (in French)](images/couches.png)

- **Styles.** Unfold a layer to see its named styles. Each ticked style becomes a choice for the visitor;
  **Make this the default style** picks the first one shown.
- **Attributes.** Only ticked attributes go out. One that is not ticked is written nowhere. One a style or
  the dates need stays ticked.
- **Decimals of the coordinates.** Five decimals are about one metre. Fewer make the file lighter.
- **Goes out as.** GeoJSON is read everywhere. FlatGeobuf is lighter, but the site needs the `flatgeobuf` plugin.
- **Online data.** An XYZ, WMS or WMTS layer goes out by its address. A WFS, OGC API or online GeoJSON layer is
  read at its service when that is allowed, and copied otherwise; the reason is shown.
- **Dates.** A layer whose **Temporal** tab is on in QGIS plays on the time bar of the map, with the `timeline`
  plugin: a date field, a start and an end, or a fixed period. The field must be of a date type. The other modes
  (duration, expression) are told as not carried over, and the layer shows at every date.
- **Not carried over.** What GeoLeaf cannot draw is written here **before** the export.

A marker that is not a disc goes out as an icon if a single style of the layer is ticked.

## Set up the map

The **Project**, **Map** and **Modules** tabs, and the layer settings in the Layers tab, hold every GeoLeaf
setting.

- An unticked box: the setting keeps its default, shown in grey. Tick it to change it.
- **Search a setting** filters by name. **Changed**, **Advanced** and **Deprecated** narrow the list.
- The question mark says what a setting is for.
- **Undo** and **Redo** work for every gesture.
- A module marked as a GeoLeaf plugin needs one more package on the site.

**Menu of the map.** **Map** tab, choose **Menu**, then **Create the menu**: it starts from the one GeoLeaf arranges
by itself. `tabs` holds the tabs, `main` the functions always in view, `bottom` the bottom panel and `settings` the
settings; each function is chosen by its name. Placing a function does not switch it on: its module does.
**Go back to the menu of GeoLeaf** takes this setting away.

Your choices are kept with the QGIS project: save it.

The **Validation** tab checks the profile. An error blocks the export, a warning does not. Select a finding to go
to the setting concerned.

## Look before you export

**Preview** opens the map in your browser, with the real GeoLeaf. It follows your changes.

The first time, GeoLeaf is downloaded from the public npm registry (about 12 MB) once you agree, then kept on this
computer. The preview is served to your computer only, and stops with **Profile > Close the preview**.

## Update a profile

- **Exporting to the same place** replaces the profile, once you agree, all at once. The files you had added are
  kept.
- **Profile > Open a folder…** or **Open a zip archive…** takes up an existing profile, wherever it was made.
  Nothing changes in it until you say, in the **Layers** tab, what each layer takes from QGIS.
- If the profile was changed elsewhere, for instance in the studio of GeoLeaf-JS, the window says what is kept,
  what will be replaced, and what you changed on both sides.

## Send to a server

Profiles are sent over **SFTP**, with the OpenSSH of your system.

1. **Export** tab, **As**: **Server (SFTP)**.
2. **Servers…**, then **Add**:

   | Field | Value |
   |---|---|
   | Host | Name, address, or alias of your SSH settings (`~/.ssh/config`) |
   | Port, User | Left empty, your SSH settings decide |
   | Folder of the profiles | The `profiles/` folder of the site, such as `/var/www/map/profiles` |
   | Through the server | The jump server, if one is needed: `user@host:port` |
   | Private key | Only if your usual key does not do |

3. **Test**. The first time, the key of the server is shown: compare it with the one its administrator gives.
4. **Export the profile**.

Behind a VPN, connect the VPN first; there is nothing else to set.

**The map in service stays whole** if the line is cut: the new profile takes over only once everything has
arrived. Send again to go on; what is already there is not sent twice.

**Passwords** are not supported. Use an SSH key; if it has a passphrase, load it in the SSH agent. The plugin keeps
nothing secret.

**Former files.** The plugin does not delete former data from the server: a visitor may still be reading it. The
report names it; you can delete it later.

## Limits

- GeoLeaf does not know all that QGIS draws: heatmaps, clusters, patterns, gradients, effects and fonts are made
  simpler or left out. Every gap is told.
- Local raster files do not go out. Serve them over WMS, WMTS or as tiles.
- A map theme cannot impose its basemap unless it is the first one.
- An address that holds a password or an access key is refused: anyone could read it.
  One that names an account, or carries a long number, is only pointed out: check it yourself.
- GeoLeaf does not load a FlatGeobuf file over 50 MB.
- All that goes out is **public**. Read the ticked attributes again before sending.

## Troubleshooting

| Message | What to do |
|---|---|
| The box of a layer is greyed | The reason stands beside the layer and in its tooltip. |
| Errors block the export | **Validation** tab, then go to the setting. |
| Setting removed by GeoLeaf 4 | Nothing you must do: it does not go out, the map shows. Panel open at first: `ui.openPanel` in the **Map** tab. Light and dark switch: `theme-toggle` module. |
| Setting that GeoLeaf 4 no longer reads | Nothing you must do: it stays in the profile, without effect. |
| The server refused your SSH key | Check the user; load the key in the SSH agent. |
| The server does not show the key it had | Do not insist: call its administrator. If the change is confirmed, remove the former line from `known_hosts` (folder `.ssh`, or `geoleaf_studio/servers` in the QGIS profile). |
| The server refused to write | Check the folder and your rights. |
| An online layer does not show on the site | Its service may refuse other sites (CORS); choose a copy of the data. |
| The online map has not changed | Reload the page without the cache; if not, the server may keep a former copy. |

Report a defect: <https://github.com/geoleaf/qgis/issues>.
