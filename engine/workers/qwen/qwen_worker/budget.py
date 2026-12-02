"""Token budget per chunk and plausibility check of the generated audio. numpy only."""

import math
import re

import numpy as np

FRAME_RATE = 12.5  # codec frames per second of the 12 Hz tokenizer (24 kHz / 1920 samples)
TOKEN_CAP = 900  # 72 s; the library default (8192) would let a lost model run for minutes

SLOWEST_UNITS_PER_S = 6.0  # normal speech is around 14 characters per second
FASTEST_UNITS_PER_S = 30.0
DURATION_SLACK_S = 5.0  # pauses, hesitations and the "tail" of very short texts
MIN_DURATION_FLOOR_S = 0.25

SILENCE_RMS = 10 ** (-45 / 20)
SILENCE_PEAK = 0.02
MIN_ACTIVE_RATIO = 0.15
MIN_ACTIVE_FLOOR_S = 0.1
_FRAME_S = 0.02

_CJK = re.compile("[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")
_SPELLED_SYMBOLS = frozenset("%$€£¥@&+=°")


def speech_units(text: str) -> int:
    """The "spoken" length of the text, in equivalent Latin characters."""
    units = 0
    for char in " ".join(text.split()):
        if char.isdigit():
            units += 6  # "2026" is read as "two thousand twenty-six"
        elif char in _SPELLED_SYMBOLS:
            units += 5
        elif _CJK.match(char):
            units += 3
        else:
            units += 1
    return units


def min_duration_s(text: str) -> float:
    return max(MIN_DURATION_FLOOR_S, speech_units(text) / FASTEST_UNITS_PER_S)


def max_duration_s(text: str) -> float:
    return DURATION_SLACK_S + speech_units(text) / SLOWEST_UNITS_PER_S


def max_new_tokens(text: str) -> int:
    return min(TOKEN_CAP, math.ceil(max_duration_s(text) * FRAME_RATE) + 1)


def plausibility_problem(audio: np.ndarray, sample_rate: int, text: str) -> str | None:
    """Why the audio cannot be a reading of the text, or None if it looks fine."""
    if audio.size == 0:
        return "empty audio"
    if not np.isfinite(audio).all():
        return "invalid samples (NaN or infinity)"
    duration = audio.size / sample_rate
    if duration < min_duration_s(text):
        return f"audio too short for the text ({duration:.2f} s)"
    if duration > max_duration_s(text):
        return f"audio too long for the text ({duration:.2f} s)"
    frame = max(1, int(sample_rate * _FRAME_S))
    usable = audio[: audio.size // frame * frame].reshape(-1, frame).astype(np.float64)
    active = np.sqrt(np.mean(usable**2, axis=1)) > SILENCE_RMS
    active_s = float(active.sum()) * _FRAME_S
    if (
        float(np.max(np.abs(audio))) < SILENCE_PEAK
        or active_s < max(MIN_ACTIVE_FLOOR_S, 0.4 * min_duration_s(text))
        or active_s / duration < MIN_ACTIVE_RATIO
    ):
        return f"silence or near silence ({active_s:.2f} s of sound in {duration:.2f} s)"
    return None
