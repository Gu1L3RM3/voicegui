"""Record from the microphone and turn the recording into a Source."""

from collections.abc import Callable
from datetime import datetime

from ..domain.models import InputDevice, RecordingStatus, Source
from ..ports import Recorder
from .sources import CreateSource
from .workspace import Workspace


class RecordingService:
    def __init__(
        self,
        recorder: Recorder,
        create_source: CreateSource,
        workspace: Workspace,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._recorder = recorder
        self._create_source = create_source
        self._workspace = workspace
        self._new_id = new_id
        self._clock = clock

    def devices(self) -> list[InputDevice]:
        return self._recorder.devices()

    def status(self) -> RecordingStatus:
        return self._recorder.status()

    def start(self, device_id: str | None) -> RecordingStatus:
        output = self._workspace.folder("recordings") / f"{self._new_id()}.wav"
        self._recorder.start(device_id, output)
        return self._recorder.status()

    def stop(self) -> Source:
        recording = self._recorder.stop()
        try:
            stamp = self._clock().astimezone().strftime("%d-%m-%Y %H-%M-%S")
            return self._create_source.execute(recording, f"Recording {stamp}.wav")
        finally:
            recording.unlink(missing_ok=True)

    def cancel(self) -> RecordingStatus:
        self._recorder.cancel()
        return self._recorder.status()

    def close(self) -> None:
        self._recorder.close()
