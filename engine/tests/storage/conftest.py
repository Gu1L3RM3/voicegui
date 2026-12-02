import wave
from datetime import UTC, datetime, timedelta

import pytest

from voicegui.domain.models import Generation, Language, Segment, Source, Voice

NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def make_wav(path, seconds=4.0, rate=48_000, channels=1, width=2):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(bytes(int(seconds * rate) * channels * width))
    return path


@pytest.fixture
def wav(tmp_path):
    return make_wav(tmp_path / "input.wav")


@pytest.fixture
def wav_factory():
    return make_wav


@pytest.fixture
def voice():
    def build(n=1, **changes):
        values = dict(
            id=f"{n:032x}", name=f"Voice {n}", language=Language.PT, transcript="Olá, mundo.",
            duration_s=4.0, created_at=NOW + timedelta(minutes=n), consent_at=NOW,
            source_filename="áudio.mp3", peaks=(0.0, 0.5, 1.0),
        )
        return Voice(**{**values, **changes})

    return build


@pytest.fixture
def generation():
    def build(n=1):
        return Generation(
            id=f"{n:032x}", voice_id="a" * 32, voice_name="Ana", text="Oi 👋", language=Language.EN, seed=7,
            duration_s=1.5, created_at=NOW + timedelta(minutes=n), peaks=(0.1,),
        )

    return build


@pytest.fixture
def source():
    return Source(id="b" * 32, filename="x.wav", duration_s=4.0, peaks=(1.0,), suggested=Segment(0, 4))
