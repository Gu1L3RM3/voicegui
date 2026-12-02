"""Demo adapters (--fake): no GPU, no network and no microphone."""

from .probe import FakeProbe
from .recorder import FakeRecorder
from .transcriber import FakeTranscriber
from .tts import FakeTtsEngine

__all__ = ["FakeProbe", "FakeRecorder", "FakeTranscriber", "FakeTtsEngine"]
