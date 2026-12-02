import threading
import time

import numpy as np
import pytest

from voicegui.adapters.fake import FakeTtsEngine
from voicegui.application.synthesis import SpeechSynthesizer, SynthesisJobs
from voicegui.application.wav import read_wav
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import JobPhase, JobState, Language

LONG_TEXT = "\n\n".join(f"Paragraph number {n}, with a few words." for n in range(1, 4))


class Engine(FakeTtsEngine):
    """Scripted fake engine: failures per call and a gate to hold a chunk."""

    def __init__(self, failures=(), gate_at=None):
        super().__init__(chunk_delay_s=0)
        self.failures = dict(failures)
        self.requests = []
        self.gate_at = gate_at
        self.reached = threading.Event()
        self.release = threading.Event()
        self.loads = 0

    def load(self, cancel):
        self.loads += 1
        super().load(cancel)

    def synthesize(self, request, cancel):
        call = len(self.requests)
        self.requests.append(request)
        assert request.reference_wav.is_file()
        if call == self.gate_at:
            self.reached.set()
            while not self.release.wait(0.01):
                cancel.raise_if_cancelled()
        failure = self.failures.get(call)
        if failure == "silence":
            result = super().synthesize(request, cancel)
            size = request.output.stat().st_size - 44
            request.output.write_bytes(request.output.read_bytes()[:44] + bytes(size))
            return result
        if failure:
            raise failure
        return super().synthesize(request, cancel)


@pytest.fixture
def make(world):
    created = []

    def build(engine):
        synthesizer = SpeechSynthesizer(engine, world.analyzer, world.generations, world.ids, world.now)
        jobs = SynthesisJobs(world.voices, synthesizer, world.workspace, world.ids, world.now, lambda: 1234)
        created.append(jobs)
        return jobs

    yield build
    for jobs in created:
        jobs.close()


def finish(jobs, job_id, timeout=10):
    deadline = time.monotonic() + timeout
    while not (job := jobs.get(job_id)).finished:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return job


def start(jobs, voice, text=LONG_TEXT, seed=None):
    return jobs.start(voice.id, text, Language.PT, seed)


def test_successful_job(world, make):
    voice = world.add_voice()
    engine = Engine()
    jobs = make(engine)
    job = start(jobs, voice, "  " + LONG_TEXT + "  ")
    assert job.state in (JobState.QUEUED, JobState.RUNNING, JobState.DONE) and job.created_at
    job = finish(jobs, job.id)
    assert job.state == JobState.DONE and job.phase is None and job.error is None
    assert (job.progress.done, job.progress.total) == (3, 3)
    assert len(job.peaks) == 120
    generation = world.generations.get(job.generation_id)
    assert (generation.voice_id, generation.voice_name, generation.seed) == (voice.id, "Ana", 1234)
    assert generation.text == LONG_TEXT and len(generation.peaks) == 400
    samples, rate = read_wav(world.generations.audio_path(generation.id))
    assert rate == 48_000 and len(samples) / rate == pytest.approx(generation.duration_s)
    assert [r.seed for r in engine.requests] == [1234] * 3
    assert [r.reference_text for r in engine.requests] == ["Olá, mundo."] * 3
    assert [r.text for r in engine.requests] == [f"Paragraph number {n}, with a few words." for n in (1, 2, 3)]
    assert world.leftovers() == []


def test_paragraph_pauses_are_in_the_master(world, make):
    jobs = make(Engine())
    job = finish(jobs, start(jobs, world.add_voice()).id)
    samples, rate = read_wav(world.generations.audio_path(job.generation_id))
    quiet = np.abs(samples) < 1e-4
    edges = np.flatnonzero(np.diff(np.concatenate(([False], quiet, [False])).astype(int)))
    long_pauses = [(b - a) / rate for a, b in zip(edges[::2], edges[1::2]) if (b - a) / rate > 0.6]
    assert len(long_pauses) == 2


def test_chosen_seed_is_used(world, make):
    engine = Engine()
    jobs = make(engine)
    job = finish(jobs, start(jobs, world.add_voice(), "Oi.", seed=0).id)
    assert world.generations.get(job.generation_id).seed == 0 == engine.requests[0].seed


def test_phases_and_progress_are_visible(world, make):
    engine = Engine(gate_at=1)
    jobs = make(engine)
    job = start(jobs, world.add_voice())
    assert engine.reached.wait(5)
    running = jobs.get(job.id)
    assert (running.state, running.phase) == (JobState.RUNNING, JobPhase.GENERATING)
    assert (running.progress.done, running.progress.total) == (1, 3)
    assert len(running.peaks) == 40 and all(0 <= p <= 1 for p in running.peaks)
    engine.release.set()
    assert finish(jobs, job.id).peaks[:40] == running.peaks


def test_loading_phase_comes_first(world, make):
    gate = threading.Event()
    seen = []

    class Slow(Engine):
        def load(self, cancel):
            seen.append(jobs.get(job_id[0]))
            gate.set()
            super().load(cancel)

    jobs = make(Slow())
    job_id = [f"{3:032x}"]  # source=1, voice=2, job=3
    job = start(jobs, world.add_voice(), "Oi.")
    assert job.id == job_id[0]
    assert gate.wait(5)
    assert (seen[0].state, seen[0].phase) == (JobState.RUNNING, JobPhase.LOADING_MODEL)


def test_only_one_job_at_a_time(world, make, code_of):
    voice = world.add_voice()
    engine = Engine(gate_at=0)
    jobs = make(engine)
    first = start(jobs, voice)
    assert engine.reached.wait(5)
    assert code_of(lambda: start(jobs, voice)) == ErrorCode.ENGINE_BUSY
    engine.release.set()
    finish(jobs, first.id)
    assert finish(jobs, start(jobs, voice, "Oi.").id).state == JobState.DONE


def test_concurrent_starts_accept_exactly_one(world, make):
    voice = world.add_voice()
    engine = Engine(gate_at=0)
    jobs = make(engine)
    outcomes = []

    def attempt():
        try:
            outcomes.append(start(jobs, voice).id)
        except DomainError as error:
            outcomes.append(error.code)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes.count(ErrorCode.ENGINE_BUSY) == 7
    engine.release.set()


def test_cancel_leaves_no_generation(world, make):
    engine = Engine(gate_at=1)
    jobs = make(engine)
    job = start(jobs, world.add_voice())
    assert engine.reached.wait(5)
    cancelled = jobs.cancel(job.id)
    assert cancelled.state == JobState.CANCELLED and cancelled.generation_id is None
    assert cancelled.error is None and cancelled.phase is None
    assert world.generations.list() == [] and world.leftovers() == []
    assert jobs.cancel(job.id).state == JobState.CANCELLED


def test_engine_error_after_cancel_still_counts_as_cancelled(world, make):
    class Dying(Engine):
        def synthesize(self, request, cancel):
            self.reached.set()
            cancel.wait(5)
            raise DomainError(ErrorCode.WORKER_FAILED)

    engine = Dying()
    jobs = make(engine)
    job = start(jobs, world.add_voice())
    assert engine.reached.wait(5)
    assert jobs.cancel(job.id).state == JobState.CANCELLED


@pytest.mark.parametrize("failure", [DomainError(ErrorCode.BAD_OUTPUT), "silence"])
def test_bad_output_is_retried_once_with_the_next_seed(world, make, failure):
    engine = Engine({1: failure})
    jobs = make(engine)
    job = finish(jobs, start(jobs, world.add_voice(), seed=2**31 - 1).id)
    assert job.state == JobState.DONE
    assert [r.seed for r in engine.requests] == [2**31 - 1, 2**31 - 1, 0, 2**31 - 1]
    assert engine.requests[1].text == engine.requests[2].text
    assert world.generations.get(job.generation_id).seed == 2**31 - 1


@pytest.mark.parametrize(
    ("failures", "code", "calls"),
    [
        ({1: DomainError(ErrorCode.BAD_OUTPUT), 2: DomainError(ErrorCode.BAD_OUTPUT)}, ErrorCode.BAD_OUTPUT, 3),
        ({1: DomainError(ErrorCode.OUT_OF_MEMORY)}, ErrorCode.OUT_OF_MEMORY, 2),
        ({2: RuntimeError("internal secret")}, ErrorCode.INTERNAL, 3),
    ],
)
def test_failures_leave_no_partial_generation(world, make, failures, code, calls):
    engine = Engine(failures)
    jobs = make(engine)
    job = finish(jobs, start(jobs, world.add_voice()).id)
    assert job.state == JobState.FAILED and job.error.code == code and job.generation_id is None
    assert "secret" not in job.error.message
    assert len(engine.requests) == calls
    assert world.generations.list() == [] and world.leftovers() == []
    assert finish(jobs, start(jobs, world.add_voice(), "Oi.").id).state == JobState.DONE


@pytest.mark.parametrize(
    ("text", "code"),
    [(" ", ErrorCode.EMPTY_TEXT), ("?!... —", ErrorCode.EMPTY_TEXT), ("a" * 10_001, ErrorCode.TEXT_TOO_LONG)],
)
def test_text_is_validated_before_starting(world, make, code_of, text, code):
    voice = world.add_voice()
    jobs = make(Engine())
    assert code_of(lambda: start(jobs, voice, text)) == code
    assert world.leftovers() == []


def test_unknown_voice_and_job(make, code_of):
    jobs = make(Engine())
    assert code_of(lambda: jobs.start("f" * 32, "Oi.", Language.PT, None)) == ErrorCode.VOICE_NOT_FOUND
    assert code_of(lambda: jobs.get("x")) == ErrorCode.JOB_NOT_FOUND
    assert code_of(lambda: jobs.cancel("x")) == ErrorCode.JOB_NOT_FOUND


def test_deleting_the_voice_during_a_job_does_not_break_it(world, make):
    voice = world.add_voice()
    engine = Engine(gate_at=0)
    jobs = make(engine)
    job = start(jobs, voice)
    assert engine.reached.wait(5)
    world.voices.delete(voice.id)
    engine.release.set()
    assert finish(jobs, job.id).state == JobState.DONE


def test_close_cancels_the_running_job_and_refuses_new_ones(world, make, code_of):
    voice = world.add_voice()
    engine = Engine(gate_at=0)
    jobs = make(engine)
    job = start(jobs, voice)
    assert engine.reached.wait(5)
    jobs.close()
    assert jobs.get(job.id).state == JobState.CANCELLED
    assert code_of(lambda: start(jobs, voice)) == ErrorCode.ENGINE_BUSY
