"""VoiceGui entities, values and limits. No I/O."""

import math
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from ..i18n import tr
from .errors import DomainError, ErrorCode, error_message

MIN_REFERENCE_S = 3.0
MAX_REFERENCE_S = 30.0
SUGGESTED_REFERENCE_S = 12.0
REFERENCE_TAIL_SILENCE_S = 0.5
MAX_SOURCE_S = 600.0
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
MAX_RECORDING_S = 60.0
MAX_TEXT_CHARS = 10_000
MAX_NAME_CHARS = 60
MIN_SPEED = 0.75
MAX_SPEED = 1.5
MASTER_SAMPLE_RATE = 48_000
PEAK_BUCKETS = 400
PEAK_BUCKETS_PER_CHUNK = 40

_MODEL_NAMES = {
    "pt": "portuguese",
    "en": "english",
    "es": "spanish",
    "fr": "french",
    "de": "german",
    "it": "italian",
    "ja": "japanese",
    "ko": "korean",
    "zh": "chinese",
    "ru": "russian",
}


class Language(StrEnum):
    PT = "pt"
    EN = "en"
    ES = "es"
    FR = "fr"
    DE = "de"
    IT = "it"
    JA = "ja"
    KO = "ko"
    ZH = "zh"
    RU = "ru"

    @property
    def label(self) -> str:
        return tr(f"language.{self.value}")

    @property
    def model_name(self) -> str:
        return _MODEL_NAMES[self.value]


class ExportFormat(StrEnum):
    WAV = "wav"
    MP3 = "mp3"
    FLAC = "flac"
    OGG = "ogg"  # Opus in an Ogg container
    M4A = "m4a"  # AAC


@dataclass(frozen=True)
class Segment:
    start_s: float
    end_s: float

    def __post_init__(self) -> None:
        valid = (
            math.isfinite(self.start_s)
            and math.isfinite(self.end_s)
            and self.start_s >= 0
            and MIN_REFERENCE_S - 1e-6 <= self.end_s - self.start_s <= MAX_REFERENCE_S + 1e-6
        )
        if not valid:
            raise DomainError(ErrorCode.SEGMENT_INVALID)

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s


def validate_voice_name(name: str) -> str:
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME_CHARS:
        raise DomainError(ErrorCode.INVALID_NAME)
    return name


def validate_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise DomainError(ErrorCode.EMPTY_TEXT)
    if len(text) > MAX_TEXT_CHARS:
        raise DomainError(ErrorCode.TEXT_TOO_LONG)
    return text


def validate_speed(speed: float) -> float:
    if not (math.isfinite(speed) and MIN_SPEED <= speed <= MAX_SPEED):
        raise DomainError(ErrorCode.INVALID_SPEED)
    return speed


@dataclass(frozen=True)
class AudioInfo:
    duration_s: float
    sample_rate: int
    channels: int


@dataclass(frozen=True)
class Source:
    """Uploaded or recorded audio, not yet turned into a voice. Temporary."""

    id: str
    filename: str
    duration_s: float
    peaks: tuple[float, ...]
    suggested: Segment


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    language: Language
    transcript: str
    duration_s: float
    created_at: datetime
    consent_at: datetime
    source_filename: str
    peaks: tuple[float, ...]


@dataclass(frozen=True)
class Generation:
    """Generated speech. The stored audio (master) is always at 1.0× speed."""

    id: str
    voice_id: str
    voice_name: str
    text: str
    language: Language
    seed: int
    duration_s: float
    created_at: datetime
    peaks: tuple[float, ...]


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobPhase(StrEnum):
    LOADING_MODEL = "loading_model"
    GENERATING = "generating"
    ASSEMBLING = "assembling"


@dataclass(frozen=True)
class JobProgress:
    done: int = 0
    total: int = 0


@dataclass(frozen=True)
class ErrorInfo:
    code: ErrorCode
    message_key: str | None = None

    @property
    def message(self) -> str:
        return error_message(self.code, self.message_key)


@dataclass(frozen=True)
class Job:
    id: str
    state: JobState
    created_at: datetime
    phase: JobPhase | None = None
    progress: JobProgress = JobProgress()
    peaks: tuple[float, ...] = ()  # PEAK_BUCKETS_PER_CHUNK values per finished chunk
    generation_id: str | None = None
    error: ErrorInfo | None = None

    @property
    def finished(self) -> bool:
        return self.state in (JobState.DONE, JobState.FAILED, JobState.CANCELLED)


class EngineState(StrEnum):
    UNLOADED = "unloaded"
    LOADING = "loading"
    READY = "ready"
    BUSY = "busy"


@dataclass(frozen=True)
class SynthesisRequest:
    text: str  # a short chunk, already split
    language: Language
    reference_wav: Path
    reference_text: str
    seed: int
    output: Path  # the engine writes a 16-bit PCM mono WAV here, at the model rate


@dataclass(frozen=True)
class SynthesisResult:
    sample_rate: int
    duration_s: float


@dataclass(frozen=True)
class InputDevice:
    id: str
    name: str
    is_default: bool


class RecordingWarning(StrEnum):
    SILENT = "silent"
    CLIPPING = "clipping"


@dataclass(frozen=True)
class RecordingStatus:
    recording: bool
    elapsed_s: float = 0.0
    max_seconds: float = MAX_RECORDING_S
    rms_dbfs: float = -120.0
    peak_dbfs: float = -120.0
    warning: RecordingWarning | None = None


@dataclass(frozen=True)
class Check:
    """Item of the first-run diagnostics."""

    id: str
    label: str
    ok: bool
    detail: str
    fix: str | None = None
