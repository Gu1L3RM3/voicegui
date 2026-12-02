"""A worker process: JSON lines on stdin/stdout, stderr forwarded to the engine log."""

import json
import logging
import queue
import subprocess
import threading
from collections import deque
from collections.abc import Mapping
from pathlib import Path

log = logging.getLogger("voicegui.tts")
worker_log = logging.getLogger("voicegui.tts.worker")

_TAIL_LINES = 40
_MAX_LINE_CHARS = 2000
_REAP_TIMEOUT_S = 10.0


class WorkerExited(Exception):
    """The worker closed its output (or input): it died or is dying."""


class WorkerProcess:
    def __init__(self, python: str, script: Path, cwd: Path, env: Mapping[str, str]):
        self._process = subprocess.Popen(
            [python, "-u", str(script)],
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self._messages: queue.Queue = queue.Queue()
        self._tail: deque[str] = deque(maxlen=_TAIL_LINES)
        # both pipes are always drained: the worker never blocks writing
        self._readers = [
            threading.Thread(target=self._read_messages, name="tts-stdout", daemon=True),
            threading.Thread(target=self._read_log, name="tts-stderr", daemon=True),
        ]
        for reader in self._readers:
            reader.start()

    @property
    def pid(self) -> int:
        return self._process.pid

    def alive(self) -> bool:
        return self._process.poll() is None

    def send(self, message: dict) -> None:
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
        except (OSError, ValueError) as error:  # broken or already closed pipe
            raise WorkerExited() from error

    def receive(self, timeout: float) -> dict | None:
        """Next protocol message, or None if nothing arrived in time."""
        try:
            message = self._messages.get(timeout=timeout)
        except queue.Empty:
            return None
        if message is None:
            self._messages.put(None)
            raise WorkerExited()
        return message

    def stop(self, timeout: float) -> None:
        """Polite exit (end of stdin); kills it if past the deadline."""
        self._close_stdin()
        try:
            self._process.wait(timeout)
        except subprocess.TimeoutExpired:
            log.warning("worker %s did not exit within %.1f s; killing it", self.pid, timeout)
        self.kill()

    def kill(self) -> None:
        """Kills (if needed) and reaps the process. May be called more than once."""
        if self._process.poll() is None:
            self._process.kill()
        try:
            self._process.wait(_REAP_TIMEOUT_S)
        except subprocess.TimeoutExpired:  # stuck in the kernel (GPU driver)
            log.error("worker %s did not end even with SIGKILL", self.pid)
        self._close_stdin()
        for reader in self._readers:
            reader.join(1.0)

    def exit_status(self, timeout: float = 2.0) -> tuple[int | None, str]:
        """After WorkerExited: exit code and end of stderr."""
        try:
            self._process.wait(timeout)
        except subprocess.TimeoutExpired:
            pass
        code = self._process.poll()
        self.kill()
        return code, "\n".join(self._tail)

    def _close_stdin(self) -> None:
        try:
            self._process.stdin.close()
        except (OSError, ValueError):
            pass

    def _read_messages(self) -> None:
        try:
            with self._process.stdout as stream:
                for line in stream:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        message = None
                    if isinstance(message, dict):
                        self._messages.put(message)
                    else:
                        log.warning("invalid line from the worker: %r", line[:200])
        finally:
            self._messages.put(None)

    def _read_log(self) -> None:
        with self._process.stderr as stream:
            for line in stream:
                line = line.rstrip()[:_MAX_LINE_CHARS]
                if line:
                    self._tail.append(line)
                    worker_log.info("%s", line)
