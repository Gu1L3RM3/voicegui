"""Demo voice engine: deterministic, no GPU, with a delay so progress shows up."""

import re

from ...application.wav import write_wav
from ...domain.cancel import CancelToken
from ...domain.models import EngineState, SynthesisRequest, SynthesisResult
from .sound import speech_like

SAMPLE_RATE = 24_000
_WORD = re.compile(r"[぀-ヿ㐀-鿿]{1,2}|[^\s぀-ヿ㐀-鿿]+")


class FakeTtsEngine:
    def __init__(self, chunk_delay_s: float = 0.4) -> None:
        self._delay_s = chunk_delay_s
        self._state = EngineState.UNLOADED

    def state(self) -> EngineState:
        return self._state

    def load(self, cancel: CancelToken) -> None:
        cancel.raise_if_cancelled()
        if self._state == EngineState.UNLOADED:
            self._state = EngineState.READY

    def synthesize(self, request: SynthesisRequest, cancel: CancelToken) -> SynthesisResult:
        self.load(cancel)
        self._state = EngineState.BUSY
        try:
            cancel.wait(self._delay_s)
            cancel.raise_if_cancelled()
            words = max(1, len(_WORD.findall(request.text)))
            samples = speech_like(words, SAMPLE_RATE, f"{request.seed}:{request.text}")
            write_wav(request.output, samples, SAMPLE_RATE)
        finally:
            self._state = EngineState.READY
        return SynthesisResult(SAMPLE_RATE, len(samples) / SAMPLE_RATE)

    def close(self) -> None:
        self._state = EngineState.UNLOADED
