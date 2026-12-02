"""History of generated speech and its audio at the requested speed."""

from pathlib import Path
from uuid import uuid4

from ..domain.models import ExportFormat, Generation, validate_speed
from ..ports import AudioConverter, GenerationRepository
from .destinations import DestinationPolicy
from .workspace import Download, Workspace, safe_name


class GenerationAudio:
    """The master is always 1.0×; the speed is applied to the preview, the download and the export."""

    def __init__(
        self,
        generations: GenerationRepository,
        converter: AudioConverter,
        destinations: DestinationPolicy,
        workspace: Workspace,
    ) -> None:
        self._generations = generations
        self._converter = converter
        self._destinations = destinations
        self._workspace = workspace

    def preview(self, generation_id: str, speed: float) -> Path:
        """WAV to play; another speed is rendered once and reused (Range requests)."""
        validate_speed(speed)
        master = self._generations.audio_path(generation_id)
        if speed == 1.0:
            return master
        cached = self._workspace.folder("previews") / f"{generation_id}-{speed:.4f}.wav"
        if not cached.is_file():
            self._converter.export(master, cached, ExportFormat.WAV, speed)
        return cached

    def download(self, generation_id: str, fmt: ExportFormat, speed: float) -> Download:
        validate_speed(speed)
        generation = self._generations.get(generation_id)
        path = self._workspace.folder("downloads") / f"{uuid4().hex}.{fmt.value}"
        self._converter.export(self._generations.audio_path(generation_id), path, fmt, speed)
        stamp = generation.created_at.astimezone().strftime("%Y-%m-%d %H-%M-%S")
        return Download(path, f"{safe_name(generation.voice_name, 'speech')} {stamp}.{fmt.value}")

    def export(self, generation_id: str, destination: str, fmt: ExportFormat, speed: float) -> Path:
        validate_speed(speed)
        master = self._generations.audio_path(generation_id)
        path = self._destinations.check(destination)
        self._converter.export(master, path, fmt, speed)
        return path

    def forget(self, generation_id: str) -> None:
        for cached in self._workspace.folder("previews").glob(f"{generation_id}-*.wav"):
            cached.unlink(missing_ok=True)


class History:
    def __init__(self, generations: GenerationRepository, audio: GenerationAudio) -> None:
        self._generations = generations
        self._audio = audio

    def list(self) -> list[Generation]:
        return self._generations.list()

    def get(self, generation_id: str) -> Generation:
        return self._generations.get(generation_id)

    def delete(self, generation_id: str) -> None:
        self._generations.delete(generation_id)  # validates the id before touching the cache
        self._audio.forget(generation_id)
