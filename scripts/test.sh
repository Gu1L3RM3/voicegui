#!/usr/bin/env bash
set -Eeuo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
scratch=$(mktemp -d)
release="$root/src-tauri/target/release/voicegui"
release_backup="$scratch/voicegui"
if [[ -e "$release" ]]; then
  mv -- "$release" "$release_backup"
fi
cleanup() {
  rm -f -- "$release"
  [[ ! -e "$release_backup" ]] || mv -- "$release_backup" "$release"
  rm -rf -- "$scratch"
}
trap cleanup EXIT
mkdir -p "$scratch/bin" "$(dirname -- "$release")"

cat >"$scratch/bin/npm" <<'EOF'
#!/bin/sh
exit 0
EOF
cat >"$scratch/bin/npx" <<EOF
#!/bin/sh
printf '#!/bin/sh\nexit 0\n' >'$release'
chmod +x '$release'
EOF
cat >"$scratch/bin/uv" <<'EOF'
#!/bin/sh
case "$*" in
  *'--project workers/qwen'*) mkdir -p workers/qwen/.venv/bin ;;
  *)
    mkdir -p .venv/bin
    printf '#!/bin/sh\nexit 0\n' >.venv/bin/python
    chmod +x .venv/bin/python
    ;;
esac
EOF
cat >"$scratch/bin/update-desktop-database" <<'EOF'
#!/bin/sh
exit 0
EOF
chmod +x "$scratch/bin/"*

test_home="$scratch/home"
HOME="$test_home" PATH="$scratch/bin:$PATH" "$root/scripts/install.sh" >/dev/null
test -x "$test_home/.local/bin/voicegui"
test -f "$test_home/.local/share/voicegui/app/engine/pyproject.toml"
test -f "$test_home/.local/share/applications/voicegui.desktop"
grep -Fx "Exec=$test_home/.local/bin/voicegui" "$test_home/.local/share/applications/voicegui.desktop" >/dev/null
test -f "$test_home/.local/share/icons/hicolor/scalable/apps/voicegui.svg"
printf 'preservar\n' >"$test_home/.local/share/voicegui/data/voice.txt"

HOME="$test_home" PATH="$scratch/bin:$PATH" "$root/scripts/uninstall.sh" >/dev/null
test ! -e "$test_home/.local/bin/voicegui"
test ! -e "$test_home/.local/share/voicegui/app"
test ! -e "$test_home/.local/share/applications/voicegui.desktop"
test -f "$test_home/.local/share/voicegui/data/voice.txt"

# Release package: prebuilt binary in bin/, nothing is built (npm and npx must not run).
package="$scratch/package"
mkdir -p "$package/bin" "$package/scripts" "$package/assets" "$package/engine"
cp "$root/scripts/install.sh" "$root/scripts/uninstall.sh" "$package/scripts/"
cp "$root/assets/voicegui.svg" "$package/assets/"
cp "$root/engine/pyproject.toml" "$package/engine/"
printf '#!/bin/sh\necho packaged\n' >"$package/bin/voicegui"
chmod +x "$package/bin/voicegui"
printf '#!/bin/sh\necho "npm must not run" >&2\nexit 1\n' >"$scratch/bin/npm"
cp "$scratch/bin/npm" "$scratch/bin/npx"
package_home="$scratch/package-home"
HOME="$package_home" PATH="$scratch/bin:$PATH" "$package/scripts/install.sh" >/dev/null
test "$("$package_home/.local/bin/voicegui")" = packaged
test -f "$package_home/.local/share/voicegui/app/engine/pyproject.toml"

echo 'scripts: ok'
