"""Domain errors. Each message says what happened and how to fix it."""

from enum import StrEnum

from ..i18n import tr


class ErrorCode(StrEnum):
    # input
    UNSUPPORTED_FORMAT = "unsupported_format"
    INVALID_AUDIO = "invalid_audio"
    AUDIO_TOO_SHORT = "audio_too_short"
    AUDIO_TOO_LONG = "audio_too_long"
    FILE_TOO_LARGE = "file_too_large"
    SEGMENT_INVALID = "segment_invalid"
    INVALID_NAME = "invalid_name"
    EMPTY_TEXT = "empty_text"
    TEXT_TOO_LONG = "text_too_long"
    EMPTY_TRANSCRIPT = "empty_transcript"
    INVALID_SPEED = "invalid_speed"
    CONSENT_REQUIRED = "consent_required"
    INVALID_PACKAGE = "invalid_package"
    INVALID_REQUEST = "invalid_request"
    # not found
    SOURCE_NOT_FOUND = "source_not_found"
    VOICE_NOT_FOUND = "voice_not_found"
    GENERATION_NOT_FOUND = "generation_not_found"
    JOB_NOT_FOUND = "job_not_found"
    # state conflict
    ENGINE_BUSY = "engine_busy"
    ALREADY_RECORDING = "already_recording"
    NOT_RECORDING = "not_recording"
    # machine resources
    FFMPEG_MISSING = "ffmpeg_missing"
    RECORDER_UNAVAILABLE = "recorder_unavailable"
    TRANSCRIBER_UNAVAILABLE = "transcriber_unavailable"
    MODEL_MISSING = "model_missing"
    GPU_UNAVAILABLE = "gpu_unavailable"
    GPU_BUSY = "gpu_busy"
    LOW_MEMORY = "low_memory"
    OUT_OF_MEMORY = "out_of_memory"
    # execution
    BAD_OUTPUT = "bad_output"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    WORKER_FAILED = "worker_failed"
    EXPORT_FAILED = "export_failed"
    INTERNAL = "internal"


class DomainError(Exception):
    """A failure the interface explains to the user.

    `message_key` picks a more specific message than the code's default (see `i18n.py`).
    `message` is resolved when read, in the locale of the current request.
    """

    def __init__(self, code: ErrorCode, message_key: str | None = None, detail: str | None = None):
        self.code = code
        self.message_key = message_key
        self.detail = detail
        super().__init__(f"{code}: {detail or message_key or code.value}")

    @property
    def message(self) -> str:
        return error_message(self.code, self.message_key)


def error_message(code: ErrorCode, message_key: str | None = None) -> str:
    return tr(message_key or f"error.{code.value}")
