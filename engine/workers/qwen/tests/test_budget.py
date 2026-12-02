import numpy as np
import pytest

from qwen_worker.budget import (
    FRAME_RATE,
    TOKEN_CAP,
    max_duration_s,
    max_new_tokens,
    min_duration_s,
    plausibility_problem,
    speech_units,
)

SR = 24_000


def tone(seconds: float, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return (amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_units_count_characters_with_collapsed_whitespace():
    assert speech_units("  Olá,   mundo!  ") == len("Olá, mundo!")


def test_digits_and_symbols_weigh_more_because_they_are_read_in_full():
    assert speech_units("2026") >= 20
    assert speech_units("5%") > speech_units("ab")


def test_cjk_characters_weigh_more_than_latin_ones():
    assert speech_units("你好世界") == 3 * speech_units("abcd")


def test_token_budget_grows_with_the_text():
    short, medium, long = (max_new_tokens("a" * n) for n in (10, 80, 250))
    assert short < medium < long <= TOKEN_CAP


def test_token_budget_is_capped_at_900():
    assert TOKEN_CAP == 900
    assert max_new_tokens("palavra " * 1000) == 900


def test_short_text_still_has_room_to_breathe():
    assert max_new_tokens("Oi.") >= 5 * FRAME_RATE


def test_budget_covers_the_longest_plausible_duration():
    text = "An ordinary sentence, of medium length, for the test."
    assert max_new_tokens(text) / FRAME_RATE >= max_duration_s(text)


@pytest.mark.parametrize(
    "text, seconds",
    [
        # real measurements of the reference (see ../MEASURE.md)
        ("Bom dia, pessoal.", 1.9),
        ("a" * 120, 7.4),
        ("a" * 200, 13.0),
        ("a" * 200, 25.0),
    ],
)
def test_normal_speech_is_plausible(text, seconds):
    assert plausibility_problem(tone(seconds), SR, text) is None


def test_too_short_audio_is_implausible():
    assert "too short" in plausibility_problem(tone(1.0), SR, "a" * 200)


def test_too_long_audio_is_implausible():
    text = "Bom dia."
    assert "too long" in plausibility_problem(tone(max_duration_s(text) + 1), SR, text)


def test_empty_audio_is_implausible():
    assert plausibility_problem(np.zeros(0, np.float32), SR, "Oi.") is not None


def test_digital_silence_is_implausible():
    assert "silence" in plausibility_problem(np.zeros(SR * 3, np.float32), SR, "Just some sentence.")


def test_near_silence_is_implausible():
    assert "silence" in plausibility_problem(tone(3.0, 0.002), SR, "Just some sentence.")


def test_mostly_silent_audio_with_a_click_is_implausible():
    audio = np.zeros(SR * 5, np.float32)
    audio[100:600] = 0.8
    assert "silence" in plausibility_problem(audio, SR, "Just some sentence, with several words.")


def test_non_finite_samples_are_implausible():
    audio = tone(2.0)
    audio[10] = np.nan
    assert plausibility_problem(audio, SR, "Oi, tudo bem?") is not None


def test_minimum_duration_has_a_floor():
    assert min_duration_s("a") > 0
