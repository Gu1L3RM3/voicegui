import json
import logging
import os
import signal
import time
import wave
from pathlib import Path

import pytest

from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import EngineState, SynthesisResult


def code_of(call) -> ErrorCode:
    with pytest.raises(DomainError) as error:
        call()
    return error.value.code


def sent(harness) -> list[dict]:
    return [json.loads(e.split(" ", 1)[1]) for e in harness.events() if e.startswith("synthesize ")]


def test_synthesize_loads_if_needed_and_returns_the_result(harness, token):
    engine = harness.engine()
    request = harness.request()
    assert engine.synthesize(request, token) == SynthesisResult(sample_rate=24_000, duration_s=1.0)
    with wave.open(str(request.output)) as w:
        assert w.getnframes() == 24_000
    assert engine.state() is EngineState.READY


def test_request_reaches_the_worker(harness, token):
    harness.engine().synthesize(harness.request("Olá, mundo!"), token)
    message = sent(harness)[0]
    assert message["text"] == "Olá, mundo!"
    assert message["language"] == "portuguese"
    assert (message["seed"], message["reference_text"]) == (123, "transcript")
    assert message["reference_wav"] == str(harness.root / "ref.wav")


def test_relative_paths_are_resolved_against_the_engine_directory(harness, token, monkeypatch):
    monkeypatch.chdir(harness.root)
    harness.engine().synthesize(harness.request(reference_wav=Path("ref.wav"), output=Path("o.wav")), token)
    assert sent(harness)[0]["output"] == str(harness.root / "o.wav")
    assert (harness.root / "o.wav").exists()


def test_state_is_busy_while_generating(harness, token, background):
    engine = harness.engine()
    call = background(engine.synthesize, harness.request("slow"), token)
    harness.wait_event("synthesize")
    assert engine.state() is EngineState.BUSY
    assert call.join().error is None
    assert engine.state() is EngineState.READY


def test_bad_output_keeps_the_model_loaded(harness, token):
    engine = harness.engine()
    assert code_of(lambda: engine.synthesize(harness.request("bad_output"), token)) is ErrorCode.BAD_OUTPUT
    assert engine.state() is EngineState.READY
    engine.synthesize(harness.request(), token)
    assert len(harness.pids()) == 1
    assert len(sent(harness)) == 2  # the adapter does not retry by itself


@pytest.mark.parametrize(
    "text, code",
    [
        ("crash", ErrorCode.WORKER_FAILED),
        ("oom", ErrorCode.OUT_OF_MEMORY),
        ("sigkill", ErrorCode.LOW_MEMORY),
        ("fatal", ErrorCode.OUT_OF_MEMORY),
    ],
)
def test_crash_is_reported_and_the_next_call_respawns(harness, token, text, code):
    engine = harness.engine()
    assert code_of(lambda: engine.synthesize(harness.request(text), token)) is code
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []
    engine.synthesize(harness.request(), token)
    assert len(harness.pids()) == 2


def test_crash_while_writing_leaves_no_partial_file(harness, token):
    request = harness.request("crash_mid_write")
    assert code_of(lambda: harness.engine().synthesize(request, token)) is ErrorCode.LOW_MEMORY
    assert not list(harness.root.glob(".*.part")) and not request.output.exists()


def test_unusable_output_path_is_a_domain_error(harness, token):
    blocker = harness.root / "arquivo"
    blocker.write_text("x")
    request = harness.request(output=blocker / "o.wav")
    assert code_of(lambda: harness.engine().synthesize(request, token)) is ErrorCode.WORKER_FAILED


def test_worker_that_died_while_idle_is_replaced_silently(harness, token):
    engine = harness.engine()
    engine.load(token)
    os.kill(harness.pids()[0], signal.SIGKILL)
    harness.wait_for(lambda: engine.state() is EngineState.UNLOADED)
    engine.synthesize(harness.request(), token)
    assert len(harness.pids()) == 2


@pytest.mark.parametrize("text", ["unknown_code", "no_output", "malformed"])
def test_protocol_surprises_are_worker_failures(harness, token, text):
    engine = harness.engine()
    assert code_of(lambda: engine.synthesize(harness.request(text), token)) is ErrorCode.WORKER_FAILED


def test_stale_output_from_a_previous_run_is_not_mistaken_for_success(harness, token):
    request = harness.request("no_output")
    request.output.write_bytes(b"velho")
    assert code_of(lambda: harness.engine().synthesize(request, token)) is ErrorCode.WORKER_FAILED


def test_garbage_and_stale_lines_are_ignored(harness, token):
    assert harness.engine().synthesize(harness.request("garbage"), token).duration_s == 1.0


def test_chunk_timeout_kills_the_worker(harness, token):
    engine = harness.engine(synthesis_timeout_s=0.5)
    assert code_of(lambda: engine.synthesize(harness.request("deaf"), token)) is ErrorCode.TIMEOUT
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []
    engine.synthesize(harness.request(), token)


def test_chunk_timeout_does_not_count_the_load(harness, token):
    harness.behave(load="slow")  # 0,5 s
    harness.engine(synthesis_timeout_s=0.3).synthesize(harness.request(), token)


def test_soft_cancel_keeps_the_same_worker(harness, token, background):
    engine = harness.engine()
    request = harness.request("hang")
    call = background(engine.synthesize, request, token)
    harness.wait_event("synthesize")
    started = time.monotonic()
    token.cancel()
    assert call.join().code is ErrorCode.CANCELLED
    assert time.monotonic() - started < 0.8
    assert engine.state() is EngineState.READY and not request.output.exists()
    engine.synthesize(harness.request(), CancelToken())
    assert len(harness.pids()) == 1


def test_unresponsive_worker_is_killed_after_the_grace_period(harness, token, background):
    engine = harness.engine(cancel_grace_s=0.4)
    call = background(engine.synthesize, harness.request("deaf"), token)
    harness.wait_event("synthesize")
    started = time.monotonic()
    token.cancel()
    assert call.join().code is ErrorCode.CANCELLED
    assert 0.35 <= time.monotonic() - started < 3
    assert engine.state() is EngineState.UNLOADED and harness.alive() == []


def test_success_that_arrives_after_the_cancel_still_counts_as_cancelled(harness, token, background):
    engine = harness.engine(cancel_grace_s=5)
    request = harness.request("late_ok")
    call = background(engine.synthesize, request, token)
    harness.wait_event("synthesize")
    token.cancel()
    assert call.join().code is ErrorCode.CANCELLED
    assert not request.output.exists() and engine.state() is EngineState.READY


def test_cancelled_before_starting_sends_nothing(harness, token):
    engine = harness.engine()
    engine.load(token)
    cancelled = CancelToken()
    cancelled.cancel()
    assert code_of(lambda: engine.synthesize(harness.request(), cancelled)) is ErrorCode.CANCELLED
    assert sent(harness) == [] and engine.state() is EngineState.READY


def test_calls_are_serialized(harness, background):
    engine = harness.engine()
    calls = [background(engine.synthesize, harness.request("slow"), CancelToken()) for _ in range(3)]
    assert all(c.join().error is None for c in calls)
    assert len(harness.pids()) == 1 and len(sent(harness)) == 3


def test_cancel_while_waiting_for_the_engine(harness, token, background):
    engine = harness.engine()
    first = background(engine.synthesize, harness.request("hang"), token)
    harness.wait_event("synthesize")
    waiting = CancelToken()
    second = background(engine.synthesize, harness.request(), waiting)
    waiting.cancel()
    assert second.join(2).code is ErrorCode.CANCELLED
    assert engine.state() is EngineState.BUSY
    token.cancel()
    first.join()


def test_worker_stderr_goes_to_the_log_without_blocking(harness, token, caplog):
    caplog.set_level(logging.INFO, logger="voicegui.tts.worker")
    harness.engine().synthesize(harness.request("noisy"), token)
    harness.wait_for(lambda: any("bytes invalidos" in r.getMessage() for r in caplog.records))
    assert sum("noise" in r.getMessage() for r in caplog.records) == 20_000
