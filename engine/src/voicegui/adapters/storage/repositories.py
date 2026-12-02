"""Disk repositories: one folder per entry, with a JSON and a WAV.

An entry appears and disappears all at once (rename), and broken entries are skipped and logged.
"""

import json
import logging
import os
import re
import shutil
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import Generation, Language, Segment, Source, Voice, validate_voice_name
from .files import atomic_path

log = logging.getLogger(__name__)

_ID = re.compile(r"[0-9a-f]{32}")
_TEMPORARY = ".tmp-"
_TRASH = ".trash-"

Entity = TypeVar("Entity", Voice, Generation, Source)


def _to_json(entity: object) -> str:
    return json.dumps(asdict(entity), default=lambda value: value.isoformat(), indent=1)


def _typed(data: dict, key: str, kind: type | tuple[type, ...]) -> Any:
    value = data[key]
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ValueError(f"invalid field: {key}")
    return value


def _text(data: dict, key: str) -> str:
    return _typed(data, key, str)


def _number(data: dict, key: str) -> float:
    return _typed(data, key, (int, float))


def _peaks(data: dict) -> tuple[float, ...]:
    return tuple(float(p) for p in _typed(data, "peaks", list))


def _instant(data: dict, key: str) -> datetime:
    value = datetime.fromisoformat(_text(data, key))
    if value.tzinfo is None:
        raise ValueError(f"date without time zone: {key}")
    return value


def _voice(data: dict) -> Voice:
    return Voice(
        id=_text(data, "id"),
        name=_text(data, "name"),
        language=Language(data["language"]),
        transcript=_text(data, "transcript"),
        duration_s=_number(data, "duration_s"),
        created_at=_instant(data, "created_at"),
        consent_at=_instant(data, "consent_at"),
        source_filename=_text(data, "source_filename"),
        peaks=_peaks(data),
    )


def _generation(data: dict) -> Generation:
    return Generation(
        id=_text(data, "id"),
        voice_id=_text(data, "voice_id"),
        voice_name=_text(data, "voice_name"),
        text=_text(data, "text"),
        language=Language(data["language"]),
        seed=_typed(data, "seed", int),
        duration_s=_number(data, "duration_s"),
        created_at=_instant(data, "created_at"),
        peaks=_peaks(data),
    )


def _source(data: dict) -> Source:
    segment = _typed(data, "suggested", dict)
    return Source(
        id=_text(data, "id"),
        filename=_text(data, "filename"),
        duration_s=_number(data, "duration_s"),
        peaks=_peaks(data),
        suggested=Segment(_number(segment, "start_s"), _number(segment, "end_s")),
    )


class _FolderStore(Generic[Entity]):
    def __init__(
        self,
        root: Path,
        metadata: str,
        audio: str,
        parse: Callable[[dict], Entity],
        not_found: ErrorCode,
    ) -> None:
        self._root = root
        self._metadata = metadata
        self._audio = audio
        self._parse = parse
        self._not_found = not_found
        self._lock = threading.RLock()
        root.mkdir(parents=True, exist_ok=True)
        for leftover in root.iterdir():
            if leftover.name.startswith((_TEMPORARY, _TRASH)):
                shutil.rmtree(leftover, ignore_errors=True)

    def _folder(self, entry_id: str) -> Path:
        """Folder of an existing entry; any id outside the format is "not found"."""
        if _ID.fullmatch(entry_id):
            folder = self._root / entry_id
            if folder.is_dir() and not folder.is_symlink():
                return folder
        raise DomainError(self._not_found)

    def _load(self, folder: Path) -> Entity:
        try:
            data = json.loads((folder / self._metadata).read_bytes())
            entity = self._parse(data)
            if entity.id != folder.name or not (folder / self._audio).is_file():
                raise ValueError("id differs from the folder or audio is missing")
            return entity
        except (OSError, ValueError, KeyError, TypeError, RecursionError, DomainError) as error:
            log.warning("broken entry skipped: %s (%s)", folder, error)
            raise DomainError(self._not_found) from error

    def add(self, entity: Entity, wav: Path) -> None:
        if not _ID.fullmatch(entity.id):
            raise DomainError(self._not_found)
        staging = self._root / f"{_TEMPORARY}{uuid.uuid4().hex}"
        staging.mkdir()
        try:
            shutil.copyfile(wav, staging / self._audio)
            (staging / self._metadata).write_text(_to_json(entity), "utf-8")
            for name in (self._audio, self._metadata):
                with (staging / name).open("rb") as written:
                    os.fsync(written.fileno())
            with self._lock:
                staging.rename(self._root / entity.id)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def get(self, entry_id: str) -> Entity:
        return self._load(self._folder(entry_id))

    def all(self) -> list[Entity]:
        entries = []
        for folder in self._root.iterdir():
            if _ID.fullmatch(folder.name):
                try:
                    entries.append(self._load(self._folder(folder.name)))
                except DomainError:
                    pass  # already logged
        return entries

    def audio_path(self, entry_id: str) -> Path:
        folder = self._folder(entry_id)
        self._load(folder)
        return folder / self._audio

    def replace(self, entry_id: str, change: Callable[[Entity], Entity]) -> Entity:
        with self._lock:
            folder = self._folder(entry_id)
            entity = change(self._load(folder))
            with atomic_path(folder / self._metadata) as temporary:
                temporary.write_text(_to_json(entity), "utf-8")
            return entity

    def delete(self, entry_id: str) -> None:
        with self._lock:
            trash = self._root / f"{_TRASH}{uuid.uuid4().hex}"
            self._folder(entry_id).rename(trash)
        shutil.rmtree(trash, ignore_errors=True)

    def clear(self) -> None:
        with self._lock:
            for item in self._root.iterdir():
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)


def _newest_first(entries: list) -> list:
    return sorted(entries, key=lambda e: (e.created_at, e.id), reverse=True)


class FsVoiceRepository:
    def __init__(self, root: Path) -> None:
        self._store = _FolderStore(root, "voice.json", "reference.wav", _voice, ErrorCode.VOICE_NOT_FOUND)

    def add(self, voice: Voice, reference_wav: Path) -> None:
        self._store.add(voice, reference_wav)

    def get(self, voice_id: str) -> Voice:
        return self._store.get(voice_id)

    def list(self) -> list[Voice]:
        return _newest_first(self._store.all())

    def rename(self, voice_id: str, name: str) -> Voice:
        name = validate_voice_name(name)
        return self._store.replace(voice_id, lambda voice: Voice(**{**vars(voice), "name": name}))

    def delete(self, voice_id: str) -> None:
        self._store.delete(voice_id)

    def reference_path(self, voice_id: str) -> Path:
        return self._store.audio_path(voice_id)


class FsGenerationRepository:
    def __init__(self, root: Path) -> None:
        self._store = _FolderStore(
            root, "generation.json", "audio.wav", _generation, ErrorCode.GENERATION_NOT_FOUND
        )

    def add(self, generation: Generation, wav: Path) -> None:
        self._store.add(generation, wav)

    def get(self, generation_id: str) -> Generation:
        return self._store.get(generation_id)

    def list(self) -> list[Generation]:
        return _newest_first(self._store.all())

    def delete(self, generation_id: str) -> None:
        self._store.delete(generation_id)

    def audio_path(self, generation_id: str) -> Path:
        return self._store.audio_path(generation_id)


class FsSourceRepository:
    def __init__(self, root: Path) -> None:
        self._store = _FolderStore(root, "source.json", "audio.wav", _source, ErrorCode.SOURCE_NOT_FOUND)

    def add(self, source: Source, wav: Path) -> None:
        self._store.add(source, wav)

    def get(self, source_id: str) -> Source:
        return self._store.get(source_id)

    def audio_path(self, source_id: str) -> Path:
        return self._store.audio_path(source_id)

    def delete(self, source_id: str) -> None:
        self._store.delete(source_id)

    def clear(self) -> None:
        self._store.clear()
