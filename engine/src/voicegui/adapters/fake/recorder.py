"""Demo recorder: follows the clock and delivers synthetic audio."""

import math
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ...application.wav import write_wav
from ...domain.errors import DomainError, ErrorCode
from ...domain.models import MASTER_SAMPLE_RATE, MAX_RECORDING_S, InputDevice, RecordingStatus
from .sound import WORD_S, speech_like

DEVICES = (
    InputDevice("fake-mic", "Demo microphone", True),
    InputDevice("fake-usb", "Demo USB microphone", False),
)


class FakeRecorder:
    def __init__(
        self,
        min_seconds: float = 4.0,
        max_seconds: float = MAX_RECORDING_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._min_seconds = min_seconds
        self._max_seconds = max_seconds
        self._clock = clock
        self._take: tuple[float, Path] | None = None  # (start, destination)

    def devices(self) -> list[InputDevice]:
        return list(DEVICES)

    def _elapsed(self, started: float) -> float:
        return min(self._clock() - started, self._max_seconds)

    def start(self, device_id: str | None, output: Path) -> None:
        if self.status().recording:
            raise DomainError(ErrorCode.ALREADY_RECORDING)
        if device_id is not None and device_id not in {d.id for d in DEVICES}:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, "error.microphone_unavailable")
        self._take = (self._clock(), output)

    def status(self) -> RecordingStatus:
        take = self._take
        if take is None:
            return RecordingStatus(False, max_seconds=self._max_seconds)
        elapsed = self._elapsed(take[0])
        if elapsed >= self._max_seconds:
            return RecordingStatus(False, elapsed, self._max_seconds)
        rms = -20 + 6 * math.sin(elapsed * 5)
        return RecordingStatus(True, elapsed, self._max_seconds, rms, rms + 8)

    def stop(self) -> Path:
        take, self._take = self._take, None
        if take is None:
            raise DomainError(ErrorCode.NOT_RECORDING)
        started, output = take
        length = int(round(max(self._elapsed(started), self._min_seconds) * MASTER_SAMPLE_RATE))
        words = math.ceil(length / MASTER_SAMPLE_RATE / WORD_S)
        samples = speech_like(words, MASTER_SAMPLE_RATE, "recording")
        write_wav(output, np.resize(samples, length), MASTER_SAMPLE_RATE)
        return output

    def cancel(self) -> None:
        self._take = None

    def close(self) -> None:
        self.cancel()
