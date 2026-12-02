import numpy as np
import pytest

from voicegui.application.segment import suggest_segment

SR = 48_000


def check(segment, duration):
    assert 3 - 1e-6 <= segment.end_s - segment.start_s <= 12.01
    assert 0 <= segment.start_s and segment.end_s <= duration + 1e-9


def test_starts_at_the_first_speech(signal_parts):
    x = signal_parts(("pause", 2.0), ("speech", 20.0))
    s = suggest_segment(x, SR)
    assert s.start_s == pytest.approx(1.85, abs=0.05)
    assert s.duration_s == pytest.approx(12, abs=0.05)
    check(s, 22)


def test_prefers_to_end_in_the_last_pause_before_the_limit(signal_parts):
    x = signal_parts(
        ("speech", 4.0), ("pause", 0.5), ("speech", 5.0), ("pause", 0.6), ("speech", 8.0)
    )
    s = suggest_segment(x, SR)
    assert s.start_s == 0
    assert s.end_s == pytest.approx(9.7, abs=0.1)


def test_ignores_a_pause_that_would_leave_the_segment_too_short(signal_parts):
    x = signal_parts(("speech", 3.5), ("pause", 0.5), ("speech", 20.0))
    assert suggest_segment(x, SR).duration_s == pytest.approx(12, abs=0.05)


def test_stops_where_the_speech_ends(signal_parts):
    x = signal_parts(("speech", 4.0), ("pause", 30.0))
    s = suggest_segment(x, SR)
    assert s.end_s == pytest.approx(4.2, abs=0.1)


def test_short_audio_is_used_whole_even_with_internal_pauses(signal_parts):
    x = signal_parts(("speech", 5.0), ("pause", 0.5), ("speech", 3.0))
    s = suggest_segment(x, SR)
    assert (s.start_s, s.end_s) == (0, pytest.approx(8.5, abs=0.01))


def test_speech_only_at_the_end_still_gives_three_seconds(signal_parts):
    x = signal_parts(("pause", 9.0), ("speech", 1.0))
    s = suggest_segment(x, SR)
    check(s, 10)
    assert s.end_s == pytest.approx(10, abs=0.01)


def test_very_short_speech_is_padded_to_three_seconds(signal_parts):
    x = signal_parts(("pause", 1.0), ("speech", 0.5), ("pause", 10.0))
    check(suggest_segment(x, SR), 11.5)


def test_exactly_three_seconds():
    x = np.full(3 * SR, 0.2, np.float32)
    s = suggest_segment(x, SR)
    assert (s.start_s, s.end_s) == (0, 3)


def test_silent_audio_falls_back_to_the_beginning():
    s = suggest_segment(np.zeros(60 * SR, np.float32), SR)
    assert (s.start_s, s.end_s) == (0, 12)


def test_background_noise_does_not_count_as_speech(signal_parts):
    x = signal_parts(("pause", 3.0), ("speech", 6.0), ("pause", 8.0))
    noise = np.random.default_rng(1).normal(0, 0.003, len(x)).astype(np.float32)
    s = suggest_segment(x + noise, SR)
    assert s.start_s == pytest.approx(2.85, abs=0.1)
    assert s.end_s == pytest.approx(9.2, abs=0.15)
