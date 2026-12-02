"""Loading and synthesis with Qwen3-TTS, without importing torch: everything that touches it comes from `runtime`."""

import logging
import re
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from .budget import max_new_tokens, plausibility_problem
from .cancel_hook import GenerationCancelled, TalkerGuard
from .errors import WorkerError
from .gpu_lock import GpuLock
from .memory import rss_peak_mb
from .prompt_cache import PromptCache, prompt_key
from .wav import write_wav_atomic

log = logging.getLogger("qwen_worker")

MIN_MEM_AVAILABLE_MB = 3000
MIN_FREE_VRAM_MB = 3800  # measured peak: ~3.6 GB reserved + CUDA context
VRAM_FRACTION = 0.85

# chat markers typed by the user would break how the model prompt is built
_CONTROL_TOKENS = re.compile(r"<\|[^<>|]*\|>")

Cancelled = Callable[[], bool]


@contextmanager
def _timed(timings: dict, stage: str):
    """Times the stage and logs it: slow loads must say where the time went."""
    started = time.monotonic()
    log.info("carga: %s...", stage)
    yield
    timings[stage] = round(time.monotonic() - started, 2)
    log.info("load: %s in %.2f s", stage, timings[stage])


def _check(cancelled: Cancelled) -> None:
    if cancelled():
        raise WorkerError("cancelled")


class QwenBackend:
    def __init__(self, runtime, lock: GpuLock):
        self._runtime = runtime
        self._lock = lock
        self._prompts = PromptCache()
        self._model = None
        self._guard: TalkerGuard | None = None
        self._info: dict = {}

    # ---------------------------------------------------------------- carga

    def load(self, cancelled: Cancelled) -> dict:
        if self._model is not None:
            return self._info
        started = time.monotonic()
        runtime = self._runtime
        available = runtime.mem_available_mb()
        if available is not None and available < MIN_MEM_AVAILABLE_MB:
            raise WorkerError("low_memory", f"MemAvailable={available} MB < {MIN_MEM_AVAILABLE_MB} MB")
        timings: dict[str, float] = {}
        with _timed(timings, "model_files"):
            path = runtime.locate_model()
        self._lock.acquire()
        try:
            with self._classified("carga do modelo"):
                with _timed(timings, "torch_and_cuda"):
                    free = self._check_gpu()
                _check(cancelled)
                with _timed(timings, "weights"):
                    model, dtype = self._load_weights(path, cancelled)
                self._guard = TalkerGuard(model.model.talker)
                self._model = model
        except BaseException:
            self._lock.release()
            raise
        self._info = {
            "device": runtime.device_name(),
            "dtype": dtype,
            "load_s": round(time.monotonic() - started, 2),
            "timings_s": timings,
            "mem_available_mb": available,
            "vram_free_mb": free,
        }
        return self._info

    def _check_gpu(self) -> int:
        runtime = self._runtime
        if not runtime.cuda_available():
            raise WorkerError("gpu_unavailable", "CUDA unavailable")
        free, total = runtime.vram_mb()
        if total < MIN_FREE_VRAM_MB:
            raise WorkerError("out_of_memory", f"the GPU has {total} MB; {MIN_FREE_VRAM_MB} MB are needed")
        if free < MIN_FREE_VRAM_MB:
            raise WorkerError("gpu_busy", f"VRAM livre {free} MB < {MIN_FREE_VRAM_MB} MB")
        runtime.set_memory_fraction(VRAM_FRACTION)
        return free

    def _load_weights(self, path: str, cancelled: Cancelled):
        failures = []
        for dtype in self._runtime.dtype_names:
            _check(cancelled)
            try:
                return self._runtime.load_model(path, dtype), dtype
            except (WorkerError, MemoryError):
                raise
            except FileNotFoundError as error:
                raise WorkerError("model_missing", str(error)) from error
            except Exception as error:
                if self._runtime.is_out_of_memory(error):
                    raise  # a larger dtype would only use more memory
                log.warning("loading with %s failed: %r", dtype, error)
                failures.append(f"{dtype}: {error!r}"[:200])
                self._runtime.release_memory()
        raise WorkerError("worker_failed", "; ".join(failures))

    # ---------------------------------------------------------------- synthesis

    def synthesize(self, params: dict, cancelled: Cancelled) -> dict:
        text = _CONTROL_TOKENS.sub("", params["text"]).strip()
        transcript = _CONTROL_TOKENS.sub("", params["reference_text"]).strip()
        if not text:
            raise WorkerError("empty_text")
        if not transcript:
            raise WorkerError("empty_transcript")
        try:
            reference = Path(params["reference_wav"]).read_bytes()
        except OSError as error:
            raise WorkerError("invalid_audio", f"unreadable reference: {error}") from error
        _check(cancelled)
        self.load(cancelled)
        _check(cancelled)

        budget = max_new_tokens(text)
        with self._classified("generation"):
            prompt, cached = self._voice_prompt(reference, transcript)
            _check(cancelled)
            self._runtime.reset_peak_memory()
            started = time.monotonic()
            with self._guard.watch(cancelled):
                self._runtime.seed(params["seed"])
                wavs, sample_rate = self._model.generate_voice_clone(
                    text=text,
                    language=params["language"],
                    voice_clone_prompt=prompt,
                    max_new_tokens=budget,
                )
            seconds = time.monotonic() - started
        _check(cancelled)

        steps = self._guard.steps
        if steps == 0:
            log.warning("the talker hook did not run: cancellation and token cap have no effect")
        if steps >= budget:
            raise WorkerError("bad_output", f"cap of {budget} tokens reached without end of speech")
        audio = wavs[0]
        sample_rate = int(sample_rate)
        problem = plausibility_problem(audio, sample_rate, text)
        if problem:
            raise WorkerError("bad_output", problem)
        try:
            write_wav_atomic(Path(params["output"]), audio, sample_rate)
        except OSError as error:
            raise WorkerError("worker_failed", f"could not write the output: {error}") from error

        duration = len(audio) / sample_rate
        allocated, reserved = self._runtime.peak_memory_mb()
        return {
            "sample_rate": sample_rate,
            "duration_s": duration,
            "stats": {
                "seconds": round(seconds, 3),
                "rtf": round(seconds / duration, 3),
                "new_tokens": steps,
                "max_new_tokens": budget,
                "prompt_cached": cached,
                "vram_peak_alloc_mb": allocated,
                "vram_peak_reserved_mb": reserved,
                "rss_peak_mb": rss_peak_mb(),
            },
        }

    def _voice_prompt(self, reference: bytes, transcript: str):
        built = []

        def build():
            try:
                audio = self._runtime.decode_audio(reference)
            except Exception as error:
                raise WorkerError("invalid_audio", f"reference is not valid audio: {error!r}") from error
            built.append(True)
            # the VoiceClonePromptItem list keeps the transcript (ref_ids); a dict would lose it
            return self._model.create_voice_clone_prompt(
                ref_audio=audio, ref_text=transcript, x_vector_only_mode=False
            )

        prompt = self._prompts.get(prompt_key(reference, transcript), build)
        return prompt, not built

    # ---------------------------------------------------------------- comum

    @contextmanager
    def _classified(self, stage: str):
        """Translates library exceptions into domain codes."""
        try:
            yield
        except WorkerError:
            raise
        except GenerationCancelled:
            raise WorkerError("cancelled") from None
        except MemoryError as error:
            raise WorkerError("low_memory", f"{stage}: out of RAM", fatal=True) from error
        except Exception as error:
            detail = f"{stage}: {error!r}"[:500]
            if self._runtime.is_out_of_memory(error):
                raise WorkerError("out_of_memory", detail, fatal=True) from error
            if "probability tensor contains" in str(error):
                raise WorkerError("bad_output", detail) from error  # degenerate sampling: another seed
            log.exception("%s failed", stage)
            raise WorkerError("worker_failed", detail, fatal=True) from error

    def close(self) -> None:
        self._prompts.clear()
        try:
            if self._model is not None:
                if self._guard is not None:
                    self._guard.remove()
                self._model = self._guard = None
                self._runtime.release_memory()
        finally:
            self._lock.release()
