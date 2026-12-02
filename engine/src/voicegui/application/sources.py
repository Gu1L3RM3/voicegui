"""Reference audio: receive it (upload or recording) and transcribe a segment."""

from collections.abc import Callable
from pathlib import Path

from ..domain.errors import DomainError, ErrorCode
from ..domain.models import MAX_SOURCE_S, MIN_REFERENCE_S, PEAK_BUCKETS, Language, Segment, Source
from ..ports import AudioConverter, SourceRepository, Transcriber, WaveformAnalyzer
from .segment import suggest_segment
from .wav import read_wav
from .workspace import Workspace

_MAX_FILENAME_CHARS = 200
_ROUNDING_S = 0.05


def ensure_within(source: Source, segment: Segment) -> None:
    if segment.end_s > source.duration_s + _ROUNDING_S:
        raise DomainError(ErrorCode.SEGMENT_INVALID)


def _clean_filename(name: str) -> str:
    printable = "".join(c for c in Path(name).name if c.isprintable())
    return printable.strip()[:_MAX_FILENAME_CHARS] or "audio"


class CreateSource:
    def __init__(
        self,
        converter: AudioConverter,
        analyzer: WaveformAnalyzer,
        sources: SourceRepository,
        workspace: Workspace,
        new_id: Callable[[], str],
    ) -> None:
        self._converter = converter
        self._analyzer = analyzer
        self._sources = sources
        self._workspace = workspace
        self._new_id = new_id

    def execute(self, upload: Path, filename: str) -> Source:
        with self._workspace.scratch() as scratch:
            wav = scratch / "audio.wav"
            info = self._converter.decode(upload, wav)
            if info.duration_s < MIN_REFERENCE_S:
                raise DomainError(ErrorCode.AUDIO_TOO_SHORT)
            if info.duration_s > MAX_SOURCE_S:
                raise DomainError(ErrorCode.AUDIO_TOO_LONG)
            source = Source(
                id=self._new_id(),
                filename=_clean_filename(filename),
                duration_s=info.duration_s,
                peaks=self._analyzer.peaks(wav, PEAK_BUCKETS),
                suggested=suggest_segment(*read_wav(wav)),
            )
            self._sources.add(source, wav)
        return source


class TranscribeSegment:
    def __init__(
        self,
        sources: SourceRepository,
        converter: AudioConverter,
        transcriber: Transcriber,
        workspace: Workspace,
    ) -> None:
        self._sources = sources
        self._converter = converter
        self._transcriber = transcriber
        self._workspace = workspace

    def execute(self, source_id: str, segment: Segment, language: Language) -> str:
        source = self._sources.get(source_id)
        ensure_within(source, segment)
        if not self._transcriber.available():
            raise DomainError(ErrorCode.TRANSCRIBER_UNAVAILABLE)
        with self._workspace.scratch() as scratch:
            clip = scratch / "segment.wav"
            self._converter.prepare_reference(self._sources.audio_path(source_id), segment, clip)
            return self._transcriber.transcribe(clip, language).strip()
