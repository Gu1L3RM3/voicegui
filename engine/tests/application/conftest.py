import itertools
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from voicegui.adapters.media import FfmpegConverter, WavPeakAnalyzer
from voicegui.adapters.storage import (
    FsGenerationRepository,
    FsSourceRepository,
    FsVoiceRepository,
    ZipVoicePackager,
)
from voicegui.application.sources import CreateSource
from voicegui.application.voices import CreateVoice
from voicegui.application.wav import write_wav
from voicegui.application.workspace import Workspace
from voicegui.domain.errors import DomainError
from voicegui.domain.models import Language, Segment


def tone(seconds: float, sr: int = 48_000, amp: float = 0.3, freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(round(seconds * sr))) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def silence(seconds: float, sr: int = 48_000) -> np.ndarray:
    return np.zeros(int(round(seconds * sr)), np.float32)


@pytest.fixture
def signal_parts():
    """Builds a signal from ("speech"|"pause", seconds) pairs."""

    def build(*parts, sr: int = 48_000):
        return np.concatenate([tone(s, sr) if kind == "speech" else silence(s, sr) for kind, s in parts])

    return build


@dataclass
class World:
    """Real disk and ffmpeg adapters, in a temporary folder."""

    root: Path
    converter: object
    analyzer: object
    sources: object
    voices: object
    generations: object
    packager: object
    workspace: object
    ids: object

    def now(self):
        self.ticks = getattr(self, "ticks", 0) + 1
        return datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC) + timedelta(seconds=self.ticks)

    def audio(self, *parts, name="entrada.wav"):
        samples = np.concatenate([tone(s) if kind == "speech" else silence(s) for kind, s in parts])
        write_wav(self.root / name, samples, 48_000)
        return self.root / name

    def create_source(self):
        return CreateSource(self.converter, self.analyzer, self.sources, self.workspace, self.ids)

    def add_voice(self, name="Ana"):
        source = self.create_source().execute(self.audio(("speech", 5)), "a.wav")
        create = CreateVoice(
            self.sources, self.voices, self.converter, self.analyzer, self.workspace, self.ids, self.now
        )
        return create.execute(source.id, Segment(0, 4), name, Language.PT, "Olá, mundo.", True)

    def leftovers(self):
        return [p for p in (self.root / "tmp").rglob("*") if p.is_file()]


@pytest.fixture
def world(tmp_path):
    counter = itertools.count(1)
    return World(
        root=tmp_path,
        converter=FfmpegConverter(),
        analyzer=WavPeakAnalyzer(),
        sources=FsSourceRepository(tmp_path / "sources"),
        voices=FsVoiceRepository(tmp_path / "voices"),
        generations=FsGenerationRepository(tmp_path / "generations"),
        packager=ZipVoicePackager(),
        workspace=Workspace(tmp_path / "tmp"),
        ids=lambda: f"{next(counter):032x}",
    )


@pytest.fixture
def code_of():
    def run(fn):
        with pytest.raises(DomainError) as caught:
            fn()
        return caught.value.code

    return run
