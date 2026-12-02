import threading
import time

import pytest

from voicegui.adapters.fake import FakeProbe, FakeRecorder, FakeTranscriber, FakeTtsEngine
from voicegui.application.wav import read_wav
from voicegui.domain.cancel import CancelToken
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import EngineState, Language, SynthesisRequest


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


def request(tmp_path, text="one two three four", seed=1, name="a.wav"):
    return SynthesisRequest(text, Language.PT, tmp_path / "ref.wav", "ref", seed, tmp_path / name)


def test_engine_writes_audio_whose_duration_follows_the_word_count(tmp_path):
    engine = FakeTtsEngine(chunk_delay_s=0)
    assert engine.state() == EngineState.UNLOADED
    short = engine.synthesize(request(tmp_path), CancelToken())
    long = engine.synthesize(request(tmp_path, "palavra " * 12, name="b.wav"), CancelToken())
    assert engine.state() == EngineState.READY
    assert long.duration_s == pytest.approx(3 * short.duration_s)
    samples, rate = read_wav(tmp_path / "a.wav")
    assert rate == short.sample_rate == 24_000
    assert len(samples) / rate == pytest.approx(short.duration_s, abs=0.01)
    assert abs(samples).max() > 0.1
    engine.close()
    assert engine.state() == EngineState.UNLOADED


def test_engine_is_deterministic_per_seed(tmp_path):
    engine = FakeTtsEngine(chunk_delay_s=0)
    for name, seed in (("a.wav", 1), ("b.wav", 1), ("c.wav", 2)):
        engine.synthesize(request(tmp_path, seed=seed, name=name), CancelToken())
    a, b, c = ((tmp_path / n).read_bytes() for n in ("a.wav", "b.wav", "c.wav"))
    assert a == b != c


def test_engine_counts_cjk_characters(tmp_path):
    engine = FakeTtsEngine(chunk_delay_s=0)
    assert engine.synthesize(request(tmp_path, "天" * 40), CancelToken()).duration_s > 5


def test_engine_honours_cancel_while_waiting(tmp_path):
    engine = FakeTtsEngine(chunk_delay_s=30)
    token = CancelToken()
    threading.Timer(0.05, token.cancel).start()
    started = time.monotonic()
    assert code_of(lambda: engine.synthesize(request(tmp_path), token)) == ErrorCode.CANCELLED
    assert time.monotonic() - started < 5
    assert not (tmp_path / "a.wav").exists() and engine.state() == EngineState.READY
    assert code_of(lambda: engine.load(token)) == ErrorCode.CANCELLED


def test_transcriber(tmp_path):
    engine = FakeTtsEngine(chunk_delay_s=0)
    engine.synthesize(request(tmp_path), CancelToken())
    transcriber = FakeTranscriber()
    assert transcriber.available()
    assert transcriber.transcribe(tmp_path / "a.wav", Language.PT)
    assert code_of(lambda: transcriber.transcribe(tmp_path / "x.wav", Language.PT)) == ErrorCode.INVALID_AUDIO


def test_recorder_cycle(tmp_path):
    now = [100.0]
    recorder = FakeRecorder(clock=lambda: now[0])
    default, *_ = recorder.devices()
    assert default.is_default
    assert code_of(recorder.stop) == ErrorCode.NOT_RECORDING
    assert code_of(lambda: recorder.start("nada", tmp_path / "r.wav")) == ErrorCode.RECORDER_UNAVAILABLE
    recorder.start(default.id, tmp_path / "r.wav")
    assert code_of(lambda: recorder.start(None, tmp_path / "s.wav")) == ErrorCode.ALREADY_RECORDING
    now[0] += 6
    status = recorder.status()
    assert status.recording and status.elapsed_s == 6 and -60 < status.rms_dbfs <= status.peak_dbfs < 0
    samples, rate = read_wav(recorder.stop())
    assert len(samples) / rate == pytest.approx(6, abs=0.01)
    assert not recorder.status().recording


def test_recorder_limits_the_duration_and_pads_short_takes(tmp_path):
    now = [0.0]
    recorder = FakeRecorder(clock=lambda: now[0])
    recorder.start(None, tmp_path / "r.wav")
    now[0] = 500
    assert not recorder.status().recording and recorder.status().elapsed_s == 60
    samples, rate = read_wav(recorder.stop())
    assert len(samples) == 60 * rate
    recorder.start(None, tmp_path / "s.wav")
    samples, rate = read_wav(recorder.stop())
    assert len(samples) == 4 * rate  # a voice can always be created in demo mode
    recorder.start(None, tmp_path / "t.wav")
    recorder.cancel()
    recorder.close()
    assert not (tmp_path / "t.wav").exists()


def test_probe_reports_everything_ok():
    checks = FakeProbe().checks()
    assert {c.id for c in checks} == {"gpu", "voice_model", "worker", "ffmpeg", "microphone", "transcription"}
    assert all(c.ok and c.fix is None for c in checks)
