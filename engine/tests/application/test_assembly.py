import numpy as np
import pytest

from voicegui.application.assembly import (
    LEAD_S,
    TAIL_S,
    assemble,
    fade,
    normalise,
    prepare_chunk,
    resample,
    trim_silence,
)
from voicegui.domain.errors import DomainError, ErrorCode

SR = 48_000


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x.astype(float) ** 2)))


def test_resample_changes_length_proportionally():
    x = np.ones(24_000, np.float32)
    assert len(resample(x, 24_000, SR)) == SR
    assert resample(x, SR, SR) is not None and len(resample(x, SR, SR)) == 24_000


def test_trim_silence_keeps_a_small_pad(signal_parts):
    x = signal_parts(("pause", 1.0), ("speech", 0.5), ("pause", 1.0))
    y = trim_silence(x, SR)
    assert len(y) / SR == pytest.approx(0.58, abs=0.01)


def test_trim_and_normalise_accept_empty_and_silent_audio():
    for x in (np.zeros(0, np.float32), np.zeros(100, np.float32)):
        assert len(trim_silence(x, SR)) == len(x)
        assert np.array_equal(normalise(x), x)


def test_normalise_reaches_the_target_loudness(signal_parts):
    quiet = signal_parts(("speech", 1.0)) * 0.05
    assert rms_db(normalise(quiet)) == pytest.approx(-21, abs=0.3)


def test_normalise_never_exceeds_the_peak():
    x = np.zeros(1000, np.float32)
    x[10] = 0.01
    assert np.abs(normalise(x)).max() <= 0.95 + 1e-6


def test_fade_starts_and_ends_at_zero_without_changing_the_input():
    x = np.ones(SR, np.float32)
    y = fade(x, SR)
    assert y[0] == 0 and y[-1] == 0 and y[SR // 2] == 1
    assert x[0] == 1
    assert len(fade(np.ones(3, np.float32), SR)) == 3


def test_prepare_chunk_resamples_trims_and_normalises(signal_parts):
    raw = signal_parts(("pause", 0.5), ("speech", 1.0), ("pause", 0.5), sr=24_000) * 0.2
    y = prepare_chunk(raw, 24_000)
    assert len(y) / SR == pytest.approx(1.08, abs=0.02)
    assert rms_db(y) == pytest.approx(-21, abs=0.5)
    assert y[0] == 0


@pytest.mark.parametrize(
    "bad", [np.zeros(0, np.float32), np.zeros(5000, np.float32), np.full(5000, np.nan, np.float32)]
)
def test_prepare_chunk_rejects_bad_engine_output(bad):
    with pytest.raises(DomainError) as caught:
        prepare_chunk(bad, 24_000)
    assert caught.value.code == ErrorCode.BAD_OUTPUT


def test_assemble_inserts_lead_pauses_and_tail():
    a, b = np.full(SR, 0.5, np.float32), np.full(SR // 2, 0.25, np.float32)
    out = assemble([(a, 0.7), (b, 0.0)])
    lead, gap, tail = (int(round(s * SR)) for s in (LEAD_S, 0.7, TAIL_S))
    assert len(out) == lead + len(a) + gap + len(b) + tail
    assert not out[:lead].any() and not out[-tail:].any()
    assert np.all(out[lead : lead + SR] == 0.5)
    assert not out[lead + SR : lead + SR + gap].any()
    assert np.all(out[lead + SR + gap : -tail] == 0.25)
