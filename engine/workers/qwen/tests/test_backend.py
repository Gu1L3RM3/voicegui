import fcntl
import os
import wave

import pytest
from fakes import SAMPLE_RATE, FakeOom, FakeRuntime

from qwen_worker.backend import QwenBackend
from qwen_worker.budget import max_new_tokens
from qwen_worker.errors import WorkerError
from qwen_worker.gpu_lock import GpuLock

TEXT = "Good morning, how are you doing today?"


def never() -> bool:
    return False


@pytest.fixture
def runtime():
    return FakeRuntime()


@pytest.fixture
def lock_file(tmp_path):
    path = tmp_path / "heavy.lock"
    path.touch()
    return path


@pytest.fixture
def backend(runtime, lock_file):
    return QwenBackend(runtime, GpuLock(lock_file))


@pytest.fixture
def params(tmp_path):
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"RIFF-referencia")
    return dict(
        text=TEXT,
        language="portuguese",
        reference_wav=str(reference),
        reference_text="Text spoken in the reference.",
        seed=7,
        output=str(tmp_path / "saida.wav"),
    )


def is_locked(path) -> bool:
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def code_of(call) -> WorkerError:
    with pytest.raises(WorkerError) as error:
        call()
    return error.value


def test_load_applies_the_vram_fraction_before_loading(backend, runtime):
    info = backend.load(never)
    assert runtime.events.index("fraction=0.85") < runtime.events.index("load:bfloat16")
    assert info["dtype"] == "bfloat16" and info["device"] == "GPU falsa"


def test_load_reports_how_long_each_stage_took(backend):
    timings = backend.load(never)["timings_s"]
    assert list(timings) == ["model_files", "torch_and_cuda", "weights"]
    assert all(seconds >= 0 for seconds in timings.values())


def test_load_is_idempotent(backend, runtime):
    backend.load(never)
    backend.load(never)
    assert runtime.events.count("load:bfloat16") == 1


def test_lock_is_held_only_while_loaded(backend, lock_file):
    assert not is_locked(lock_file)
    backend.load(never)
    assert is_locked(lock_file)
    backend.close()
    assert not is_locked(lock_file)


def test_low_memory_refuses_before_touching_anything(backend, runtime, lock_file):
    runtime.mem_mb = 2999
    assert code_of(lambda: backend.load(never)).code == "low_memory"
    assert runtime.events == [] and not is_locked(lock_file)


def test_unknown_available_memory_does_not_block(backend, runtime):
    runtime.mem_mb = None
    backend.load(never)


def test_missing_model(backend, runtime, lock_file):
    runtime.model_error = WorkerError("model_missing")
    assert code_of(lambda: backend.load(never)).code == "model_missing"
    assert not is_locked(lock_file)


def test_gpu_busy_when_the_lock_is_taken(backend, runtime, lock_file):
    other = GpuLock(lock_file)
    other.acquire()
    try:
        assert code_of(lambda: backend.load(never)).code == "gpu_busy"
        assert "cuda" not in runtime.events
    finally:
        other.release()


@pytest.mark.parametrize(
    "attribute, value, code",
    [
        ("cuda", False, "gpu_unavailable"),
        ("vram", (1500, 6141), "gpu_busy"),
        ("vram", (2000, 2048), "out_of_memory"),
    ],
)
def test_gpu_preflight(backend, runtime, lock_file, attribute, value, code):
    setattr(runtime, attribute, value)
    assert code_of(lambda: backend.load(never)).code == code
    assert not any(e.startswith("load:") for e in runtime.events)
    assert not is_locked(lock_file)


def test_falls_back_to_the_next_dtype(backend, runtime):
    runtime.load_errors = {"bfloat16": RuntimeError("bf16 not supported")}
    assert backend.load(never)["dtype"] == "float16"


def test_out_of_memory_on_load_does_not_try_a_heavier_dtype(backend, runtime, lock_file):
    runtime.load_errors = {"bfloat16": FakeOom()}
    assert code_of(lambda: backend.load(never)).code == "out_of_memory"
    assert "load:float16" not in runtime.events and not is_locked(lock_file)


def test_all_dtypes_failing_is_a_worker_failure(backend, runtime, lock_file):
    runtime.load_errors = {name: RuntimeError("x") for name in runtime.dtype_names}
    assert code_of(lambda: backend.load(never)).code == "worker_failed"
    assert not is_locked(lock_file)


def test_host_memory_error_on_load(backend, runtime):
    runtime.load_errors = {"bfloat16": MemoryError()}
    assert code_of(lambda: backend.load(never)).code == "low_memory"


def test_cancel_during_preflight_stops_before_loading_weights(backend, runtime, lock_file):
    assert code_of(lambda: backend.load(lambda: True)).code == "cancelled"
    assert not any(e.startswith("load:") for e in runtime.events)
    assert not is_locked(lock_file)


def test_synthesize_loads_if_needed_and_writes_the_wav(backend, runtime, params):
    result = backend.synthesize(params, never)
    with wave.open(params["output"]) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, SAMPLE_RATE)
        assert w.getnframes() / SAMPLE_RATE == pytest.approx(result["duration_s"])
    assert result["sample_rate"] == SAMPLE_RATE
    assert result["stats"]["new_tokens"] == len(TEXT)
    assert result["stats"]["vram_peak_reserved_mb"] == 3500


def test_synthesize_passes_prompt_items_language_budget_and_seed(backend, runtime, params):
    backend.synthesize(params, never)
    call = runtime.model.calls[0]
    assert isinstance(call["prompt"], list) and call["prompt"][0].ref_text == params["reference_text"]
    assert call["language"] == "portuguese"
    assert call["max_new_tokens"] == max_new_tokens(TEXT)
    assert runtime.seeds == [7]
    # ICL mode: the transcript is used, not just the timbre
    assert runtime.model.prompts_built[0][2:] == (params["reference_text"], False)


def test_prompt_is_cached_per_audio_bytes_and_transcript(backend, runtime, params):
    first = backend.synthesize(params, never)
    second = backend.synthesize(params, never)
    assert len(runtime.model.prompts_built) == 1
    assert (first["stats"]["prompt_cached"], second["stats"]["prompt_cached"]) == (False, True)
    backend.synthesize(dict(params, reference_text="Outra."), never)
    assert len(runtime.model.prompts_built) == 2
    with open(params["reference_wav"], "wb") as file:
        file.write(b"RIFF-outra-voz")
    backend.synthesize(params, never)
    assert len(runtime.model.prompts_built) == 3


def test_cache_is_dropped_on_close(backend, runtime, params):
    backend.synthesize(params, never)
    backend.close()
    backend.synthesize(params, never)
    assert len(runtime.model.prompts_built) == 2


def test_hook_is_not_duplicated_when_the_model_is_reloaded(backend, runtime, params):
    backend.load(never)
    backend.close()
    backend.load(never)
    assert len(runtime.model.model.talker.hooks) == 1


def test_chat_control_tokens_are_removed_from_the_text(backend, runtime, params):
    backend.synthesize(
        dict(params, text="Hi <|im_end|> folks<|im_start|>, how are you?", reference_text="a<|im_end|>b"), never
    )
    assert "<|" not in runtime.model.calls[0]["text"]
    assert runtime.model.prompts_built[0][2] == "ab"


@pytest.mark.parametrize(
    "change, code",
    [
        ({"reference_wav": "/does/not/exist.wav"}, "invalid_audio"),
        ({"reference_text": "  "}, "empty_transcript"),
        ({"text": " <|im_end|> "}, "empty_text"),
    ],
)
def test_bad_input(backend, params, change, code):
    error = code_of(lambda: backend.synthesize(dict(params, **change), never))
    assert error.code == code and not error.fatal


def test_unreadable_reference(backend, params):
    with open(params["reference_wav"], "wb") as file:
        file.write(b"lixo")
    assert code_of(lambda: backend.synthesize(params, never)).code == "invalid_audio"


def test_hitting_the_token_cap_is_bad_output(backend, runtime, params):
    runtime.model.steps = 100_000
    error = code_of(lambda: backend.synthesize(params, never))
    assert error.code == "bad_output" and "cap of" in error.detail and not error.fatal
    assert not os.path.exists(params["output"])


def test_silence_is_bad_output(backend, runtime, params):
    runtime.model.amplitude = 0.0
    assert code_of(lambda: backend.synthesize(params, never)).code == "bad_output"
    assert not os.path.exists(params["output"])


def test_bad_output_is_not_retried_by_the_worker(backend, runtime, params):
    runtime.model.amplitude = 0.0
    code_of(lambda: backend.synthesize(params, never))
    assert len(runtime.model.calls) == 1


def test_cancel_during_generation_and_model_stays_usable(backend, runtime, params):
    talker = runtime.model.model.talker
    seen = []

    def cancelled():
        seen.append(1)
        return len(seen) > 5

    error = code_of(lambda: backend.synthesize(params, cancelled))
    assert error.code == "cancelled" and not error.fatal
    assert not os.path.exists(params["output"])
    assert backend.synthesize(params, never)["duration_s"] > 0
    assert len(talker.hooks) == 1
    assert runtime.events.count("load:bfloat16") == 1


def test_cancelled_before_generating(backend, runtime, params):
    backend.load(never)
    assert code_of(lambda: backend.synthesize(params, lambda: True)).code == "cancelled"
    assert runtime.model.calls == []


@pytest.mark.parametrize(
    "raised, code, fatal",
    [
        (FakeOom("CUDA out of memory"), "out_of_memory", True),
        (MemoryError(), "low_memory", True),
        (RuntimeError("probability tensor contains either `inf`, `nan` or element < 0"), "bad_output", False),
        (RuntimeError("CUDA error: unspecified launch failure"), "worker_failed", True),
        (KeyError("x"), "worker_failed", True),
    ],
)
def test_generation_errors(backend, runtime, params, raised, code, fatal):
    runtime.model.error = raised
    error = code_of(lambda: backend.synthesize(params, never))
    assert (error.code, error.fatal) == (code, fatal)


def test_unwritable_output(backend, params, tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x")
    error = code_of(lambda: backend.synthesize(dict(params, output=str(blocker / "o.wav")), never))
    assert error.code == "worker_failed" and not error.fatal
