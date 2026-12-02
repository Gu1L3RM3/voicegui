#!/usr/bin/env bash
# End-to-end test of the Linux release package, as a user would run it (CI runner, no GPU or microphone):
# install.sh from the extracted package (real uv, CUDA torch, both models), the installed engine with real
# adapters, the worker environment, and uninstall.sh keeping the data.
#   scripts/ci/test-linux-install.sh <extracted package dir>
set -Eeuo pipefail

package=${1:?package dir}
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
base="$HOME/.local/share/voicegui"
engine="$base/app/engine"
step() { printf '\n=== %s\n' "$*"; }

step Install
"$package/install.sh"
test -x "$HOME/.local/bin/voicegui"
test -x "$engine/.venv/bin/python"
test -x "$engine/workers/qwen/.venv/bin/python"
grep -Fx "Exec=$HOME/.local/bin/voicegui" "$HOME/.local/share/applications/voicegui.desktop" >/dev/null
# The prebuilt binary must find its libraries on a stock system with the documented packages.
if ldd "$HOME/.local/bin/voicegui" | grep 'not found'; then
  echo 'FAILED: missing libraries' >&2
  exit 1
fi

step 'Worker environment'
"$engine/workers/qwen/.venv/bin/python" -c \
  "import torch, qwen_tts; print('torch', torch.__version__, 'cuda build', torch.version.cuda); assert torch.version.cuda, 'CPU-only torch'"

step 'Installed engine (real adapters)'
"$engine/.venv/bin/python" "$repo/scripts/smoke_engine.py" "$engine/.venv/bin/python" --real

step Uninstall
touch "$base/data/keep.txt"
"$package/scripts/uninstall.sh"
test ! -e "$HOME/.local/bin/voicegui"
test ! -e "$base/app"
test -f "$base/data/keep.txt"

printf '\nLinux install test: ok\n'
