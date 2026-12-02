import pytest

from voicegui.adapters.fake import FakeProbe, FakeRecorder, FakeTtsEngine
from voicegui.adapters.storage import directory_size
from voicegui.application.recording import RecordingService
from voicegui.application.system import Diagnose, StorageUsage
from voicegui.domain.errors import ErrorCode
from voicegui.domain.models import EngineState


@pytest.fixture
def clock():
    return [0.0]


@pytest.fixture
def service(world, clock):
    recorder = FakeRecorder(min_seconds=0, clock=lambda: clock[0])
    return RecordingService(recorder, world.create_source(), world.workspace, world.ids, world.now)


def test_recording_becomes_a_source(world, service, clock):
    assert service.devices()
    assert service.start(None).recording
    clock[0] = 5
    assert service.status().elapsed_s == 5
    source = service.stop()
    assert source.filename.startswith("Recording ") and source.filename.endswith(".wav")
    assert source.duration_s == pytest.approx(5, abs=0.01)
    assert world.sources.get(source.id) == source
    assert world.leftovers() == [] and not service.status().recording


def test_automatic_stop_still_yields_a_source(service, clock):
    service.start(None)
    clock[0] = 90
    assert not service.status().recording
    assert service.stop().duration_s == pytest.approx(60, abs=0.01)


def test_too_short_recording_is_rejected_and_cleaned(world, service, clock, code_of):
    service.start(None)
    clock[0] = 1
    assert code_of(service.stop) == ErrorCode.AUDIO_TOO_SHORT
    assert world.leftovers() == []


def test_cancel(service, code_of):
    service.start(None)
    assert not service.cancel().recording
    assert code_of(service.stop) == ErrorCode.NOT_RECORDING


def test_diagnostics():
    report = Diagnose(FakeProbe(), FakeTtsEngine(), fake=True).execute()
    assert report.fake and report.engine_state == EngineState.UNLOADED
    assert len(report.checks) == 6


def test_storage_usage(world):
    world.add_voice()
    usage = StorageUsage(world.root, world.root / "voices", world.root / "generations", directory_size).execute()
    assert usage.path == str(world.root)
    assert usage.voices_bytes > 100_000 and usage.generations_bytes == 0
