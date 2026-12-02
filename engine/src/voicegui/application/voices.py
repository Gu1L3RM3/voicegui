"""Saved voices: create, list, rename, delete, import and export."""

import itertools
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ..domain.errors import DomainError, ErrorCode
from ..domain.models import (
    MAX_NAME_CHARS,
    MAX_TEXT_CHARS,
    PEAK_BUCKETS,
    Language,
    Segment,
    Voice,
    validate_voice_name,
)
from ..ports import (
    AudioConverter,
    SourceRepository,
    VoicePackager,
    VoiceRepository,
    WaveformAnalyzer,
)
from .destinations import DestinationPolicy
from .sources import ensure_within
from .workspace import Download, Workspace, safe_name

_PACKAGE_SUFFIX = ".voicegui"


class CreateVoice:
    def __init__(
        self,
        sources: SourceRepository,
        voices: VoiceRepository,
        converter: AudioConverter,
        analyzer: WaveformAnalyzer,
        workspace: Workspace,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._sources = sources
        self._voices = voices
        self._converter = converter
        self._analyzer = analyzer
        self._workspace = workspace
        self._new_id = new_id
        self._clock = clock

    def execute(
        self,
        source_id: str,
        segment: Segment,
        name: str,
        language: Language,
        transcript: str,
        consent: bool,
    ) -> Voice:
        if not consent:
            raise DomainError(ErrorCode.CONSENT_REQUIRED)
        name = validate_voice_name(name)
        transcript = transcript.strip()
        if not transcript:
            raise DomainError(ErrorCode.EMPTY_TRANSCRIPT)
        if len(transcript) > MAX_TEXT_CHARS:
            raise DomainError(ErrorCode.TEXT_TOO_LONG)
        source = self._sources.get(source_id)
        ensure_within(source, segment)
        with self._workspace.scratch() as scratch:
            reference = scratch / "reference.wav"
            info = self._converter.prepare_reference(
                self._sources.audio_path(source_id), segment, reference
            )
            now = self._clock()
            voice = Voice(
                id=self._new_id(),
                name=name,
                language=language,
                transcript=transcript,
                duration_s=info.duration_s,
                created_at=now,
                consent_at=now,
                source_filename=source.filename,
                peaks=self._analyzer.peaks(reference, PEAK_BUCKETS),
            )
            self._voices.add(voice, reference)
        return voice


class VoiceLibrary:
    def __init__(self, voices: VoiceRepository) -> None:
        self._voices = voices

    def list(self) -> list[Voice]:
        return self._voices.list()

    def get(self, voice_id: str) -> Voice:
        return self._voices.get(voice_id)

    def rename(self, voice_id: str, name: str) -> Voice:
        return self._voices.rename(voice_id, validate_voice_name(name))

    def delete(self, voice_id: str) -> None:
        """Speech already generated with the voice stays in the history."""
        self._voices.delete(voice_id)

    def audio_path(self, voice_id: str) -> Path:
        return self._voices.reference_path(voice_id)


def _free_name(wanted: str, taken: set[str]) -> str:
    """"Ana" -> "Ana (2)" when the name already exists, without going over the limit."""
    candidate = wanted
    for number in itertools.count(2):
        if candidate.casefold() not in taken:
            return candidate
        suffix = f" ({number})"
        candidate = wanted[: MAX_NAME_CHARS - len(suffix)].rstrip() + suffix


class ImportVoice:
    def __init__(
        self,
        voices: VoiceRepository,
        packager: VoicePackager,
        analyzer: WaveformAnalyzer,
        converter: AudioConverter,
        workspace: Workspace,
        new_id: Callable[[], str],
    ) -> None:
        self._voices = voices
        self._packager = packager
        self._analyzer = analyzer
        self._converter = converter
        self._workspace = workspace
        self._new_id = new_id
        self._naming = threading.Lock()  # two imports never pick the same name

    def execute(self, package: Path) -> Voice:
        with self._workspace.scratch() as scratch:
            voice, reference = self._packager.read(package, scratch)
            voice = replace(
                voice,
                id=self._new_id(),
                duration_s=self._converter.probe(reference).duration_s,
                peaks=self._analyzer.peaks(reference, PEAK_BUCKETS),
            )
            with self._naming:
                taken = {v.name.casefold() for v in self._voices.list()}
                voice = replace(voice, name=_free_name(voice.name, taken))
                self._voices.add(voice, reference)
        return voice


class VoicePackages:
    def __init__(
        self,
        voices: VoiceRepository,
        packager: VoicePackager,
        destinations: DestinationPolicy,
        workspace: Workspace,
    ) -> None:
        self._voices = voices
        self._packager = packager
        self._destinations = destinations
        self._workspace = workspace

    def _write(self, voice: Voice, destination: Path) -> None:
        self._packager.write(voice, self._voices.reference_path(voice.id), destination)

    def save(self, voice_id: str, destination: str) -> Path:
        voice = self._voices.get(voice_id)
        path = self._destinations.check(destination)
        self._write(voice, path)
        return path

    def temporary(self, voice_id: str) -> Download:
        voice = self._voices.get(voice_id)
        path = self._workspace.folder("downloads") / f"{uuid4().hex}{_PACKAGE_SUFFIX}"
        self._write(voice, path)
        return Download(path, safe_name(voice.name, "voice") + _PACKAGE_SUFFIX)
