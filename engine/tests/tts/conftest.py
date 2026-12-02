import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from voicegui.adapters.tts import QwenWorkerEngine
from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError
from voicegui.domain.models import Language, SynthesisRequest

HERE = Path(__file__).parent


class Harness:
    def __init__(self, tmp_path: Path):
        self.root = tmp_path
        self.worker_dir = tmp_path / "worker"
        self.worker_dir.mkdir()
        shutil.copy(HERE / "fake_worker.py", self.worker_dir / "worker.py")
        self.engines: list[QwenWorkerEngine] = []
        self._outputs = 0

    def engine(self, **options) -> QwenWorkerEngine:
        options = {"load_timeout_s": 10, "synthesis_timeout_s": 10, "cancel_grace_s": 1, **options}
        engine = QwenWorkerEngine(Path(sys.executable), self.worker_dir, **options)
        self.engines.append(engine)
        return engine

    def behave(self, **behavior) -> None:
        (self.worker_dir / "behavior.json").write_text(json.dumps(behavior))

    def request(self, text="olá", **changes) -> SynthesisRequest:
        self._outputs += 1
        values = dict(
            text=text,
            language=Language.PT,
            reference_wav=self.root / "ref.wav",
            reference_text="transcript",
            seed=123,
            output=self.root / f"out{self._outputs}.wav",
        )
        return SynthesisRequest(**{**values, **changes})

    def events(self) -> list[str]:
        path = self.worker_dir / "events.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def pids(self) -> list[int]:
        return [int(e.split()[1]) for e in self.events() if e.startswith("start ")]

    def alive(self) -> list[int]:
        """Worker processes that still exist (zombies count too: the adapter must reap them)."""
        return [pid for pid in self.pids() if Path(f"/proc/{pid}").exists()]

    def wait_for(self, condition, timeout=5.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < deadline, "the condition did not happen in time"
            time.sleep(0.01)

    def wait_event(self, prefix: str) -> None:
        self.wait_for(lambda: any(e.startswith(prefix) for e in self.events()))


class Background:
    """Runs a call in another thread and keeps the result or the error."""

    def __init__(self, call, *args):
        self.result = self.error = None
        self._thread = threading.Thread(target=self._run, args=(call, args), daemon=True)
        self._thread.start()

    def _run(self, call, args):
        try:
            self.result = call(*args)
        except BaseException as error:
            self.error = error

    def join(self, timeout=8.0):
        self._thread.join(timeout)
        assert not self._thread.is_alive(), "the call did not finish"
        return self

    @property
    def code(self):
        assert isinstance(self.error, DomainError), repr(self.error)
        return self.error.code


@pytest.fixture
def harness(tmp_path):
    h = Harness(tmp_path)
    yield h
    for engine in h.engines:
        engine.close()
    assert h.alive() == [], "worker processes were left behind"


@pytest.fixture
def background():
    return Background


@pytest.fixture
def token():
    return CancelToken()
