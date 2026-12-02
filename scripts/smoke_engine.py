"""Engine smoke test, as the desktop app runs it: start, readiness line, health check, exit when stdin closes.

    python scripts/smoke_engine.py <engine venv python>

Runs in demo mode (`--fake`): no GPU, model or microphone needed. Used by the release pipeline on every
platform, Windows included, where the engine test suite (which fakes Linux tools) does not run.
"""

import json
import subprocess
import sys
import tempfile
import time
import urllib.request

TIMEOUT_S = 60


def main(python: str) -> int:
    with tempfile.TemporaryDirectory() as data:
        engine = subprocess.Popen(
            [python, "-m", "voicegui", "--fake", "--data-dir", data],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            line = engine.stdout.readline()
            ready = json.loads(line)
            assert ready.get("event") == "ready", line
            request = urllib.request.Request(
                f"http://127.0.0.1:{ready['port']}/api/health",
                headers={"Authorization": f"Bearer {ready['token']}"},
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                assert response.status == 200, response.status
            print(f"engine ready on port {ready['port']}, health ok")

            started = time.monotonic()
            engine.stdin.close()  # the app's exit request
            code = engine.wait(TIMEOUT_S)
            print(f"engine exited with code {code} after {time.monotonic() - started:.1f} s")
            return 0 if code == 0 else 1
        except BaseException:
            engine.kill()
            print(engine.stderr.read(), file=sys.stderr)
            raise


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
