"""The protocol is tested in a real process: descriptors, stdin and process exit."""

import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
SCRIPT = "import sys; sys.path[:0] = [{tests!r}, {root!r}]; import server_fixture; server_fixture.main()"


class Client:
    def __init__(self):
        code = SCRIPT.format(tests=str(TESTS), root=str(TESTS.parent))
        self.process = subprocess.Popen(
            [sys.executable, "-c", code],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.lines: queue.Queue = queue.Queue()
        self.errors: list[str] = []
        threading.Thread(target=self._pump, daemon=True).start()
        self._errors = threading.Thread(target=lambda: self.errors.extend(self.process.stderr), daemon=True)
        self._errors.start()

    def _pump(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send(self, **message):
        self.send_raw(json.dumps(message))

    def send_raw(self, line):
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def receive(self, timeout=10.0):
        line = self.lines.get(timeout=timeout)
        return None if line is None else json.loads(line)

    def wait(self, timeout=10.0):
        code = self.process.wait(timeout)
        self._errors.join(timeout)
        return code

    def stderr(self):
        return "".join(self.errors)


@pytest.fixture
def client():
    c = Client()
    assert c.receive() == {"event": "hello", "protocol": 1, "pid": c.process.pid}
    yield c
    if c.process.poll() is None:
        c.process.kill()
        c.process.wait()


def test_load(client):
    client.send(op="load", id=1)
    assert client.receive() == {"id": 1, "ok": True, "loaded": True}


def test_synthesize_returns_the_backend_result(client):
    client.send(op="synthesize", id=2, text="oi")
    assert client.receive() == {"id": 2, "ok": True, "echo": "oi"}


def test_library_prints_never_reach_the_protocol(client):
    client.send(op="synthesize", id=3, text="barulho")
    assert client.receive() == {"id": 3, "ok": True, "echo": "barulho"}
    client.process.stdin.close()
    client.wait()
    for noise in ("library print", "direct write to fd 1", "subprocess talking"):
        assert noise in client.stderr()
    assert client.receive() is None


def test_libraries_cannot_consume_the_protocol_input(client):
    client.send(op="synthesize", id=4, text="ler-stdin")
    assert client.receive() == {"id": 4, "ok": True, "echo": "stdin=''"}


def test_known_error_keeps_the_process_alive(client):
    client.send(op="synthesize", id=5, text="ruim")
    assert client.receive() == {
        "id": 5,
        "ok": False,
        "code": "bad_output",
        "detail": "bad on purpose",
        "fatal": False,
    }
    client.send(op="load", id=6)
    assert client.receive()["ok"]


@pytest.mark.parametrize("text, code", [("fatal", "out_of_memory"), ("explode", "worker_failed")])
def test_fatal_and_unexpected_errors_answer_and_exit(client, text, code):
    client.send(op="synthesize", id=7, text=text)
    response = client.receive()
    assert (response["code"], response["fatal"]) == (code, True)
    assert client.wait() == 1


def test_garbage_and_unknown_operations_do_not_kill_the_worker(client):
    client.send_raw("this is not json")
    client.send_raw("[1, 2]")
    client.send(op="load")  # no id
    client.send(op="dancar", id=8)
    assert client.receive()["code"] == "worker_failed"
    client.send(op="load", id=9)
    assert client.receive() == {"id": 9, "ok": True, "loaded": True}


def test_cancel_interrupts_the_running_request(client):
    client.send(op="synthesize", id=10, text="demorado")
    time.sleep(0.2)
    client.send(op="cancel", id=10)
    assert client.receive()["code"] == "cancelled"
    client.send(op="synthesize", id=11, text="oi")
    assert client.receive()["ok"]


def test_cancel_of_a_queued_request_applies_when_it_starts(client):
    client.send(op="synthesize", id=12, text="demorado")
    client.send(op="synthesize", id=13, text="demorado")
    client.send(op="cancel", id=13)
    client.send(op="cancel", id=12)
    assert [client.receive()["code"] for _ in range(2)] == ["cancelled", "cancelled"]


def test_shutdown_exits_cleanly_and_closes_the_backend(client):
    client.send(op="shutdown")
    assert client.wait() == 0
    assert "backend closed" in client.stderr()


def test_stdin_eof_exits(client):
    client.process.stdin.close()
    assert client.wait() == 0
    assert "backend closed" in client.stderr()


def test_stdin_eof_cancels_the_running_generation(client):
    client.send(op="synthesize", id=14, text="demorado")
    time.sleep(0.2)
    started = time.monotonic()
    client.process.stdin.close()
    assert client.wait() == 0
    assert time.monotonic() - started < 2


def test_stdin_eof_kills_even_a_generation_that_ignores_cancel(client):
    client.send(op="synthesize", id=15, text="surdo")
    time.sleep(0.2)
    started = time.monotonic()
    client.process.stdin.close()
    assert client.wait() == 0
    assert time.monotonic() - started < 3
