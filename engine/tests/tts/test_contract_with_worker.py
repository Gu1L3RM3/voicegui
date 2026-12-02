"""Adapter against the real worker (protocol + backend), with the fake model from the worker tests."""

import fcntl
import os
import sys
import wave
from pathlib import Path

import pytest

from voicegui.adapters.tts import QwenWorkerEngine
from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import EngineState, Language, SynthesisRequest

WORKER = Path(__file__).resolve().parents[2] / "workers/qwen"

SCRIPT = """
import os, sys
sys.path[:0] = [{worker!r}, {tests!r}]
from fakes import FakeRuntime
from qwen_worker import server
from qwen_worker.backend import QwenBackend
from qwen_worker.gpu_lock import GpuLock


def build():
    runtime = FakeRuntime()
    runtime.model.step_s = float(os.environ.get("FAKE_STEP_S", "0"))
    if os.environ.get("FAKE_SILENT"):
        runtime.model.amplitude = 0.0
    return QwenBackend(runtime, GpuLock({lock!r}))


server.main(build)
"""


@pytest.fixture
def setup(tmp_path):
    lock = tmp_path / "heavy.lock"
    lock.touch()
    (tmp_path / "worker.py").write_text(
        SCRIPT.format(worker=str(WORKER), tests=str(WORKER / "tests"), lock=str(lock))
    )
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"RIFF-falso")
    request = SynthesisRequest(
        text="A short chunk, for the test.",
        language=Language.PT,
        reference_wav=reference,
        reference_text="transcript",
        seed=1,
        output=tmp_path / "saida.wav",
    )
    engine = QwenWorkerEngine(Path(sys.executable), tmp_path, cancel_grace_s=3)
    yield engine, request, lock
    engine.close()


def locked(path) -> bool:
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def test_synthesis_end_to_end_and_lock_released_on_close(setup):
    engine, request, lock = setup
    result = engine.synthesize(request, CancelToken())
    with wave.open(str(request.output)) as w:
        assert w.getframerate() == result.sample_rate == 24_000
        assert w.getnframes() / 24_000 == pytest.approx(result.duration_s)
    assert locked(lock)
    engine.close()
    assert not locked(lock)


def test_gpu_busy(setup):
    engine, request, lock = setup
    fd = os.open(lock, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(DomainError) as error:
            engine.synthesize(request, CancelToken())
        assert error.value.code is ErrorCode.GPU_BUSY
    finally:
        os.close(fd)
    engine.synthesize(request, CancelToken())


def test_bad_output(setup, monkeypatch):
    engine, request, _ = setup
    monkeypatch.setenv("FAKE_SILENT", "1")
    with pytest.raises(DomainError) as error:
        engine.synthesize(request, CancelToken())
    assert error.value.code is ErrorCode.BAD_OUTPUT and engine.state() is EngineState.READY


def test_soft_cancel_then_reuse(setup, monkeypatch, background):
    engine, request, _ = setup
    monkeypatch.setenv("FAKE_STEP_S", "0.05")
    engine.load(CancelToken())
    token = CancelToken()
    call = background(engine.synthesize, request, token)
    assert not token.wait(0.4)
    token.cancel()
    assert call.join(2).code is ErrorCode.CANCELLED
    # still loaded: the hook honored the cancellation without killing the process
    assert engine.state() is EngineState.READY
    assert engine.synthesize(request, CancelToken()).duration_s > 0
