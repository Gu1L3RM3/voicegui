"""Wires the use cases and adapters. This is the only module that knows both."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from .adapters.media import FfmpegConverter, PipeWireRecorder, SoundDeviceRecorder, WavPeakAnalyzer
from .adapters.storage import (
    FsGenerationRepository,
    FsSourceRepository,
    FsVoiceRepository,
    ZipVoicePackager,
    directory_size,
)
from .adapters.transcribe.whisper import FasterWhisperTranscriber
from .application.destinations import DestinationPolicy
from .application.history import GenerationAudio, History
from .application.recording import RecordingService
from .application.sources import CreateSource, TranscribeSegment
from .application.synthesis import SpeechSynthesizer, SynthesisJobs
from .application.system import Diagnose, StorageUsage
from .application.voices import CreateVoice, ImportVoice, VoiceLibrary, VoicePackages
from .application.workspace import Workspace
from .settings import WINDOWS, Settings


@dataclass
class Container:
    settings: Settings
    workspace: Workspace
    sources: FsSourceRepository
    voices: VoiceLibrary
    create_source: CreateSource
    transcribe: TranscribeSegment
    recording: RecordingService
    create_voice: CreateVoice
    import_voice: ImportVoice
    voice_packages: VoicePackages
    jobs: SynthesisJobs
    history: History
    generation_audio: GenerationAudio
    diagnose: Diagnose
    storage: StorageUsage
    engine: object

    def close(self) -> None:
        self.jobs.close()
        self.recording.close()
        self.engine.close()


def build_container(settings: Settings) -> Container:
    data = settings.data_dir
    data.mkdir(parents=True, exist_ok=True)
    workspace = Workspace(data / "tmp")
    workspace.clear()
    workspace.root.mkdir(parents=True)
    sources = FsSourceRepository(data / "sources")
    sources.clear()
    voice_repo = FsVoiceRepository(data / "voices")
    generation_repo = FsGenerationRepository(data / "generations")
    converter = FfmpegConverter()
    analyzer = WavPeakAnalyzer()

    if settings.fake:
        from .adapters.fake import FakeProbe, FakeRecorder, FakeTranscriber, FakeTtsEngine

        recorder = FakeRecorder()
        transcriber = FakeTranscriber()
        engine = FakeTtsEngine()
        probe = FakeProbe()
    else:
        from .adapters.system.probe import SystemProbe
        from .adapters.tts import QwenWorkerEngine

        recorder = SoundDeviceRecorder() if WINDOWS else PipeWireRecorder()
        transcriber = FasterWhisperTranscriber()
        engine = QwenWorkerEngine(
            settings.worker_python, settings.worker_dir, settings.idle_timeout_s
        )
        probe = SystemProbe(
            settings.worker_python,
            recorder,
            transcriber,
            recorder_tool=None if WINDOWS else "pw-record",
            windows=WINDOWS,
        )

    new_id = lambda: uuid4().hex
    clock = lambda: datetime.now(UTC)
    destination = DestinationPolicy(data)
    create_source = CreateSource(converter, analyzer, sources, workspace, new_id)
    voices = VoiceLibrary(voice_repo)
    generation_audio = GenerationAudio(generation_repo, converter, destination, workspace)
    synthesizer = SpeechSynthesizer(engine, analyzer, generation_repo, new_id, clock)

    return Container(
        settings=settings,
        workspace=workspace,
        sources=sources,
        voices=voices,
        create_source=create_source,
        transcribe=TranscribeSegment(sources, converter, transcriber, workspace),
        recording=RecordingService(recorder, create_source, workspace, new_id, clock),
        create_voice=CreateVoice(
            sources, voice_repo, converter, analyzer, workspace, new_id, clock
        ),
        import_voice=ImportVoice(
            voice_repo, ZipVoicePackager(), analyzer, converter, workspace, new_id
        ),
        voice_packages=VoicePackages(
            voice_repo, ZipVoicePackager(), destination, workspace
        ),
        jobs=SynthesisJobs(
            voice_repo, synthesizer, workspace, new_id, clock, lambda: secrets.randbelow(2**31)
        ),
        history=History(generation_repo, generation_audio),
        generation_audio=generation_audio,
        diagnose=Diagnose(probe, engine, settings.fake),
        storage=StorageUsage(
            data, data / "voices", data / "generations", directory_size
        ),
        engine=engine,
    )
