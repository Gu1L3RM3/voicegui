import pytest

from voicegui.application.destinations import DestinationPolicy
from voicegui.application.history import GenerationAudio, History
from voicegui.application.wav import read_wav, write_wav
from voicegui.domain.errors import ErrorCode
from voicegui.domain.models import ExportFormat, Generation, Language


@pytest.fixture
def generation(world, signal_parts):
    write_wav(world.root / "m.wav", signal_parts(("speech", 3)), 48_000)
    item = Generation(
        id=world.ids(), voice_id="a" * 32, voice_name="Ana Clara!", text="Oi", language=Language.PT, seed=1,
        duration_s=3.0, created_at=world.now(), peaks=(1.0,),
    )
    world.generations.add(item, world.root / "m.wav")
    return item


@pytest.fixture
def audio(world):
    return GenerationAudio(world.generations, world.converter, DestinationPolicy(world.root / "dados"), world.workspace)


def seconds(path):
    samples, rate = read_wav(path)
    return len(samples) / rate


def test_preview_at_normal_speed_is_the_master(world, audio, generation):
    assert audio.preview(generation.id, 1.0) == world.generations.audio_path(generation.id)


def test_preview_with_speed_is_rendered_once(world, audio, generation):
    path = audio.preview(generation.id, 1.5)
    assert seconds(path) == pytest.approx(2, rel=0.03)
    stamp = path.stat().st_mtime_ns
    assert audio.preview(generation.id, 1.5) == path and path.stat().st_mtime_ns == stamp
    assert audio.preview(generation.id, 0.75) != path
    assert seconds(world.generations.audio_path(generation.id)) == 3


def test_download(audio, generation):
    download = audio.download(generation.id, ExportFormat.MP3, 1.25)
    stamp = generation.created_at.astimezone().strftime("%Y-%m-%d %H-%M-%S")
    assert download.filename == f"Ana Clara {stamp}.mp3"
    assert download.path.suffix == ".mp3" and download.path.stat().st_size > 0
    download.discard()
    assert not download.path.exists()


def test_export_to_a_file(world, audio, generation):
    destination = world.root / "minha fala.wav"
    assert audio.export(generation.id, str(destination), ExportFormat.WAV, 1.5) == destination
    assert seconds(destination) == pytest.approx(2, rel=0.03)


def test_errors(world, audio, generation, code_of):
    assert code_of(lambda: audio.preview(generation.id, 2.0)) == ErrorCode.INVALID_SPEED
    assert code_of(lambda: audio.download(generation.id, ExportFormat.WAV, 0.1)) == ErrorCode.INVALID_SPEED
    assert code_of(
        lambda: audio.export(generation.id, "rel.wav", ExportFormat.WAV, 1.0)
    ) == ErrorCode.EXPORT_FAILED
    assert code_of(lambda: audio.preview("f" * 32, 1.5)) == ErrorCode.GENERATION_NOT_FOUND
    assert world.leftovers() == []


def test_history_delete_removes_cached_previews(world, audio, generation, code_of):
    history = History(world.generations, audio)
    assert history.list() == [generation] and history.get(generation.id) == generation
    preview = audio.preview(generation.id, 1.5)
    history.delete(generation.id)
    assert not preview.exists() and history.list() == []
    assert code_of(lambda: history.delete(generation.id)) == ErrorCode.GENERATION_NOT_FOUND
