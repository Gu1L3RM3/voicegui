"""Recording through PipeWire: pw-record writes raw PCM to stdout, which we measure as it arrives."""

import json
import logging
import math
import os
import signal
import subprocess
import threading
import wave
from pathlib import Path

import numpy as np

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import (
    MASTER_SAMPLE_RATE,
    MAX_RECORDING_S,
    InputDevice,
    RecordingStatus,
    RecordingWarning,
)

log = logging.getLogger(__name__)

_SAMPLE_BYTES = 2
_METER_S = 0.2  # meter window
_CLIP_WINDOW_S = 1.0
_CLIP_LEVEL = 32_700
_SILENT_AFTER_S = 1.5
_SILENT_PEAK_DBFS = -50.0
_START_TIMEOUT_S = 1.0
_FLOOR_DBFS = -120.0


def _dbfs(value: float) -> float:
    return max(_FLOOR_DBFS, 20 * math.log10(value / 32768)) if value > 0 else _FLOOR_DBFS


def _bytes_for(seconds: float) -> int:
    return int(seconds * MASTER_SAMPLE_RATE) * _SAMPLE_BYTES


def _samples(raw: bytes | bytearray) -> np.ndarray:
    return np.frombuffer(bytes(raw[: len(raw) // 2 * 2]), "<i2").astype(np.int32)


class _Capture:
    """Audio that arrives in chunks: limit, meter and warnings. Subclasses provide the source."""

    def __init__(self, output: Path, max_seconds: float, stop_timeout_s: float):
        self.output = output
        self._limit = _bytes_for(max_seconds)
        self._stop_timeout_s = stop_timeout_s
        self._audio = bytearray()
        self._peak = 0
        self._lock = threading.Lock()
        self._started = threading.Event()  # audio arrived or the source ended
        self._ended = False

    def _feed(self, chunk: bytes) -> bool:
        """Keeps the chunk (up to the limit); True when this chunk filled the recording."""
        with self._lock:
            room = self._limit - len(self._audio)
            if room <= 0:
                return False  # already full: the source is being stopped
            self._audio += chunk[:room]
            self._peak = max(self._peak, int(np.abs(_samples(chunk[:room])).max(initial=0)))
            full = len(self._audio) >= self._limit
        self._started.set()
        return full

    def _finish(self) -> None:
        self._ended = True
        self._started.set()

    def _alive(self) -> bool:
        raise NotImplementedError

    def save(self) -> Path:
        """Stops the source and writes what arrived as a WAV file."""
        self.close()
        audio = self.audio()
        if not audio:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, "error.microphone_silent")
        try:
            with wave.open(str(self.output), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(_SAMPLE_BYTES)
                w.setframerate(MASTER_SAMPLE_RATE)
                w.writeframes(audio)
        except OSError as error:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, detail=str(error)) from error
        return self.output

    def close(self) -> None:
        raise NotImplementedError

    def wait_start(self) -> bool:
        """False if the source ended without delivering any audio."""
        self._started.wait(_START_TIMEOUT_S)
        return bool(self._audio) or not self._ended

    @property
    def recording(self) -> bool:
        return not self._ended and len(self._audio) < self._limit and self._alive()

    def audio(self) -> bytes:
        with self._lock:
            return bytes(self._audio[: len(self._audio) // 2 * 2])

    def status(self, max_seconds: float) -> RecordingStatus:
        recording = self.recording
        with self._lock:
            elapsed = len(self._audio) // _SAMPLE_BYTES / MASTER_SAMPLE_RATE
            recent = _samples(self._audio[-_bytes_for(_CLIP_WINDOW_S) :])
            peak_ever = self._peak
        if not recording:
            return RecordingStatus(False, elapsed, max_seconds)
        meter = recent[-int(_METER_S * MASTER_SAMPLE_RATE) :]
        rms = float(np.sqrt(np.mean(meter.astype(np.float64) ** 2))) if len(meter) else 0.0
        warning = None
        if np.abs(recent).max(initial=0) >= _CLIP_LEVEL:
            warning = RecordingWarning.CLIPPING
        elif elapsed >= _SILENT_AFTER_S and _dbfs(peak_ever) < _SILENT_PEAK_DBFS:
            warning = RecordingWarning.SILENT
        return RecordingStatus(
            True, elapsed, max_seconds, _dbfs(rms), _dbfs(float(np.abs(meter).max(initial=0))), warning
        )


class _Session(_Capture):
    """A pw-record process and the audio it delivered."""

    def __init__(self, command: list[str], output: Path, max_seconds: float, stop_timeout_s: float):
        super().__init__(output, max_seconds, stop_timeout_s)
        self._process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        self._reader = threading.Thread(target=self._read, name="pw-record", daemon=True)
        self._reader.start()
        # clock limit, in case the audio stops arriving
        self._deadline = threading.Timer(max_seconds + stop_timeout_s, self._terminate)
        self._deadline.daemon = True
        self._deadline.start()

    def _read(self) -> None:
        try:
            while chunk := self._process.stdout.read1(65536):
                # once full, the pipe is just drained until the process exits
                if self._feed(chunk):
                    threading.Thread(target=self._terminate, daemon=True).start()
        finally:
            self._finish()

    def _alive(self) -> bool:
        return self._process.poll() is None

    def _terminate(self) -> None:
        """SIGINT so pw-record closes cleanly; SIGKILL if it does not obey."""
        if self._process.poll() is None:
            self._process.send_signal(signal.SIGINT)
            try:
                self._process.wait(self._stop_timeout_s)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()

    def close(self) -> None:
        self._deadline.cancel()
        self._terminate()
        self._reader.join(self._stop_timeout_s)
        if not self._reader.is_alive():
            self._process.stdout.close()


class PipeWireRecorder:
    def __init__(
        self,
        pw_record: str = "pw-record",
        pactl: str = "pactl",
        max_seconds: float = MAX_RECORDING_S,
        stop_timeout_s: float = 3.0,
    ) -> None:
        self._pw_record = pw_record
        self._pactl = pactl
        self._max_seconds = max_seconds
        self._stop_timeout_s = stop_timeout_s
        self._session: _Session | None = None
        self._lock = threading.RLock()

    def _query(self, *args: str) -> str:
        try:
            return subprocess.run(
                [self._pactl, *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
                check=True,
                env={**os.environ, "LC_ALL": "C.UTF-8"},
            ).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError) as error:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, detail=str(error)) from error

    def devices(self) -> list[InputDevice]:
        """Audio inputs (without the output monitors), default first."""
        listing = self._query("--format=json", "list", "sources")
        default = self._query("get-default-source").strip()
        try:
            devices = [
                InputDevice(s["name"], s.get("description") or s["name"], s["name"] == default)
                for s in json.loads(listing)
                if not s["name"].endswith(".monitor")
                and (s.get("properties") or {}).get("device.class") != "monitor"
            ]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, detail=str(error)) from error
        return sorted(devices, key=lambda d: not d.is_default)

    def start(self, device_id: str | None, output: Path) -> None:
        with self._lock:
            if self._session and self._session.recording:
                raise DomainError(ErrorCode.ALREADY_RECORDING)
            target = []
            if device_id is not None:
                if device_id not in {d.id for d in self.devices()}:
                    raise DomainError(
                        ErrorCode.RECORDER_UNAVAILABLE, "error.microphone_unavailable"
                    )
                target = ["--target", device_id]
            self.cancel()  # drops a finished recording nobody collected
            command = [
                self._pw_record, "--raw", "--rate", str(MASTER_SAMPLE_RATE), "--channels", "1",
                "--format", "s16", "--latency", "50ms", *target, "-",
            ]  # fmt: skip
            try:
                session = _Session(command, output, self._max_seconds, self._stop_timeout_s)
            except OSError as error:
                raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, detail=str(error)) from error
            if not session.wait_start():
                session.close()
                raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, detail="pw-record exited without recording")
            self._session = session

    def status(self) -> RecordingStatus:
        session = self._session
        if session is None:
            return RecordingStatus(False, max_seconds=self._max_seconds)
        return session.status(self._max_seconds)

    def stop(self) -> Path:
        with self._lock:
            session, self._session = self._session, None
            if session is None:
                raise DomainError(ErrorCode.NOT_RECORDING)
            return session.save()

    def cancel(self) -> None:
        with self._lock:
            session, self._session = self._session, None
            if session:
                session.close()

    def close(self) -> None:
        self.cancel()
