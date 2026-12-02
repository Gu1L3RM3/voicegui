"""Fake engine used by the supervisor tests and the window smoke test.

The behavior comes from FAKE_MODE; FAKE_DIR receives markers (PIDs, "exited cleanly").
"""

import json
import os
import signal
import subprocess
import sys
import time

MODE = os.environ.get("FAKE_MODE", "ok")
FAKE_DIR = os.environ.get("FAKE_DIR")


def mark(name, content=""):
    if FAKE_DIR:
        temporary = os.path.join(FAKE_DIR, f".{name}.tmp")
        with open(temporary, "w", encoding="utf-8") as file:
            file.write(str(content))
        os.replace(temporary, os.path.join(FAKE_DIR, name))


def log(text):
    print(text, file=sys.stderr, flush=True)


def ready(port=45678, token=None):
    line = {"event": "ready", "port": port, "token": token or f"token-{os.getpid()}", "version": "0.1.0"}
    print(json.dumps(line), flush=True)


def wait_for_eof():
    while sys.stdin.buffer.read(4096):
        pass


def main():
    mark("engine.pid", os.getpid())
    log(f"fake engine started ({MODE})")

    if MODE in ("child", "stubborn", "die_with_child"):
        child = subprocess.Popen(["sleep", "120"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        mark("child.pid", child.pid)

    if MODE == "crash_early":
        log("Traceback: ModuleNotFoundError: voicegui")
        sys.exit(3)
    if MODE == "invalid":
        ready(port=0, token="secret")
        wait_for_eof()
        return
    if MODE == "hang":
        log("loading forever")
        wait_for_eof()
        return
    if MODE == "noisy":
        print("stray warning from some library", flush=True)
        sys.stdout.buffer.write(b"\xff\xfe junk\n" + b"x" * 200_000 + b"\n")
        sys.stdout.flush()
    if MODE == "flood":
        # Much more than a pipe buffer, on both channels.
        sys.stderr.write("filling stderr\n" * 100_000)
        sys.stderr.write("LAST LINE\n")
        sys.stderr.flush()
    if MODE == "report_env":
        keys = ["HF_HUB_OFFLINE", "VOICEGUI_DATA_DIR", "PYTHONPATH"]
        mark("env.json", json.dumps({key: os.environ.get(key) for key in keys} | {"cwd": os.getcwd()}))
    if MODE == "stubborn":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

    ready()

    if MODE == "flood":
        sys.stdout.write("after ready\n" * 100_000)
        sys.stdout.flush()
        mark("flooded")
    if MODE in ("die_after_ready", "die_with_child"):
        time.sleep(0.3)
        log("died on purpose")
        sys.exit(7)
    if MODE == "stubborn":
        time.sleep(120)  # limit so it does not linger forever if a test fails
        return

    wait_for_eof()
    mark("clean_exit")


if __name__ == "__main__":
    main()
