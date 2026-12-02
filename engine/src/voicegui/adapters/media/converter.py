"""Audio conversion with ffmpeg: argument lists only, local files only, with limits."""

import json
import subprocess
from pathlib import Path

import numpy as np

from ...application.assembly import fade, normalise, resample
from ...application.wav import read_wav, write_wav
from ...domain.errors import DomainError, ErrorCode
from ...domain.models import (
    MASTER_SAMPLE_RATE,
    MAX_SOURCE_S,
    MAX_UPLOAD_BYTES,
    MIN_REFERENCE_S,
    REFERENCE_TAIL_SILENCE_S,
    AudioInfo,
    ExportFormat,
    Segment,
    validate_speed,
)
from ..storage.files import atomic_path

INPUT_EXTENSIONS = frozenset(
    [".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm", ".aiff", ".aif", ".wma", ".mp4", ".mkv"]
)
# Only these demuxers: HLS, concat, DASH and others that open other files are left out.
_DEMUXERS = "wav,mp3,mov,aac,ogg,flac,matroska,aiff,asf"
_INPUT_GUARDS = ["-protocol_whitelist", "file,pipe", "-format_whitelist", _DEMUXERS]
# Starts of text playlists; no accepted audio format starts like this.
_PLAYLIST_PREFIXES = (b"#", b"<", b"[", b"ffconcat")
# Anything over the limit is cut a little above it, so the use case still notices.
_DECODE_CAP_S = MAX_SOURCE_S + 1
_OUTPUTS: dict[ExportFormat, list[str]] = {
    ExportFormat.WAV: ["-c:a", "pcm_s16le", "-f", "wav"],
    ExportFormat.MP3: ["-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3"],
    ExportFormat.FLAC: ["-c:a", "flac", "-f", "flac"],
    ExportFormat.OGG: ["-c:a", "libopus", "-b:a", "96k", "-f", "ogg"],
    ExportFormat.M4A: ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-f", "ipod"],
}


def _file(path: Path) -> str:
    """`file:` prefix: names with ':' or starting with '-' stay just names."""
    return f"file:{path.absolute()}"


class FfmpegConverter:
    def __init__(
        self,
        ffmpeg: str = "ffmpeg",
        ffprobe: str = "ffprobe",
        timeout_s: float = 300.0,
        max_input_bytes: int = MAX_UPLOAD_BYTES,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._ffprobe = ffprobe
        self._timeout_s = timeout_s
        self._max_input_bytes = max_input_bytes

    def _run(self, command: list[str], failure: ErrorCode) -> bytes:
        try:
            done = subprocess.run(
                command, stdin=subprocess.DEVNULL, capture_output=True, timeout=self._timeout_s
            )
        except subprocess.TimeoutExpired as error:
            raise DomainError(
                ErrorCode.TIMEOUT, "error.audio_processing_timeout"
            ) from error
        except (FileNotFoundError, PermissionError) as error:
            raise DomainError(ErrorCode.FFMPEG_MISSING, detail=str(error)) from error
        if done.returncode != 0:
            raise DomainError(failure, detail=done.stderr.decode("utf-8", "replace")[-2000:])
        return done.stdout

    def _check_input(self, src: Path) -> None:
        if src.suffix.lower() not in INPUT_EXTENSIONS:
            raise DomainError(ErrorCode.UNSUPPORTED_FORMAT)
        try:
            if src.stat().st_size > self._max_input_bytes:
                raise DomainError(ErrorCode.FILE_TOO_LARGE)
            with src.open("rb") as stream:
                head = stream.read(4096)
        except OSError as error:
            raise DomainError(ErrorCode.INVALID_AUDIO, detail=str(error)) from error
        if head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(_PLAYLIST_PREFIXES):
            raise DomainError(ErrorCode.UNSUPPORTED_FORMAT)

    def probe(self, src: Path) -> AudioInfo:
        """`duration_s` is 0 when the container does not say (browser recordings)."""
        self._check_input(src)
        command = [
            self._ffprobe, "-v", "error", *_INPUT_GUARDS, "-print_format", "json",
            "-show_entries", "format=duration:stream=codec_type,sample_rate,channels", "-i", _file(src),
        ]  # fmt: skip
        output = self._run(command, ErrorCode.INVALID_AUDIO)
        try:
            data = json.loads(output)
            stream = next(s for s in data["streams"] if s.get("codec_type") == "audio")
            duration = data.get("format", {}).get("duration", 0)
            return AudioInfo(float(duration), int(stream["sample_rate"]), int(stream["channels"]))
        except (ValueError, KeyError, TypeError, StopIteration) as error:
            raise DomainError(ErrorCode.INVALID_AUDIO, detail="no audio track") from error

    def decode(self, src: Path, dst: Path) -> AudioInfo:
        self._check_input(src)
        command = [
            self._ffmpeg, "-nostdin", "-v", "error", "-y", *_INPUT_GUARDS, "-i", _file(src),
            "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1",
            "-ac", "1", "-ar", str(MASTER_SAMPLE_RATE), "-c:a", "pcm_s16le",
            "-t", str(_DECODE_CAP_S), "-f", "wav", _file(dst),
        ]  # fmt: skip
        try:
            self._run(command, ErrorCode.INVALID_AUDIO)
            samples, rate = read_wav(dst)
            if not len(samples):
                raise DomainError(ErrorCode.INVALID_AUDIO, detail="empty audio")
        except (OSError, ValueError) as error:
            dst.unlink(missing_ok=True)
            raise DomainError(ErrorCode.INVALID_AUDIO, detail=str(error)) from error
        except DomainError:
            dst.unlink(missing_ok=True)
            raise
        return AudioInfo(len(samples) / rate, rate, 1)

    def prepare_reference(self, src_wav: Path, segment: Segment, dst: Path) -> AudioInfo:
        try:
            samples, rate = read_wav(src_wav)
        except (OSError, ValueError) as error:
            raise DomainError(ErrorCode.INVALID_AUDIO, detail=str(error)) from error
        cut = samples[int(round(segment.start_s * rate)) : int(round(segment.end_s * rate))]
        if len(cut) < (MIN_REFERENCE_S - 0.05) * rate:
            raise DomainError(ErrorCode.SEGMENT_INVALID)
        speech = fade(normalise(resample(cut, rate)), MASTER_SAMPLE_RATE)
        tail = np.zeros(int(REFERENCE_TAIL_SILENCE_S * MASTER_SAMPLE_RATE), np.float32)
        reference = np.concatenate([speech, tail])
        write_wav(dst, reference, MASTER_SAMPLE_RATE)
        return AudioInfo(len(reference) / MASTER_SAMPLE_RATE, MASTER_SAMPLE_RATE, 1)

    def export(self, src_wav: Path, dst: Path, fmt: ExportFormat, speed: float = 1.0) -> None:
        validate_speed(speed)
        if dst.is_dir() or not dst.parent.is_dir() or dst.resolve() == src_wav.resolve():
            raise DomainError(ErrorCode.EXPORT_FAILED, detail=f"invalid destination: {dst}")
        tempo = [] if speed == 1.0 else ["-af", f"atempo={speed:.4f}"]
        try:
            with atomic_path(dst) as temporary:
                command = [
                    self._ffmpeg, "-nostdin", "-v", "error", "-y", *_INPUT_GUARDS, "-i", _file(src_wav),
                    "-vn", "-map_metadata", "-1", *tempo, *_OUTPUTS[fmt], _file(temporary),
                ]  # fmt: skip
                self._run(command, ErrorCode.EXPORT_FAILED)
        except OSError as error:
            raise DomainError(ErrorCode.EXPORT_FAILED, detail=str(error)) from error
