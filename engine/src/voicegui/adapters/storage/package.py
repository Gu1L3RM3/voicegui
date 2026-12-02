"""The .voicegui package: a zip with exactly manifest.json and reference.wav (see contracts/README.md)."""

import json
import stat
import wave
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import (
    MAX_REFERENCE_S,
    MAX_TEXT_CHARS,
    MIN_REFERENCE_S,
    REFERENCE_TAIL_SILENCE_S,
    Language,
    Voice,
    validate_voice_name,
)
from .files import atomic_path

FORMAT = "voicegui-voice"
VERSION = 1
MANIFEST = "manifest.json"
REFERENCE = "reference.wav"
MAX_PACKAGE_BYTES = 20 * 1024 * 1024
_MAX_MANIFEST_BYTES = 128 * 1024
_LIMITS = {MANIFEST: _MAX_MANIFEST_BYTES, REFERENCE: MAX_PACKAGE_BYTES}
_COMPRESSIONS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)


class _Invalid(Exception):
    pass


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise _Invalid(reason)


def _field(data: dict, key: str, kind: type | tuple[type, ...]):
    value = data.get(key)
    _require(isinstance(value, kind) and not isinstance(value, bool), f"invalid field: {key}")
    return value


def _instant(data: dict, key: str) -> datetime:
    value = datetime.fromisoformat(_field(data, key, str))
    _require(value.tzinfo is not None, f"date without time zone: {key}")
    return value


def _member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Reads at most the member limit, without trusting the size declared in the header."""
    limit = _LIMITS[info.filename]
    kind = stat.S_IFMT(info.external_attr >> 16)
    _require(kind in (0, stat.S_IFREG), "member is not a regular file")
    _require(not info.flag_bits & 0x1, "membro cifrado")
    _require(info.compress_type in _COMPRESSIONS, "unsupported compression")
    _require(info.file_size <= limit, "member too large")
    with archive.open(info) as stream:
        data = stream.read(limit + 1)
    _require(len(data) == info.file_size, "size differs from the declared one")
    return data


def _check_wav(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        _require(channels == 1 and width == 2 and 8_000 <= rate <= 192_000, "non-standard WAV")
        _require(len(w.readframes(frames)) == frames * 2, "WAV truncado")
    duration = frames / rate
    longest = MAX_REFERENCE_S + REFERENCE_TAIL_SILENCE_S + 0.1
    _require(MIN_REFERENCE_S - 0.05 <= duration <= longest, "duration out of bounds")
    return duration


def _voice(raw: bytes) -> Voice:
    manifest = json.loads(raw.decode("utf-8"))
    _require(isinstance(manifest, dict) and manifest.get("format") == FORMAT, "formato desconhecido")
    _require(_field(manifest, "version", int) == VERSION, "unsupported version")
    data = _field(manifest, "voice", dict)
    transcript = _field(data, "transcript", str).strip()
    _require(0 < len(transcript) <= MAX_TEXT_CHARS, "invalid transcript")
    transcript.encode("utf-8")  # rejects lone surrogates
    source_filename = _field(data, "source_filename", str)[:200]
    source_filename.encode("utf-8")
    name = validate_voice_name(_field(data, "name", str))
    name.encode("utf-8")
    return Voice(
        id="",
        name=name,
        language=Language(data.get("language")),
        transcript=transcript,
        duration_s=float(_field(data, "duration_s", (int, float))),
        created_at=_instant(data, "created_at"),
        consent_at=_instant(data, "consent_at"),
        source_filename=source_filename,
        peaks=(),
    )


class ZipVoicePackager:
    def write(self, voice: Voice, reference_wav: Path, destination: Path) -> None:
        manifest = {
            "format": FORMAT,
            "version": VERSION,
            "voice": {
                "name": voice.name,
                "language": voice.language.value,
                "transcript": voice.transcript,
                "duration_s": voice.duration_s,
                "created_at": voice.created_at.isoformat(),
                "consent_at": voice.consent_at.isoformat(),
                "source_filename": voice.source_filename,
            },
        }
        try:
            with atomic_path(destination) as temporary:
                with zipfile.ZipFile(temporary, "x", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
                    archive.write(reference_wav, REFERENCE)
        except OSError as error:
            raise DomainError(ErrorCode.EXPORT_FAILED, detail=str(error)) from error

    def read(self, package: Path, workdir: Path) -> tuple[Voice, Path]:
        """Extracts only the two expected members, under fixed names (nothing from the zip becomes a path)."""
        reference = workdir / REFERENCE
        try:
            _require(package.stat().st_size <= MAX_PACKAGE_BYTES + _MAX_MANIFEST_BYTES, "package too large")
            with zipfile.ZipFile(package) as archive:
                members = {info.filename: info for info in archive.infolist()}
                _require(
                    len(archive.infolist()) == len(_LIMITS) and set(members) == set(_LIMITS),
                    "membros inesperados",
                )
                voice = _voice(_member(archive, members[MANIFEST]))
                reference.write_bytes(_member(archive, members[REFERENCE]))
            _check_wav(reference)
        except (
            _Invalid, DomainError, OSError, EOFError, ValueError, RuntimeError, NotImplementedError,
            zipfile.BadZipFile, zlib.error, wave.Error,
        ) as error:
            reference.unlink(missing_ok=True)
            raise DomainError(ErrorCode.INVALID_PACKAGE, detail=str(error)) from error
        return voice, reference
