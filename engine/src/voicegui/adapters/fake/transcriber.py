"""Demo transcriber."""

from pathlib import Path

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import Language

TRANSCRIPT = "This is a demo transcription of the chosen segment."


class FakeTranscriber:
    def available(self) -> bool:
        return True

    def transcribe(self, wav: Path, language: Language) -> str:
        if not wav.is_file():
            raise DomainError(ErrorCode.INVALID_AUDIO)
        return TRANSCRIPT
