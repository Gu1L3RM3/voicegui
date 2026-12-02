#!/usr/bin/env bash
# Builds the release package of one platform from an already built app binary.
#   scripts/package.sh <linux|windows> <version> <binary> <output dir>
# Linux: VoiceGui-<version>-linux-x86_64.tar.gz; Windows: VoiceGui-<version>-windows-x86_64.zip.
# The package carries the binary and the engine source only: the installer creates the Python environments
# and downloads the models on the user's machine.
set -Eeuo pipefail

platform=${1:?platform}
version=${2:?version}
binary=${3:?binary}
output=${4:?output dir}
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
name="VoiceGui-$version-$platform-x86_64"

mkdir -p "$output"
output=$(cd -- "$output" && pwd)
binary=$(cd -- "$(dirname -- "$binary")" && pwd)/$(basename -- "$binary")
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
package="$stage/$name"
mkdir -p "$package/bin" "$package/scripts" "$package/assets"

# Only tracked files: no venvs, caches or local data.
git -C "$root" ls-files -z -- engine assets LICENSE README.md |
  (cd "$root" && xargs -0 tar -cf -) | tar -C "$package" -xf -
printf '%s\n' "$version" >"$package/VERSION"

case "$platform" in
  linux)
    install -m755 "$binary" "$package/bin/voicegui"
    install -m755 "$root/scripts/install.sh" "$root/scripts/uninstall.sh" "$package/scripts/"
    cat >"$package/install.sh" <<'EOF'
#!/usr/bin/env bash
exec "$(dirname -- "${BASH_SOURCE[0]}")/scripts/install.sh" "$@"
EOF
    chmod 755 "$package/install.sh"
    tar -C "$stage" -czf "$output/$name.tar.gz" "$name"
    echo "$output/$name.tar.gz"
    ;;
  windows)
    cp "$binary" "$package/bin/voicegui.exe"
    cp "$root/scripts/install.ps1" "$root/scripts/uninstall.ps1" "$package/scripts/"
    # Double-click entry point: PowerShell blocks unsigned scripts by default.
    printf '%s\r\n' \
      '@echo off' \
      'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*' \
      'echo.' \
      'pause' >"$package/install.cmd"
    (cd "$stage" && 7z a -tzip -bso0 -bsp0 "$output/$name.zip" "$name")
    echo "$output/$name.zip"
    ;;
  *)
    echo "Unknown platform: $platform" >&2
    exit 1
    ;;
esac
