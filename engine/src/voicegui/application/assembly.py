"""Speech assembly: processing each generated chunk and joining them with pauses. numpy/scipy only."""

from collections.abc import Sequence
from math import gcd

import numpy as np
from scipy import signal

from ..domain.errors import DomainError, ErrorCode
from ..domain.models import MASTER_SAMPLE_RATE

LEAD_S = 0.1
TAIL_S = 0.2
FADE_S = 0.008
_SILENT_PEAK = 1e-4


def resample(x: np.ndarray, rate: int, target: int = MASTER_SAMPLE_RATE) -> np.ndarray:
    if rate == target:
        return np.asarray(x, np.float32)
    divisor = gcd(rate, target)
    return signal.resample_poly(x, target // divisor, rate // divisor).astype(np.float32)


def trim_silence(x: np.ndarray, rate: int, threshold_db: float = -42.0, pad_s: float = 0.04) -> np.ndarray:
    """Trims silence at both ends (threshold relative to the peak), leaving a small margin."""
    peak = np.abs(x).max(initial=0.0)
    if peak <= 0:
        return x
    loud = np.nonzero(np.abs(x) > peak * 10 ** (threshold_db / 20))[0]
    pad = int(pad_s * rate)
    return x[max(0, loud[0] - pad) : min(len(x), loud[-1] + 1 + pad)]


def normalise(x: np.ndarray, target_db: float = -21.0, peak: float = 0.95) -> np.ndarray:
    """Brings the RMS of the active parts to `target_db`, without letting the peak exceed `peak`."""
    top = np.abs(x).max(initial=0.0)
    if top <= 0:
        return x
    active = x[np.abs(x) > top * 0.03].astype(np.float64)
    gain = 10 ** (target_db / 20) / (np.sqrt(np.mean(active**2)) + 1e-12)
    return (x * min(gain, peak / top)).astype(np.float32)


def fade(x: np.ndarray, rate: int, seconds: float = FADE_S) -> np.ndarray:
    """Short ramps at both ends, to avoid clicks. Returns a copy."""
    out = np.array(x, np.float32)
    n = min(int(seconds * rate), len(out) // 2)
    if n:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        out[:n] *= ramp
        out[-n:] *= ramp[::-1]
    return out


def prepare_chunk(x: np.ndarray, rate: int) -> np.ndarray:
    """Engine output -> finished chunk at the master rate. Empty or silent audio is BAD_OUTPUT."""
    if rate <= 0 or not len(x) or not np.isfinite(x).all() or np.abs(x).max() < _SILENT_PEAK:
        raise DomainError(ErrorCode.BAD_OUTPUT)
    trimmed = trim_silence(resample(x, rate), MASTER_SAMPLE_RATE)
    return fade(normalise(trimmed), MASTER_SAMPLE_RATE)


def _silence(seconds: float) -> np.ndarray:
    return np.zeros(int(round(seconds * MASTER_SAMPLE_RATE)), np.float32)


def assemble(chunks: Sequence[tuple[np.ndarray, float]]) -> np.ndarray:
    """(chunk at the master rate, pause after it) -> complete speech."""
    parts = [_silence(LEAD_S)]
    for samples, pause_s in chunks:
        parts += [samples, _silence(pause_s)]
    parts.append(_silence(TAIL_S))
    return np.concatenate(parts)
