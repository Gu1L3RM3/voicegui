"""Recording through PortAudio (`sounddevice`): the Windows recorder, where there is no PipeWire.

Only the default host API is used (MME on Windows): it converts any microphone to 48 kHz mono for us.
"""

import logging
import threading
from pathlib import Path
from types import ModuleType

from ...domain.errors import DomainError, ErrorCode
from ...domain.models import MASTER_SAMPLE_RATE, MAX_RECORDING_S, InputDevice, RecordingStatus
from .recorder import _Capture

log = logging.getLogger(__name__)

_UNAVAILABLE = "error.recorder_unavailable.windows"
# Windows pseudo-device that just follows the default: listing it would show the microphone twice.
_MAPPER_PREFIX = "Microsoft Sound Mapper"


def _unavailable(error: Exception) -> DomainError:
    return DomainError(ErrorCode.RECORDER_UNAVAILABLE, _UNAVAILABLE, detail=str(error))


class _StreamSession(_Capture):
    """An input stream and the audio it delivered. PortAudio calls `_callback` on its own thread."""

    def __init__(
        self, sd: ModuleType, device: int | None, output: Path, max_seconds: float, stop_timeout_s: float
    ):
        super().__init__(output, max_seconds, stop_timeout_s)
        self._sd = sd
        self._stream = sd.RawInputStream(
            samplerate=MASTER_SAMPLE_RATE,
            channels=1,
            dtype="int16",
            device=device,
            callback=self._callback,
            finished_callback=self._finish,
        )
        self._stream.start()
        # clock limit, in case the audio stops arriving
        self._deadline = threading.Timer(max_seconds + stop_timeout_s, self._stop_stream)
        self._deadline.daemon = True
        self._deadline.start()

    def _callback(self, data, frames, time_info, status) -> None:
        if self._feed(bytes(data)):
            raise self._sd.CallbackStop

    def _alive(self) -> bool:
        return bool(self._stream.active)

    def _stop_stream(self) -> None:
        try:
            self._stream.stop()
        except Exception as error:  # the device may have disappeared
            log.warning("could not stop the input stream: %s", error)
        self._finish()

    def close(self) -> None:
        self._deadline.cancel()
        self._stop_stream()
        try:
            self._stream.close()
        except Exception as error:
            log.warning("could not close the input stream: %s", error)


class SoundDeviceRecorder:
    def __init__(
        self,
        max_seconds: float = MAX_RECORDING_S,
        stop_timeout_s: float = 3.0,
        backend: ModuleType | None = None,
    ) -> None:
        self._max_seconds = max_seconds
        self._stop_timeout_s = stop_timeout_s
        self._backend = backend
        self._session: _StreamSession | None = None
        self._lock = threading.RLock()

    def _sd(self) -> ModuleType:
        """Imported on first use: a missing PortAudio must not stop the engine from starting."""
        if self._backend is None:
            try:
                import sounddevice
            except (ImportError, OSError) as error:
                raise _unavailable(error) from error
            self._backend = sounddevice
        return self._backend

    def _inputs(self) -> list[tuple[int, InputDevice]]:
        sd = self._sd()
        try:
            hostapi = sd.default.hostapi
            default = sd.default.device[0]
            listing = list(sd.query_devices())
        except Exception as error:
            raise _unavailable(error) from error
        inputs: list[tuple[int, InputDevice]] = []
        seen: set[str] = set()
        for index, device in enumerate(listing):
            name = str(device.get("name") or "").strip()
            if (
                device.get("hostapi") != hostapi
                or (device.get("max_input_channels") or 0) < 1
                or not name
                or name.startswith(_MAPPER_PREFIX)
                or name in seen  # the name is the id: the first one wins
            ):
                continue
            seen.add(name)
            inputs.append(
                (device.get("index", index), InputDevice(name, name, device.get("index", index) == default))
            )
        return sorted(inputs, key=lambda item: not item[1].is_default)

    def devices(self) -> list[InputDevice]:
        """Audio inputs, default first."""
        return [device for _, device in self._inputs()]

    def start(self, device_id: str | None, output: Path) -> None:
        with self._lock:
            if self._session and self._session.recording:
                raise DomainError(ErrorCode.ALREADY_RECORDING)
            index = None
            if device_id is not None:
                matches = [i for i, device in self._inputs() if device.id == device_id]
                if not matches:
                    raise DomainError(ErrorCode.RECORDER_UNAVAILABLE, "error.microphone_unavailable")
                index = matches[0]
            sd = self._sd()
            self.cancel()  # drops a finished recording nobody collected
            try:
                session = _StreamSession(sd, index, output, self._max_seconds, self._stop_timeout_s)
            except Exception as error:  # PortAudioError, invalid device, no permission
                raise _unavailable(error) from error
            if not session.wait_start():
                session.close()
                raise DomainError(
                    ErrorCode.RECORDER_UNAVAILABLE, _UNAVAILABLE, detail="the stream ended without audio"
                )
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
