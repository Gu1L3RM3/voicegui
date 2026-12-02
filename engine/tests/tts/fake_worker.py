"""Fake worker, standard library only. The test installs it as `<worker_dir>/worker.py`.

Loading follows `behavior.json`; each synthesis follows the request text. Everything is logged to `events.log`.
"""

import json
import os
import queue
import signal
import sys
import threading
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
pending: queue.Queue = queue.Queue()
cancelled: set = set()


def record(event: str) -> None:
    with open(HERE / "events.log", "a", encoding="utf-8") as log:
        log.write(event + "\n")


def send(message) -> None:
    sys.stdout.write((message if isinstance(message, str) else json.dumps(message)) + "\n")
    sys.stdout.flush()


def behavior() -> dict:
    path = HERE / "behavior.json"
    return json.loads(path.read_text()) if path.exists() else {}


def read() -> None:
    for line in sys.stdin:
        message = json.loads(line)
        if message["op"] == "cancel":
            record(f"cancel {message['id']}")
            cancelled.add(message["id"])
        else:
            pending.put(message)
    record("eof")
    if not behavior().get("ignore_eof"):
        os._exit(0)


def fail(rid, code, fatal=False) -> None:
    send({"id": rid, "ok": False, "code": code, "detail": f"detail of {code}", "fatal": fatal})
    if fatal:
        os._exit(1)


def die(how: str) -> None:
    if how == "oom":
        print("torch.OutOfMemoryError: CUDA out of memory.", file=sys.stderr, flush=True)
    if how == "sigkill":
        os.kill(os.getpid(), signal.SIGKILL)
    print("Traceback: estourou", file=sys.stderr, flush=True)
    os._exit(1)


def load(message) -> None:
    mode = behavior().get("load", "ok")
    rid = message["id"]
    record("load")
    if mode == "hang":
        time.sleep(60)
    elif mode in ("crash", "oom", "sigkill"):
        die(mode)
    elif mode == "slow":
        time.sleep(0.5)
    elif mode != "ok":
        return fail(rid, mode)
    send({"id": rid, "ok": True, "device": "GPU falsa", "dtype": "bfloat16", "load_s": 0.1})


def synthesize(message) -> None:
    rid, text = message["id"], message["text"]
    record("synthesize " + json.dumps(message))
    if text == "bad_output":
        return fail(rid, "bad_output")
    if text == "fatal":
        return fail(rid, "out_of_memory", fatal=True)
    if text == "unknown_code":
        return fail(rid, "algo_novo")
    if text in ("crash", "oom", "sigkill"):
        die(text)
    if text == "crash_mid_write":
        output = Path(message["output"])
        (output.parent / f".{output.name}.abc.part").write_bytes(b"half written")
        die("sigkill")
    if text in ("hang", "deaf", "late_ok"):
        deadline = time.monotonic() + (0.6 if text == "late_ok" else 60)
        while time.monotonic() < deadline:
            if text == "hang" and rid in cancelled:
                return fail(rid, "cancelled")
            time.sleep(0.01)
    if text == "slow":
        time.sleep(0.6)
    if text == "noisy":
        for i in range(20_000):
            print(f"noise {i} " + "x" * 200, file=sys.stderr)
        sys.stderr.flush()
        sys.stderr.buffer.write(b"bytes invalidos \xff\xfe\n")
        sys.stderr.flush()
    if text == "garbage":
        send("this is not json")
        send("[1]")
        send({"id": rid + 1000, "ok": True})
    if text != "no_output":
        with wave.open(message["output"], "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(24_000)
            writer.writeframes(b"\x00\x10" * 24_000)
    if text == "malformed":
        return send({"id": rid, "ok": True})
    send({"id": rid, "ok": True, "sample_rate": 24_000, "duration_s": 1.0, "stats": {"rtf": 1.5}})


def main() -> None:
    record(f"start {os.getpid()}")
    (HERE / "env.json").write_text(json.dumps({"env": dict(os.environ), "cwd": os.getcwd()}))
    send({"event": "hello", "protocol": behavior().get("protocol", 1), "pid": os.getpid()})
    threading.Thread(target=read, daemon=True).start()
    while True:
        message = pending.get()
        {"load": load, "synthesize": synthesize}[message["op"]](message)


if __name__ == "__main__":
    main()
