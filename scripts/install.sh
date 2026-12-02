#!/usr/bin/env bash
set -Eeuo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
app_base="$HOME/.local/share/voicegui"
app_dir="$app_base/app"
bin_dir="$HOME/.local/bin"
applications_dir="$HOME/.local/share/applications"
icons_dir="$HOME/.local/share/icons/hicolor/scalable/apps"

for command in npm npx uv tar install mktemp; do
  command -v "$command" >/dev/null || {
    echo "Missing dependency: $command" >&2
    exit 1
  }
done

cd "$root"
npm ci
npx tauri build --no-bundle

mkdir -p "$app_base"
stage=$(mktemp -d "$app_base/.install.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/app"
tar \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='*.pyc' \
  -C "$root" -cf - engine | tar -C "$stage/app" -xf -

(
  cd "$stage/app/engine"
  # The venv moves together with the app; the package must not keep the temporary path.
  uv sync --frozen --no-dev --no-editable
  uv sync --frozen --no-dev --project workers/qwen
  .venv/bin/python -m voicegui.adapters.transcribe.download
)

install -Dm755 "$root/src-tauri/target/release/voicegui" "$bin_dir/voicegui"
install -Dm644 "$root/assets/voicegui.svg" "$icons_dir/voicegui.svg"
mkdir -p "$applications_dir" "$app_base/data"
desktop="$applications_dir/voicegui.desktop"
{
  echo '[Desktop Entry]'
  echo 'Type=Application'
  echo 'Name=VoiceGui'
  echo 'Comment=Local voice cloning studio'
  echo 'Comment[pt_BR]=Clonador de voz local'
  printf 'Exec=%s\n' "$bin_dir/voicegui"
  echo 'Icon=voicegui'
  echo 'Terminal=false'
  echo 'Categories=AudioVideo;Audio;'
  echo 'StartupNotify=true'
} >"$desktop"

old_app="$app_base/.app.old.$$"
if [[ -e "$app_dir" ]]; then
  mv -- "$app_dir" "$old_app"
fi
if ! mv -- "$stage/app" "$app_dir"; then
  [[ ! -e "$old_app" ]] || mv -- "$old_app" "$app_dir"
  exit 1
fi
rm -rf -- "$old_app"

command -v update-desktop-database >/dev/null && update-desktop-database "$applications_dir" >/dev/null 2>&1 || true
echo "VoiceGui installed. Open it from the menu or run $bin_dir/voicegui."
