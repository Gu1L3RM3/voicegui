#!/usr/bin/env bash
# Fails unless every manifest carries the given version (the release tag without the leading "v").
#   scripts/check-version.sh 0.2.0
set -Eeuo pipefail

version=${1:?version}
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
status=0

check() {
  local file=$1 found=$2
  if [[ "$found" != "$version" ]]; then
    echo "$file has version '$found', the tag says '$version'." >&2
    status=1
  fi
}

check src-tauri/Cargo.toml "$(sed -n 's/^version = "\(.*\)"/\1/p' "$root/src-tauri/Cargo.toml" | head -1)"
check package.json "$(sed -n 's/^  "version": "\(.*\)",/\1/p' "$root/package.json" | head -1)"
check ui/package.json "$(sed -n 's/^  "version": "\(.*\)",/\1/p' "$root/ui/package.json" | head -1)"
check engine/pyproject.toml "$(sed -n 's/^version = "\(.*\)"/\1/p' "$root/engine/pyproject.toml" | head -1)"
check engine/src/voicegui/__main__.py "$(sed -n 's/^_VERSION = "\(.*\)"/\1/p' "$root/engine/src/voicegui/__main__.py")"

exit "$status"
