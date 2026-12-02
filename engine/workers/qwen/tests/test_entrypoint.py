"""The real `worker.py` program, as far as possible without a GPU and without torch."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_module_imports_torch_at_import_time():
    code = (
        "import sys; sys.path.insert(0, {root!r});"
        "import worker, qwen_worker.backend, qwen_worker.server, qwen_worker.torch_runtime;"
        "print([m for m in ('torch', 'qwen_tts', 'transformers', 'soundfile') if m in sys.modules])"
    ).format(root=str(ROOT))
    output = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert output.stdout.strip() == "[]"


def test_forces_the_hub_offline():
    code = (
        "import os, sys; sys.path.insert(0, {root!r}); import worker; print(os.environ['HF_HUB_OFFLINE'])"
    ).format(root=str(ROOT))
    output = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "HF_HUB_OFFLINE": "0"},
    )
    assert output.stdout.strip() == "1"


def test_missing_model_is_reported_through_the_protocol(tmp_path):
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "worker.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env={**os.environ, "HF_HOME": str(tmp_path), "HF_HUB_CACHE": str(tmp_path / "hub")},
    )
    try:
        process.stdout.readline()
        process.stdin.write(json.dumps({"op": "load", "id": 1}) + "\n")
        process.stdin.flush()
        response = json.loads(process.stdout.readline())
        process.stdin.close()
        assert process.wait(10) == 0
    finally:
        process.kill()
    assert (response["ok"], response["code"]) == (False, "model_missing")
