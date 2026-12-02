"""Suggests the reference segment: starts at the first speech and prefers ending at a pause."""

import math

import numpy as np

from ..domain.models import MIN_REFERENCE_S, SUGGESTED_REFERENCE_S, Segment

_FRAME_S = 0.02
_MIN_PAUSE_S = 0.25
_LEAD_PAD_S = 0.15
_TAIL_PAD_S = 0.2
_PREFERRED_MIN_S = 5.0  # a pause before this only counts if the speech ended there
_SPEECH_FRAMES = 3  # ignores isolated clicks


def _speech_frames(x: np.ndarray, rate: int) -> np.ndarray:
    size = int(rate * _FRAME_S)
    count = len(x) // size
    frames = x[: count * size].reshape(count, size).astype(np.float64)
    level = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-12)
    loud, floor = np.percentile(level, 95), np.percentile(level, 10)
    if loud <= -55:
        return np.zeros(count, bool)
    threshold = max(loud - 30, min(floor + 10, loud - 12), -55)
    return level > threshold


def _runs(mask: np.ndarray, minimum: int) -> list[tuple[int, int]]:
    """Intervals [start, end) of true frames with at least `minimum` frames."""
    edges = np.flatnonzero(np.diff(np.concatenate(([False], mask, [False])).astype(np.int8)))
    return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= minimum]


def _end(start: float, duration: float, speech: np.ndarray) -> float:
    limit = min(start + SUGGESTED_REFERENCE_S, duration)
    spoken = _runs(speech, _SPEECH_FRAMES)
    if duration <= start + SUGGESTED_REFERENCE_S:
        # fits whole: only drops the trailing silence
        return min(duration, spoken[-1][1] * _FRAME_S + _TAIL_PAD_S) if spoken else duration
    pauses = [
        a * _FRAME_S + min(_TAIL_PAD_S, (b - a) * _FRAME_S / 2)
        for a, b in _runs(~speech, math.ceil(_MIN_PAUSE_S / _FRAME_S))
    ]
    usable = [p for p in pauses if start + MIN_REFERENCE_S <= p <= limit]
    if not usable:
        # the speech may have ended before the 3 s minimum
        more = any(b * _FRAME_S > start + MIN_REFERENCE_S and a * _FRAME_S < limit for a, b in spoken)
        return limit if more or not spoken else start + MIN_REFERENCE_S
    best = usable[-1]
    speech_after = any(a * _FRAME_S >= best and a * _FRAME_S < limit for a, _ in spoken)
    return limit if best - start < _PREFERRED_MIN_S and speech_after else best


def suggest_segment(samples: np.ndarray, rate: int) -> Segment:
    """`samples` with at least MIN_REFERENCE_S seconds."""
    duration = math.floor(len(samples) / rate * 1000) / 1000
    speech = _speech_frames(samples, rate)
    spoken = _runs(speech, _SPEECH_FRAMES)
    start = max(0.0, spoken[0][0] * _FRAME_S - _LEAD_PAD_S) if spoken else 0.0
    start = max(0.0, min(start, duration - MIN_REFERENCE_S))
    start = math.floor(start * 1000) / 1000
    end = _end(start, duration, speech) if spoken else min(duration, SUGGESTED_REFERENCE_S)
    end = round(min(duration, max(end, start + MIN_REFERENCE_S)), 3)
    return Segment(round(max(0.0, min(start, end - MIN_REFERENCE_S)), 3), end)
