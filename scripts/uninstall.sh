#!/usr/bin/env bash
set -Eeuo pipefail

app_base="$HOME/.local/share/voicegui"
applications_dir="$HOME/.local/share/applications"

rm -f -- \
  "$HOME/.local/bin/voicegui" \
  "$applications_dir/voicegui.desktop" \
  "$HOME/.local/share/icons/hicolor/scalable/apps/voicegui.svg"
rm -rf -- "$app_base/app"

command -v update-desktop-database >/dev/null && update-desktop-database "$applications_dir" >/dev/null 2>&1 || true
echo "VoiceGui uninstalled. Your data was kept in $app_base/data."
