import json
import os
import sys
from pathlib import Path

import pytest

from voicegui.adapters.tts import QwenWorkerEngine
from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode, error_message
from voicegui.domain.models import EngineState


def code_of(call) -> ErrorCode:
    with pytest.raises(DomainError) as error:
        call()
    return error.value.code


def test_constructing_starts_nothing(harness):
    engine = harness.engine()
    assert engine.state() is EngineState.UNLOADED
    assert harness.events() == []


def test_constructing_never_fails(tmp_path):
    engine = QwenWorkerEngine(tmp_path / "no-python", tmp_path / "no-folder")
    assert engine.state() is EngineState.UNLOADED
    engine.close()


@pytest.mark.parametrize("missing", ["python", "script"])
def test_missing_installation_fails_on_load_with_instructions(tmp_path, token, missing):
    python = tmp_path / "python" if missing == "python" else Path(sys.executable)
    engine = QwenWorkerEngine(python, tmp_path)
    with pytest.raises(DomainError) as error:
        engine.load(token)
    assert error.value.code is ErrorCode.WORKER_FAILED and "make setup" in error.value.message
    assert engine.state() is EngineState.UNLOADED
    engine.close()


def test_python_that_cannot_run_is_a_worker_failure(harness, token):
    broken = harness.root / "python"
    broken.write_text("not an executable")
    engine = QwenWorkerEngine(broken, harness.worker_dir)
    assert code_of(lambda: engine.load(token)) is ErrorCode.WORKER_FAILED
    engine.close()


def test_load_starts_one_worker_and_is_idempotent(harness, token):
    engine = harness.engine()
    engine.load(token)
    engine.load(token)
    assert engine.state() is EngineState.READY
    assert len(harness.pids()) == 1 and harness.events().count("load") == 1


def test_worker_environment(harness, token, monkeypatch):
    monkeypatch.setenv("VOICEGUI_TOKEN", "secret")
    monkeypatch.setenv("PYTHONPATH", "/from/the/engine")
    monkeypatch.setenv("VIRTUAL_ENV", "/from/the/engine/.venv")
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    harness.engine().load(token)
    seen = json.loads((harness.worker_dir / "env.json").read_text())
    assert seen["env"]["HF_HUB_OFFLINE"] == "1"
    assert not {"VOICEGUI_TOKEN", "PYTHONPATH", "VIRTUAL_ENV"} & set(seen["env"])
    assert os.path.samefile(seen["cwd"], harness.worker_dir)


def test_state_is_loading_while_loading(harness, token, background):
    harness.behave(load="slow")
    engine = harness.engine()
    call = background(engine.load, token)
    harness.wait_event("load")
    assert engine.state() is EngineState.LOADING
    call.join()
    assert call.error is None and engine.state() is EngineState.READY


@pytest.mark.parametrize(
    "code",
    [
        ErrorCode.MODEL_MISSING,
        ErrorCode.GPU_UNAVAILABLE,
        ErrorCode.GPU_BUSY,
        ErrorCode.LOW_MEMORY,
        ErrorCode.OUT_OF_MEMORY,
        ErrorCode.WORKER_FAILED,
    ],
)
def test_load_errors_keep_the_domain_code_and_end_the_process(harness, token, code):
    harness.behave(load=str(code))
    engine = harness.engine()
    with pytest.raises(DomainError) as error:
        engine.load(token)
    assert error.value.code is code
    assert error.value.message == error_message(code)
    assert code.value in error.value.detail
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []
    harness.behave()
    engine.load(token)
    assert engine.state() is EngineState.READY and len(harness.pids()) == 2


@pytest.mark.parametrize(
    "mode, code",
    [
        ("algo_novo", ErrorCode.WORKER_FAILED),
        ("crash", ErrorCode.WORKER_FAILED),
        ("oom", ErrorCode.OUT_OF_MEMORY),
        ("sigkill", ErrorCode.LOW_MEMORY),
    ],
)
def test_load_failures(harness, token, mode, code):
    harness.behave(load=mode)
    engine = harness.engine()
    assert code_of(lambda: engine.load(token)) is code
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []


def test_crash_detail_carries_the_stderr_tail(harness, token):
    harness.behave(load="crash")
    with pytest.raises(DomainError) as error:
        harness.engine().load(token)
    assert "estourou" in error.value.detail


def test_incompatible_protocol(harness, token):
    harness.behave(protocol=99)
    assert code_of(lambda: harness.engine().load(token)) is ErrorCode.WORKER_FAILED


def test_load_timeout_kills_the_worker(harness, token):
    harness.behave(load="hang")
    engine = harness.engine(load_timeout_s=0.5)
    assert code_of(lambda: engine.load(token)) is ErrorCode.TIMEOUT
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []


def test_cancelled_token_starts_nothing(harness):
    token = CancelToken()
    token.cancel()
    assert code_of(lambda: harness.engine().load(token)) is ErrorCode.CANCELLED
    assert harness.events() == []


def test_cancel_during_load_kills_the_worker_after_the_grace_period(harness, token, background):
    harness.behave(load="hang")
    engine = harness.engine(cancel_grace_s=0.3)
    call = background(engine.load, token)
    harness.wait_event("load")
    token.cancel()
    assert call.join(3).code is ErrorCode.CANCELLED
    assert harness.alive() == [] and any(e.startswith("cancel ") for e in harness.events())


def test_cancel_during_a_load_that_finishes_keeps_the_model(harness, token, background):
    harness.behave(load="slow")
    engine = harness.engine(cancel_grace_s=5)
    call = background(engine.load, token)
    harness.wait_event("load")
    token.cancel()
    assert call.join().code is ErrorCode.CANCELLED
    assert engine.state() is EngineState.READY
