#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copies the plugin into the default profile of the Windows QGIS 4. Only its own folder is replaced.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
appdata="$(wslpath "$(cd /mnt/c && cmd.exe /c 'echo %APPDATA%' 2>/dev/null | tr -d '\r')")"
plugins="$appdata/QGIS/QGIS4/profiles/${QGIS_PROFILE:-default}/python/plugins"
[ -d "$plugins" ] || { echo "Dossier des plugins absent : $plugins" >&2; exit 1; }
rsync -a --delete --exclude __pycache__ --exclude '*.pyc' "$root/geoleaf_studio/" "$plugins/geoleaf_studio/"
echo "Installé : $plugins/geoleaf_studio"
