"""Engine smoke test, as the desktop app runs it: start, readiness line, health check, exit when stdin closes.

    python scripts/smoke_engine.py <engine venv python>            # demo mode (--fake)
    python scripts/smoke_engine.py <engine venv python> --real     # installed engine, real adapters

Demo mode needs no GPU, model or microphone; the release pipeline runs it on every platform, Windows
included, where the engine test suite (which fakes Linux tools) does not run.

`--real` checks an installed engine: the diagnostics must report the worker environment, the voice model and
the transcription model as ready, and listing microphones must not crash (a machine without any, or without an audio system, is fine).
The GPU, ffmpeg and microphone checks are printed but not required (CI runners have none of them).
"""

import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

TIMEOUT_S = 120
REQUIRED_WHEN_REAL = ("worker", "voice_model", "transcription")


def get(ready: dict, path: str) -> tuple[int, object]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{ready['port']}{path}",
        headers={"Authorization": f"Bearer {ready['token']}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def check_real(ready: dict) -> list[str]:
    problems = []
    status, diagnostics = get(ready, "/api/diagnostics")
    assert status == 200, (status, diagnostics)
    assert diagnostics["fake"] is False, diagnostics
    for check in diagnostics["checks"]:
        mark = "ok" if check["ok"] else "--"
        print(f"  [{mark}] {check['id']}: {check['detail']}" + (f" (fix: {check['fix']})" if check["fix"] else ""))
        if check["id"] in REQUIRED_WHEN_REAL and not check["ok"]:
            problems.append(f"check {check['id']} failed: {check['detail']}")
    status, devices = get(ready, "/api/recording/devices")
    print(f"  microphones ({status}): {devices}")
    # A machine without an audio system gets a clear domain error (503 recorder_unavailable), not a crash.
    expected = status == 200 or (isinstance(devices, dict) and devices.get("code") == "recorder_unavailable")
    if not expected:
        problems.append(f"listing microphones crashed: {status} {devices}")
    return problems


def main(python: str, real: bool) -> int:
    with tempfile.TemporaryDirectory() as data:
        command = [python, "-m", "voicegui", "--data-dir", data] + ([] if real else ["--fake"])
        engine = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            line = engine.stdout.readline()
            ready = json.loads(line)
            assert ready.get("event") == "ready", line
            status, _ = get(ready, "/api/health")
            assert status == 200, status
            print(f"engine ready on port {ready['port']}, health ok")
            problems = check_real(ready) if real else []

            started = time.monotonic()
            engine.stdin.close()  # the app's exit request
            code = engine.wait(TIMEOUT_S)
            print(f"engine exited with code {code} after {time.monotonic() - started:.1f} s")
            for problem in problems:
                print(f"FAILED: {problem}", file=sys.stderr)
            return 0 if code == 0 and not problems else 1
        except BaseException:
            engine.kill()
            print(engine.stderr.read(), file=sys.stderr)
            raise


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], "--real" in sys.argv[2:]))
