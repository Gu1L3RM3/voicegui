"""`ports.TtsEngine` on top of the Qwen3-TTS worker (protocol in engine/workers/qwen/PROTOCOL.md)."""

import itertools
import logging
import os
import signal
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from ...domain.cancel import CancelToken
from ...domain.errors import DomainError, ErrorCode
from ...domain.models import EngineState, SynthesisRequest, SynthesisResult
from .process import WorkerExited, WorkerProcess

# Windows has no SIGKILL: an OOM kill there just shows up as an exit code.
_SIGKILL = getattr(signal, "SIGKILL", None)
log = logging.getLogger("voicegui.tts")

PROTOCOL_VERSION = 1
_POLL_S = 0.05
_NOT_INSTALLED = "error.worker_not_installed"
_CLOSED = "error.worker_closed"
_PRIVATE_ENV = ("VOICEGUI_TOKEN", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")


class QwenWorkerEngine:
    """Keeps a worker alive between requests and shuts it down when idle, to free the VRAM.

    One request at a time; `state()` and `close()` may be called from any thread. A worker failure is
    not retried: the next request starts another process. `idle_timeout_s <= 0` never unloads.
    """

    def __init__(
        self,
        worker_python: Path,
        worker_dir: Path,
        idle_timeout_s: float = 300.0,
        *,
        load_timeout_s: float = 180.0,
        synthesis_timeout_s: float = 240.0,
        cancel_grace_s: float = 5.0,
        shutdown_timeout_s: float = 5.0,
    ):
        # abspath, not resolve(): the venv python is a symlink and must stay one
        self._python = os.path.abspath(worker_python)
        self._dir = Path(os.path.abspath(worker_dir))
        self._idle_timeout_s = idle_timeout_s
        self._load_timeout_s = load_timeout_s
        self._synthesis_timeout_s = synthesis_timeout_s
        self._cancel_grace_s = cancel_grace_s
        self._shutdown_timeout_s = shutdown_timeout_s

        self._operation = threading.Lock()  # one request at a time
        self._guard = threading.Lock()  # guards the fields below; never held while waiting
        self._worker: WorkerProcess | None = None
        self._loaded = False
        self._activity: EngineState | None = None
        self._idle_timer: threading.Timer | None = None
        self._uses = 0
        self._closed = threading.Event()
        self._ids = itertools.count(1)

    # ---------------------------------------------------------------- porta

    def state(self) -> EngineState:
        with self._guard:
            if self._closed.is_set():
                return EngineState.UNLOADED
            if self._activity is not None:
                return self._activity
            if self._loaded and self._worker is not None and self._worker.alive():
                return EngineState.READY
            return EngineState.UNLOADED

    def load(self, cancel: CancelToken) -> None:
        with self._exclusive(cancel):
            self._ensure_loaded(cancel)

    def synthesize(self, request: SynthesisRequest, cancel: CancelToken) -> SynthesisResult:
        with self._exclusive(cancel):
            worker = self._ensure_loaded(cancel)
            self._set_activity(EngineState.BUSY)
            output = Path(os.path.abspath(request.output))
            try:
                output.unlink(missing_ok=True)  # an old file must not pass for a result
            except OSError as error:
                raise DomainError(ErrorCode.WORKER_FAILED, detail=f"unusable output: {error}") from error
            message = {
                "op": "synthesize",
                "text": request.text,
                "language": request.language.model_name,
                "reference_wav": os.path.abspath(request.reference_wav),
                "reference_text": request.reference_text,
                "seed": request.seed,
                "output": str(output),
            }
            try:
                response = self._call(worker, message, cancel, self._synthesis_timeout_s)
                cancel.raise_if_cancelled()  # the result arrived, but nobody wants it anymore
            except DomainError:
                self._remove_output(output)
                raise
            try:
                result = SynthesisResult(int(response["sample_rate"]), float(response["duration_s"]))
                if not output.is_file():
                    raise ValueError("the worker did not write the output")
            except (KeyError, TypeError, ValueError) as error:
                self._discard(worker)
                raise DomainError(ErrorCode.WORKER_FAILED, detail=f"invalid response: {error!r}") from error
            log.info("chunk generated: %.2f s of audio %s", result.duration_s, response.get("stats", ""))
            return result

    def close(self) -> None:
        self._closed.set()  # the running request notices, kills the worker and exits with CANCELLED
        acquired = self._operation.acquire(timeout=self._shutdown_timeout_s)
        try:
            with self._guard:
                self._cancel_idle_timer()
                worker, self._worker, self._loaded = self._worker, None, False
            if worker is not None:
                worker.stop(self._shutdown_timeout_s)
        finally:
            if acquired:
                self._operation.release()

    # ---------------------------------------------------------------- exclusion and idleness

    @contextmanager
    def _exclusive(self, cancel: CancelToken):
        while True:
            self._raise_if_closed()
            cancel.raise_if_cancelled()
            if self._operation.acquire(timeout=_POLL_S):
                break
        try:
            self._raise_if_closed()
            cancel.raise_if_cancelled()
            with self._guard:
                self._cancel_idle_timer()
                self._uses += 1
            yield
        finally:
            with self._guard:
                self._activity = None
                self._arm_idle_timer()
            self._operation.release()

    def _raise_if_closed(self) -> None:
        if self._closed.is_set():
            raise DomainError(ErrorCode.WORKER_FAILED, _CLOSED)

    def _set_activity(self, activity: EngineState) -> None:
        with self._guard:
            self._activity = activity

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _arm_idle_timer(self) -> None:
        if self._idle_timeout_s > 0 and self._worker is not None and not self._closed.is_set():
            self._idle_timer = threading.Timer(self._idle_timeout_s, self._unload_if_idle, (self._uses,))
            self._idle_timer.daemon = True
            self._idle_timer.start()

    def _unload_if_idle(self, uses: int) -> None:
        if not self._operation.acquire(blocking=False):
            return  # a request is running; it rearms the timer when it ends
        try:
            with self._guard:
                if uses != self._uses or self._closed.is_set():
                    return
                worker, self._worker, self._loaded = self._worker, None, False
            if worker is not None:
                log.info("worker idle for %.0f s; unloading the model", self._idle_timeout_s)
                worker.stop(self._shutdown_timeout_s)
        finally:
            self._operation.release()

    # ---------------------------------------------------------------- worker

    def _ensure_loaded(self, cancel: CancelToken) -> WorkerProcess:
        with self._guard:
            worker, loaded = self._worker, self._loaded
        if worker is not None:
            if loaded and worker.alive():
                return worker
            self._discard(worker)
        self._set_activity(EngineState.LOADING)
        worker = self._spawn()
        try:
            response = self._call(worker, {"op": "load"}, cancel, self._load_timeout_s)
        except BaseException:
            self._discard(worker)  # incomplete load: frees VRAM and the GPU lock
            raise
        with self._guard:
            self._loaded = True
        log.info("model loaded in worker %s: %s", worker.pid, response)
        cancel.raise_if_cancelled()  # cancelled too late to interrupt: the model stays ready
        return worker

    def _spawn(self) -> WorkerProcess:
        script = self._dir / "worker.py"
        for required in (Path(self._python), script):
            if not required.is_file():
                raise DomainError(ErrorCode.WORKER_FAILED, _NOT_INSTALLED, f"does not exist: {required}")
        env = {k: v for k, v in os.environ.items() if k not in _PRIVATE_ENV}
        env.update(HF_HUB_OFFLINE="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        with self._guard:  # together with close(): after it no process is born
            if self._closed.is_set():
                raise DomainError(ErrorCode.CANCELLED)
            try:
                self._worker = WorkerProcess(self._python, script, self._dir, env)
            except OSError as error:
                raise DomainError(ErrorCode.WORKER_FAILED, _NOT_INSTALLED, repr(error)) from error
            return self._worker

    def _discard(self, worker: WorkerProcess) -> None:
        with self._guard:
            if self._worker is worker:
                self._worker, self._loaded = None, False
        worker.kill()

    def _call(self, worker: WorkerProcess, message: dict, cancel: CancelToken, timeout: float) -> dict:
        """Sends a request and waits for the answer, handling cancellation, deadline, shutdown and crashes."""
        request_id = next(self._ids)
        deadline = time.monotonic() + timeout
        kill_at: float | None = None  # deadline for the worker to obey the cancellation
        try:
            worker.send({**message, "id": request_id})
            while True:
                now = time.monotonic()
                if self._closed.is_set():
                    self._discard(worker)
                    raise DomainError(ErrorCode.CANCELLED)
                if kill_at is None and cancel.cancelled:
                    worker.send({"op": "cancel", "id": request_id})
                    kill_at = now + self._cancel_grace_s
                if kill_at is not None and now >= kill_at:
                    log.warning("worker %s ignored the cancellation; killing it", worker.pid)
                    self._discard(worker)
                    raise DomainError(ErrorCode.CANCELLED)
                if now >= deadline:
                    self._discard(worker)
                    code = ErrorCode.TIMEOUT if kill_at is None else ErrorCode.CANCELLED
                    raise DomainError(code, detail=f"{message['op']} took over {timeout:.0f} s")
                response = worker.receive(_POLL_S)
                if response is None:
                    continue
                if response.get("event") == "hello":
                    if response.get("protocol") != PROTOCOL_VERSION:
                        self._discard(worker)
                        raise DomainError(
                            ErrorCode.WORKER_FAILED, detail=f"incompatible protocol: {response}"
                        )
                    continue
                if response.get("id") != request_id:
                    continue
                if response.get("ok") is True:
                    return response
                if response.get("fatal"):
                    self._discard(worker)
                cancel.raise_if_cancelled()
                raise self._failure(response)
        except WorkerExited:
            raise self._crash(worker, cancel) from None

    def _failure(self, response: dict) -> DomainError:
        raw, detail = response.get("code"), response.get("detail") or ""
        try:
            code = ErrorCode(raw)
        except ValueError:
            code = ErrorCode.WORKER_FAILED
        log.warning("worker refused the request: %s %s", raw, detail)
        return DomainError(code, detail=f"{raw}: {detail}")

    def _crash(self, worker: WorkerProcess, cancel: CancelToken) -> DomainError:
        status, tail = worker.exit_status()
        self._discard(worker)
        if self._closed.is_set() or cancel.cancelled:
            return DomainError(ErrorCode.CANCELLED)
        if "out of memory" in tail.lower():
            code = ErrorCode.OUT_OF_MEMORY
        elif status == -_SIGKILL or "MemoryError" in tail:
            code = ErrorCode.LOW_MEMORY  # almost always the kernel OOM killer
        else:
            code = ErrorCode.WORKER_FAILED
        log.error("worker exited unexpectedly (code %s): %s", status, tail[-2000:])
        return DomainError(code, detail=f"worker exited with code {status}:\n{tail[-2000:]}")

    @staticmethod
    def _remove_output(output: Path) -> None:
        """Deletes the output and leftovers of a write interrupted by the worker's death."""
        output.unlink(missing_ok=True)
        for leftover in output.parent.glob(f".{output.name}.*.part"):
            leftover.unlink(missing_ok=True)
