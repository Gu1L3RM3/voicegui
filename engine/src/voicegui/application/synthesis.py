"""Generate speech: the pipeline (chunk by chunk) and the one-job-at-a-time background queue."""

import logging
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from ..domain.cancel import CancelToken
from ..domain.errors import DomainError, ErrorCode
from ..domain.models import (
    MASTER_SAMPLE_RATE,
    PEAK_BUCKETS,
    PEAK_BUCKETS_PER_CHUNK,
    ErrorInfo,
    Generation,
    Job,
    JobPhase,
    JobProgress,
    JobState,
    Language,
    SynthesisRequest,
    Voice,
    validate_text,
)
from ..ports import GenerationRepository, TtsEngine, VoiceRepository, WaveformAnalyzer
from .assembly import assemble, prepare_chunk
from .chunking import Chunk, chunk_text
from .wav import read_wav, write_wav
from .workspace import Workspace

log = logging.getLogger(__name__)

_SEEDS = 2**31
_MAX_JOBS_KEPT = 100
_CANCEL_WAIT_S = 2.0
_CLOSE_WAIT_S = 10.0

Report = Callable[..., None]  # receives the Job fields that changed


@dataclass(frozen=True)
class SpeechPlan:
    voice: Voice
    reference_wav: Path
    text: str
    chunks: tuple[Chunk, ...]
    language: Language
    seed: int


class SpeechSynthesizer:
    """Generates the chunks, assembles the speech and stores the Generation. Nothing is stored if anything fails."""

    def __init__(
        self,
        engine: TtsEngine,
        analyzer: WaveformAnalyzer,
        generations: GenerationRepository,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._engine = engine
        self._analyzer = analyzer
        self._generations = generations
        self._new_id = new_id
        self._clock = clock

    def run(self, plan: SpeechPlan, workdir: Path, cancel: CancelToken, report: Report) -> Generation:
        total = len(plan.chunks)
        report(state=JobState.RUNNING, phase=JobPhase.LOADING_MODEL, progress=JobProgress(0, total))
        self._engine.load(cancel)
        report(phase=JobPhase.GENERATING)
        parts: list[tuple[np.ndarray, float]] = []
        peaks: tuple[float, ...] = ()
        for index, chunk in enumerate(plan.chunks):
            samples = self._chunk(plan, chunk, workdir / f"chunk-{index}.wav", cancel)
            preview = workdir / f"ready-{index}.wav"
            write_wav(preview, samples, MASTER_SAMPLE_RATE)
            peaks += self._analyzer.peaks(preview, PEAK_BUCKETS_PER_CHUNK)
            parts.append((samples, chunk.pause_after_s))
            report(progress=JobProgress(index + 1, total), peaks=peaks)
        cancel.raise_if_cancelled()
        report(phase=JobPhase.ASSEMBLING)
        return self._store(plan, assemble(parts), workdir / "speech.wav", cancel)

    def _chunk(self, plan: SpeechPlan, chunk: Chunk, output: Path, cancel: CancelToken) -> np.ndarray:
        """One finished chunk. Broken audio gets a single retry, with the next seed."""
        try:
            return self._attempt(plan, chunk, plan.seed, output, cancel)
        except DomainError as error:
            if error.code != ErrorCode.BAD_OUTPUT:
                raise
            log.warning("broken chunk; trying another seed (%s)", error.detail)
        return self._attempt(plan, chunk, (plan.seed + 1) % _SEEDS, output, cancel)

    def _attempt(
        self, plan: SpeechPlan, chunk: Chunk, seed: int, output: Path, cancel: CancelToken
    ) -> np.ndarray:
        cancel.raise_if_cancelled()
        request = SynthesisRequest(
            chunk.text, plan.language, plan.reference_wav, plan.voice.transcript, seed, output
        )
        self._engine.synthesize(request, cancel)
        cancel.raise_if_cancelled()
        try:
            samples, rate = read_wav(output)
        except (OSError, ValueError) as error:
            raise DomainError(ErrorCode.BAD_OUTPUT, detail=str(error)) from error
        return prepare_chunk(samples, rate)

    def _store(self, plan: SpeechPlan, speech: np.ndarray, wav: Path, cancel: CancelToken) -> Generation:
        write_wav(wav, speech, MASTER_SAMPLE_RATE)
        generation = Generation(
            id=self._new_id(),
            voice_id=plan.voice.id,
            voice_name=plan.voice.name,
            text=plan.text,
            language=plan.language,
            seed=plan.seed,
            duration_s=len(speech) / MASTER_SAMPLE_RATE,
            created_at=self._clock(),
            peaks=self._analyzer.peaks(wav, PEAK_BUCKETS),
        )
        cancel.raise_if_cancelled()  # last chance: after this the speech exists
        self._generations.add(generation, wav)
        return generation


@dataclass
class _Running:
    job: Job
    cancel: CancelToken
    thread: threading.Thread | None = None


class SynthesisJobs:
    """One job at a time, in its own thread. The state lives in memory only."""

    def __init__(
        self,
        voices: VoiceRepository,
        synthesizer: SpeechSynthesizer,
        workspace: Workspace,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
        pick_seed: Callable[[], int],
    ) -> None:
        self._voices = voices
        self._synthesizer = synthesizer
        self._workspace = workspace
        self._new_id = new_id
        self._clock = clock
        self._pick_seed = pick_seed
        self._jobs: dict[str, _Running] = {}
        self._lock = threading.Lock()
        self._closed = False

    def start(self, voice_id: str, text: str, language: Language, seed: int | None) -> Job:
        text = validate_text(text)
        chunks = tuple(chunk_text(text))
        if not chunks:
            raise DomainError(ErrorCode.EMPTY_TEXT)
        voice = self._voices.get(voice_id)
        with self._lock:
            if self._closed or any(not r.job.finished for r in self._jobs.values()):
                raise DomainError(ErrorCode.ENGINE_BUSY)
            workdir = self._workspace.new_scratch()
            try:
                # copy of the reference: the voice may be deleted during generation
                reference = Path(shutil.copy(self._voices.reference_path(voice_id), workdir / "ref.wav"))
                plan = SpeechPlan(
                    voice, reference, text, chunks, language, self._pick_seed() if seed is None else seed
                )
                job = Job(
                    self._new_id(), JobState.QUEUED, self._clock(), progress=JobProgress(0, len(chunks))
                )
                running = _Running(job, CancelToken())
                running.thread = threading.Thread(
                    target=self._work, args=(running, plan, workdir), name="synthesis", daemon=True
                )
                self._jobs[job.id] = running
                self._forget_old_jobs()
                running.thread.start()
            except BaseException:
                self._workspace.discard(workdir)
                raise
            return job

    def get(self, job_id: str) -> Job:
        return self._find(job_id).job

    def cancel(self, job_id: str) -> Job:
        """Requests cancellation and waits a little, so the response is already up to date."""
        running = self._find(job_id)
        if not running.job.finished:
            running.cancel.cancel()
            running.thread.join(_CANCEL_WAIT_S)
        return running.job

    def close(self) -> None:
        with self._lock:
            self._closed = True
            pending = [r for r in self._jobs.values() if not r.job.finished]
        for running in pending:
            running.cancel.cancel()
        for running in pending:
            running.thread.join(_CLOSE_WAIT_S)

    def _find(self, job_id: str) -> _Running:
        running = self._jobs.get(job_id)
        if running is None:
            raise DomainError(ErrorCode.JOB_NOT_FOUND)
        return running

    def _forget_old_jobs(self) -> None:
        for job_id in list(self._jobs)[:-_MAX_JOBS_KEPT]:
            del self._jobs[job_id]

    def _work(self, running: _Running, plan: SpeechPlan, workdir: Path) -> None:
        def report(**changes: Any) -> None:
            running.job = replace(running.job, **changes)  # atomic snapshot swap

        try:
            generation = self._synthesizer.run(plan, workdir, running.cancel, report)
            outcome = dict(state=JobState.DONE, generation_id=generation.id)
        except Exception as error:
            outcome = self._failure(error, running.cancel)
        self._workspace.discard(workdir)
        report(phase=None, **outcome)

    def _failure(self, error: Exception, cancel: CancelToken) -> dict[str, Any]:
        domain = error if isinstance(error, DomainError) else None
        if cancel.cancelled or (domain and domain.code == ErrorCode.CANCELLED):
            return dict(state=JobState.CANCELLED)
        if domain is None:
            log.error("unexpected generation failure", exc_info=error)
            domain = DomainError(ErrorCode.INTERNAL)
        else:
            log.error("generation failed: %s", domain)
        return dict(state=JobState.FAILED, error=ErrorInfo(domain.code, domain.message_key))
