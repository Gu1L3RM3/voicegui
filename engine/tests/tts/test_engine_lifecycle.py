import subprocess
import sys
import time

import pytest

from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import EngineState


def test_idle_worker_is_unloaded_and_comes_back_on_demand(harness, token):
    engine = harness.engine(idle_timeout_s=0.3)
    engine.synthesize(harness.request(), token)
    harness.wait_for(lambda: engine.state() is EngineState.UNLOADED and not harness.alive())
    assert harness.events()[-1] == "eof"  # polite exit, not SIGKILL
    engine.synthesize(harness.request(), token)
    assert engine.state() is EngineState.READY and len(harness.pids()) == 2


def test_idle_also_applies_after_a_bare_load(harness, token):
    engine = harness.engine(idle_timeout_s=0.3)
    engine.load(token)
    harness.wait_for(lambda: not harness.alive())


def test_idle_never_interrupts_a_generation(harness, token):
    engine = harness.engine(idle_timeout_s=0.2)
    assert engine.synthesize(harness.request("slow"), token).duration_s == 1.0


def test_activity_restarts_the_idle_clock(harness, token):
    engine = harness.engine(idle_timeout_s=0.6)
    for _ in range(5):
        engine.synthesize(harness.request(), token)
        time.sleep(0.25)
    assert len(harness.pids()) == 1


def test_load_call_restarts_the_idle_clock(harness, token):
    engine = harness.engine(idle_timeout_s=0.6)
    for _ in range(5):
        engine.load(token)
        time.sleep(0.25)
    assert len(harness.pids()) == 1


@pytest.mark.parametrize("never", [0, -1])
def test_non_positive_idle_timeout_never_unloads(harness, token, never):
    engine = harness.engine(idle_timeout_s=never)
    engine.load(token)
    time.sleep(0.3)
    assert engine.state() is EngineState.READY


def test_close_leaves_no_process_and_is_idempotent(harness, token):
    engine = harness.engine()
    engine.load(token)
    engine.close()
    engine.close()
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []
    assert harness.events()[-1] == "eof"


def test_closed_engine_does_not_start_again(harness, token):
    engine = harness.engine()
    engine.close()
    with pytest.raises(DomainError) as error:
        engine.synthesize(harness.request(), token)
    assert error.value.code is ErrorCode.WORKER_FAILED
    assert harness.events() == []


def test_close_kills_a_worker_that_ignores_eof(harness, token):
    harness.behave(ignore_eof=True)
    engine = harness.engine(shutdown_timeout_s=0.3)
    engine.load(token)
    engine.close()
    assert harness.alive() == []


@pytest.mark.parametrize("text", ["hang", "deaf"])
def test_close_during_a_generation(harness, token, background, text):
    engine = harness.engine(shutdown_timeout_s=0.5)
    call = background(engine.synthesize, harness.request(text), token)
    harness.wait_event("synthesize")
    started = time.monotonic()
    engine.close()
    assert harness.alive() == []
    assert time.monotonic() - started < 3
    assert call.join().code is ErrorCode.CANCELLED


def test_close_during_a_load(harness, token, background):
    harness.behave(load="hang")
    engine = harness.engine(shutdown_timeout_s=0.5)
    call = background(engine.load, token)
    harness.wait_event("load")
    engine.close()
    assert harness.alive() == []
    assert call.join().code is ErrorCode.CANCELLED


def test_close_releases_a_caller_waiting_in_line(harness, token, background):
    engine = harness.engine(shutdown_timeout_s=0.5)
    first = background(engine.synthesize, harness.request("deaf"), token)
    harness.wait_event("synthesize")
    second = background(engine.synthesize, harness.request(), CancelToken())
    engine.close()
    assert first.join().error is not None and second.join().error is not None
    assert len(harness.pids()) == 1


def test_worker_exits_when_the_engine_process_dies(harness):
    script = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from voicegui.adapters.tts import QwenWorkerEngine\n"
        "from voicegui.domain.cancel import CancelToken\n"
        "QwenWorkerEngine(Path(sys.executable), Path(sys.argv[1])).load(CancelToken())\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", script, str(harness.worker_dir)], check=True, timeout=30)
    assert harness.pids()
    harness.wait_for(lambda: not harness.alive())


def test_importing_the_adapter_does_not_import_torch():
    code = "import sys, voicegui.adapters.tts; print('torch' in sys.modules)"
    output = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert output.stdout.strip() == "False"
