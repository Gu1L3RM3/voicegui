"""Transcription with faster-whisper on the CPU. Normal mode only uses what is already cached."""

import gc
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from huggingface_hub import try_to_load_from_cache

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import Language

log = logging.getLogger(__name__)

MODEL = "small"
REPOSITORY = "Systran/faster-whisper-small"
_REQUIRED_FILES = ("model.bin", "config.json", "tokenizer.json")


def _whisper_model(name: str, **options: Any):
    from faster_whisper import WhisperModel  # heavy: only when transcribing

    return WhisperModel(name, **options)


class FasterWhisperTranscriber:
    def __init__(self, loader: Callable[..., Any] = _whisper_model, cache_dir: Path | None = None) -> None:
        self._loader = loader
        self._cache_dir = cache_dir
        self._lock = threading.Lock()  # one model in memory at a time

    def available(self) -> bool:
        cached = (
            try_to_load_from_cache(REPOSITORY, name, cache_dir=self._cache_dir) for name in _REQUIRED_FILES
        )
        return all(isinstance(path, str) and Path(path).is_file() for path in cached)

    def transcribe(self, wav: Path, language: Language) -> str:
        with self._lock:
            if not self.available():
                raise DomainError(ErrorCode.TRANSCRIBER_UNAVAILABLE)
            try:
                return self._run(wav, language)
            finally:
                gc.collect()  # the model went out of scope: give the memory back

    def _run(self, wav: Path, language: Language) -> str:
        try:
            model = self._loader(
                MODEL,
                device="cpu",
                compute_type="int8",
                local_files_only=True,
                download_root=str(self._cache_dir) if self._cache_dir else None,
            )
        except Exception as error:
            log.exception("could not load the transcription model")
            raise DomainError(ErrorCode.TRANSCRIBER_UNAVAILABLE, detail=str(error)) from error
        try:
            segments, _ = model.transcribe(str(wav), language=language.value, beam_size=5)
            return " ".join(text for s in segments if (text := s.text.strip()))
        except Exception as error:
            log.exception("transcription failed")
            raise DomainError(
                ErrorCode.INTERNAL, "error.transcription_failed", str(error)
            ) from error
