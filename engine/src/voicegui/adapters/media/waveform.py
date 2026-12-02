"""Peaks for drawing the waveform."""

from pathlib import Path

import numpy as np

from ...application.wav import read_wav
from ...domain.errors import DomainError, ErrorCode


class WavPeakAnalyzer:
    def peaks(self, wav: Path, buckets: int) -> tuple[float, ...]:
        """Largest amplitude of each slice, relative to the file's largest (0 to 1)."""
        try:
            samples, _ = read_wav(wav)
        except (OSError, ValueError) as error:
            raise DomainError(ErrorCode.INVALID_AUDIO, detail=str(error)) from error
        levels = np.abs(samples)
        top = float(levels.max(initial=0.0))
        if top < 1e-4:
            return (0.0,) * buckets
        slices = np.array_split(levels, buckets)
        return tuple(round(float(s.max(initial=0.0)) / top, 4) for s in slices)
