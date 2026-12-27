#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Runs a script of the repository under the Python of the Windows QGIS, without any window.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
shopt -s nullglob
found=("/mnt/c/Program Files/QGIS"*/bin/python-qgis.bat)
bat="$(printf '%s\n' "${found[@]}" | sort -V | tail -1)"
[ -n "$bat" ] || { echo "QGIS introuvable sous C:\\Program Files" >&2; exit 1; }
script="$1"; shift
cd /mnt/c
cmd.exe /c "$(wslpath -w "$bat")" "$(wslpath -w "$root/$script")" "$@"
