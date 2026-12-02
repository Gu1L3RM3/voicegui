"""API JSON format (frozen contract). Field names mirror the domain."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ..domain.errors import ErrorCode
from ..domain.models import (
    EngineState,
    ExportFormat,
    JobPhase,
    JobState,
    Language,
    RecordingWarning,
)

HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNSUPPORTED_FORMAT: 422,
    ErrorCode.INVALID_AUDIO: 422,
    ErrorCode.AUDIO_TOO_SHORT: 422,
    ErrorCode.AUDIO_TOO_LONG: 422,
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.SEGMENT_INVALID: 422,
    ErrorCode.INVALID_NAME: 422,
    ErrorCode.EMPTY_TEXT: 422,
    ErrorCode.TEXT_TOO_LONG: 422,
    ErrorCode.EMPTY_TRANSCRIPT: 422,
    ErrorCode.INVALID_SPEED: 422,
    ErrorCode.CONSENT_REQUIRED: 422,
    ErrorCode.INVALID_PACKAGE: 422,
    ErrorCode.INVALID_REQUEST: 422,
    ErrorCode.SOURCE_NOT_FOUND: 404,
    ErrorCode.VOICE_NOT_FOUND: 404,
    ErrorCode.GENERATION_NOT_FOUND: 404,
    ErrorCode.JOB_NOT_FOUND: 404,
    ErrorCode.ENGINE_BUSY: 409,
    ErrorCode.ALREADY_RECORDING: 409,
    ErrorCode.NOT_RECORDING: 409,
    ErrorCode.CANCELLED: 409,
    ErrorCode.FFMPEG_MISSING: 503,
    ErrorCode.RECORDER_UNAVAILABLE: 503,
    ErrorCode.TRANSCRIBER_UNAVAILABLE: 503,
    ErrorCode.MODEL_MISSING: 503,
    ErrorCode.GPU_UNAVAILABLE: 503,
    ErrorCode.GPU_BUSY: 503,
    ErrorCode.LOW_MEMORY: 503,
    ErrorCode.OUT_OF_MEMORY: 503,
    ErrorCode.BAD_OUTPUT: 500,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.WORKER_FAILED: 500,
    ErrorCode.EXPORT_FAILED: 500,
    ErrorCode.INTERNAL: 500,
}


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(Schema):
    code: ErrorCode
    message: str


class Health(Schema):
    status: str
    version: str


class CheckOut(Schema):
    id: str
    label: str
    ok: bool
    detail: str
    fix: str | None


class Diagnostics(Schema):
    checks: list[CheckOut]
    engine_state: EngineState
    fake: bool


class LanguageOut(Schema):
    code: Language
    label: str


class SegmentModel(Schema):
    start_s: float
    end_s: float


class SourceOut(Schema):
    id: str
    filename: str
    duration_s: float
    peaks: list[float]
    suggested: SegmentModel


class TranscribeIn(Schema):
    segment: SegmentModel
    language: Language = Language.PT


class TranscriptOut(Schema):
    transcript: str


class InputDeviceOut(Schema):
    id: str
    name: str
    is_default: bool


class RecordingStartIn(Schema):
    device_id: str | None = None


class RecordingStatusOut(Schema):
    recording: bool
    elapsed_s: float
    max_seconds: float
    rms_dbfs: float
    peak_dbfs: float
    warning: RecordingWarning | None


class VoiceOut(Schema):
    id: str
    name: str
    language: Language
    transcript: str
    duration_s: float
    created_at: datetime
    source_filename: str
    peaks: list[float]


class VoiceCreateIn(Schema):
    source_id: str
    segment: SegmentModel
    name: str
    language: Language = Language.PT
    transcript: str
    consent: bool


class VoiceRenameIn(Schema):
    name: str


class GenerationCreateIn(Schema):
    voice_id: str
    text: str
    language: Language = Language.PT
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


class GenerationOut(Schema):
    id: str
    voice_id: str
    voice_name: str
    text: str
    language: Language
    seed: int
    duration_s: float
    created_at: datetime
    peaks: list[float]


class JobProgressOut(Schema):
    done: int
    total: int


class JobOut(Schema):
    id: str
    state: JobState
    phase: JobPhase | None
    progress: JobProgressOut
    peaks: list[float]
    generation_id: str | None
    error: ErrorBody | None
    created_at: datetime


class DestinationIn(Schema):
    destination: str


class ExportIn(Schema):
    destination: str
    format: ExportFormat
    speed: float = 1.0


class ExportOut(Schema):
    path: str


class StorageOut(Schema):
    path: str
    voices_bytes: int
    generations_bytes: int
