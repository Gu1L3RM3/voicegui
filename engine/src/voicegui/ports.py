"""Ports: everything the use cases know about the outside world. Failures come out as DomainError."""

from pathlib import Path
from typing import Protocol

from .domain.cancel import CancelToken
from .domain.models import (
    AudioInfo,
    Check,
    EngineState,
    ExportFormat,
    Generation,
    InputDevice,
    Language,
    RecordingStatus,
    Segment,
    Source,
    SynthesisRequest,
    SynthesisResult,
    Voice,
)


class AudioConverter(Protocol):
    def probe(self, src: Path) -> AudioInfo: ...

    def decode(self, src: Path, dst: Path) -> AudioInfo:
        """Any input format -> 16-bit PCM mono WAV at MASTER_SAMPLE_RATE."""
        ...

    def prepare_reference(self, src_wav: Path, segment: Segment, dst: Path) -> AudioInfo:
        """Trims, normalizes and appends REFERENCE_TAIL_SILENCE_S of silence."""
        ...

    def export(self, src_wav: Path, dst: Path, fmt: ExportFormat, speed: float = 1.0) -> None:
        """Writes dst atomically, without touching src_wav."""
        ...


class WaveformAnalyzer(Protocol):
    def peaks(self, wav: Path, buckets: int) -> tuple[float, ...]:
        """`buckets` values between 0 and 1."""
        ...


class Transcriber(Protocol):
    def available(self) -> bool: ...

    def transcribe(self, wav: Path, language: Language) -> str: ...


class TtsEngine(Protocol):
    def state(self) -> EngineState: ...

    def load(self, cancel: CancelToken) -> None:
        """Gets the model ready. Does nothing if it already is."""
        ...

    def synthesize(self, request: SynthesisRequest, cancel: CancelToken) -> SynthesisResult:
        """Generates one chunk. Loads the model if needed. BAD_OUTPUT allows a retry."""
        ...

    def close(self) -> None: ...


class Recorder(Protocol):
    def devices(self) -> list[InputDevice]: ...

    def start(self, device_id: str | None, output: Path) -> None: ...

    def status(self) -> RecordingStatus: ...

    def stop(self) -> Path: ...

    def cancel(self) -> None: ...

    def close(self) -> None: ...


class SourceRepository(Protocol):
    def add(self, source: Source, wav: Path) -> None: ...

    def get(self, source_id: str) -> Source: ...

    def audio_path(self, source_id: str) -> Path: ...

    def delete(self, source_id: str) -> None: ...

    def clear(self) -> None: ...


class VoiceRepository(Protocol):
    def add(self, voice: Voice, reference_wav: Path) -> None: ...

    def get(self, voice_id: str) -> Voice: ...

    def list(self) -> list[Voice]:
        """Most recent first."""
        ...

    def rename(self, voice_id: str, name: str) -> Voice: ...

    def delete(self, voice_id: str) -> None: ...

    def reference_path(self, voice_id: str) -> Path: ...


class GenerationRepository(Protocol):
    def add(self, generation: Generation, wav: Path) -> None: ...

    def get(self, generation_id: str) -> Generation: ...

    def list(self) -> list[Generation]:
        """Most recent first."""
        ...

    def delete(self, generation_id: str) -> None: ...

    def audio_path(self, generation_id: str) -> Path: ...


class VoicePackager(Protocol):
    """The .voicegui package (see contracts/README.md)."""

    def write(self, voice: Voice, reference_wav: Path, destination: Path) -> None: ...

    def read(self, package: Path, workdir: Path) -> tuple[Voice, Path]:
        """Validates and extracts. The returned id is the package's; the importer assigns a new one."""
        ...


class SystemProbe(Protocol):
    def checks(self) -> list[Check]: ...
