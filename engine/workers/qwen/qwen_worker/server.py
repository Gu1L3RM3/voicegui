"""JSON lines protocol loop (see ../PROTOCOL.md). No heavy dependencies.

One thread reads stdin: it is the one that sees cancellation and the end of stdin during a generation.
The main thread runs one request at a time.
"""

import json
import logging
import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from typing import BinaryIO, TextIO

from .errors import WorkerError

log = logging.getLogger("qwen_worker")

PROTOCOL_VERSION = 1
EOF_GRACE_S = 2.0


def serve(
    backend,
    requests: BinaryIO,
    responses: TextIO,
    eof_grace_s: float = EOF_GRACE_S,
    force_exit: Callable[[int], None] = os._exit,
) -> int:
    pending: queue.Queue = queue.Queue()
    cancelled_ids: set[int] = set()
    stopping = threading.Event()

    def read() -> None:
        try:
            for raw in requests:
                message = _parse(raw)
                if message is None:
                    continue
                if message.get("op") == "shutdown":
                    break
                if message.get("op") == "cancel":
                    cancelled_ids.add(message["id"])
                else:
                    pending.put(message)
        finally:
            stopping.set()
            pending.put(None)
            # if the main thread is stuck (loading or a generation without steps), exit anyway
            time.sleep(eof_grace_s)
            sys.stderr.flush()
            force_exit(0)

    def send(message: dict) -> None:
        responses.write(json.dumps(message) + "\n")
        responses.flush()

    send({"event": "hello", "protocol": PROTOCOL_VERSION, "pid": os.getpid()})
    threading.Thread(target=read, name="stdin", daemon=True).start()
    try:
        while (message := pending.get()) is not None:
            response = _handle(
                backend, message, lambda rid=message["id"]: stopping.is_set() or rid in cancelled_ids
            )
            cancelled_ids.discard(message["id"])
            send(response)
            if response.get("fatal"):
                return 1
        return 0
    except BrokenPipeError:
        return 0  # the engine went away
    finally:
        try:
            backend.close()
        except Exception:
            log.exception("failed to shut down the backend")


def _parse(raw: bytes) -> dict | None:
    try:
        message = json.loads(raw)
    except ValueError:
        message = None
    if isinstance(message, dict) and (message.get("op") == "shutdown" or type(message.get("id")) is int):
        return message
    log.warning("ignored protocol line: %r", raw[:200])
    return None


def _handle(backend, message: dict, cancelled: Callable[[], bool]) -> dict:
    rid, op = message["id"], message.get("op")
    try:
        if op not in ("load", "synthesize"):
            raise WorkerError("worker_failed", f"unknown operation: {op!r}")
        if cancelled():
            raise WorkerError("cancelled")
        result = backend.load(cancelled) if op == "load" else backend.synthesize(message, cancelled)
        return {"id": rid, "ok": True, **result}
    except WorkerError as error:
        failure = error
    except Exception as error:
        log.exception("unexpected error in %s", op)
        failure = WorkerError("worker_failed", repr(error)[:500], fatal=True)
    return {"id": rid, "ok": False, "code": failure.code, "detail": failure.detail, "fatal": failure.fatal}


def main(backend_factory: Callable[[], object], eof_grace_s: float = EOF_GRACE_S) -> None:
    """Isolates the protocol descriptors and runs until stdin closes. Never returns."""
    # the real stdout is reserved for the protocol; library (and subprocess) prints go to stderr
    protocol_out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    # same for input: nobody but the loop consumes requests
    protocol_in = os.fdopen(os.dup(0), "rb")
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.close(devnull)
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    code = 1
    try:
        code = serve(backend_factory(), protocol_in, protocol_out, eof_grace_s)
    finally:
        sys.stderr.flush()
        os._exit(code)  # skip the torch/CUDA teardown, which sometimes hangs on exit
