import zipfile

import pytest

from voicegui.application.destinations import DestinationPolicy
from voicegui.application.voices import CreateVoice, ImportVoice, VoiceLibrary, VoicePackages
from voicegui.domain.errors import ErrorCode
from voicegui.domain.models import Language, Segment


@pytest.fixture
def create(world):
    use_case = CreateVoice(
        world.sources, world.voices, world.converter, world.analyzer, world.workspace, world.ids, world.now
    )
    source = world.create_source().execute(world.audio(("speech", 10)), "original.wav")

    def run(**changes):
        values = dict(
            source_id=source.id, segment=Segment(1, 7), name="  Ana  ", language=Language.PT,
            transcript="  Olá, mundo.  ", consent=True,
        )
        return use_case.execute(**{**values, **changes})

    return run


@pytest.fixture
def packages(world):
    return VoicePackages(world.voices, world.packager, DestinationPolicy(world.root / "dados"), world.workspace)


@pytest.fixture
def importer(world):
    return ImportVoice(world.voices, world.packager, world.analyzer, world.converter, world.workspace, world.ids)


def test_create_voice(world, create):
    voice = create()
    assert world.voices.get(voice.id) == voice
    assert (voice.name, voice.transcript, voice.source_filename) == ("Ana", "Olá, mundo.", "original.wav")
    assert voice.duration_s == pytest.approx(6.5, abs=0.01)
    assert voice.created_at == voice.consent_at and voice.created_at.tzinfo
    assert len(voice.peaks) == 400
    assert world.leftovers() == []


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"consent": False}, ErrorCode.CONSENT_REQUIRED),
        ({"name": "  "}, ErrorCode.INVALID_NAME),
        ({"transcript": " \n"}, ErrorCode.EMPTY_TRANSCRIPT),
        ({"transcript": "a" * 10_001}, ErrorCode.TEXT_TOO_LONG),
        ({"segment": Segment(8, 12)}, ErrorCode.SEGMENT_INVALID),
        ({"source_id": "f" * 32}, ErrorCode.SOURCE_NOT_FOUND),
    ],
)
def test_create_voice_rules(world, create, code_of, changes, code):
    assert code_of(lambda: create(**changes)) == code
    assert world.voices.list() == []


def test_library_rename_and_delete(world, create, code_of):
    library = VoiceLibrary(world.voices)
    voice = create()
    assert library.rename(voice.id, "  Bia ").name == "Bia"
    assert code_of(lambda: library.rename(voice.id, "x" * 61)) == ErrorCode.INVALID_NAME
    assert [v.name for v in library.list()] == ["Bia"]
    assert library.audio_path(voice.id).is_file()
    library.delete(voice.id)
    assert code_of(lambda: library.get(voice.id)) == ErrorCode.VOICE_NOT_FOUND


def test_save_and_import_package(world, create, packages, importer):
    original = create()
    destination = world.root / "ana.voicegui"
    assert packages.save(original.id, str(destination)) == destination
    first = importer.execute(destination)
    second = importer.execute(destination)
    assert [first.name, second.name] == ["Ana (2)", "Ana (3)"]
    assert len({original.id, first.id, second.id}) == 3
    assert (first.transcript, first.consent_at, first.created_at) == (
        original.transcript, original.consent_at, original.created_at,
    )
    assert first.peaks == pytest.approx(original.peaks)
    assert first.duration_s == pytest.approx(original.duration_s)
    assert world.leftovers() == []


def test_import_keeps_the_name_when_free_and_fits_the_suffix(world, create, packages, importer):
    voice = create(name="n" * 60)
    packages.save(voice.id, str(world.root / "p.voicegui"))
    assert importer.execute(world.root / "p.voicegui").name == "n" * 56 + " (2)"
    VoiceLibrary(world.voices).delete(voice.id)
    for other in world.voices.list():
        world.voices.delete(other.id)
    assert importer.execute(world.root / "p.voicegui").name == "n" * 60


def test_temporary_package_for_download(create, packages):
    download = packages.temporary(create(name="Zé / Maria: *teste*").id)
    assert download.filename == "Zé Maria teste.voicegui"
    assert zipfile.is_zipfile(download.path)
    download.discard()
    assert not download.path.exists()


@pytest.mark.parametrize("bad", ["relative.voicegui", "", "/", "/does/not/exist/x.voicegui", "/tmp/\x00x"])
def test_bad_destinations(create, packages, code_of, bad):
    voice = create()
    assert code_of(lambda: packages.save(voice.id, bad)) == ErrorCode.EXPORT_FAILED


def test_destination_inside_the_data_folder_is_refused(world, create, packages, code_of):
    voice = create()
    (world.root / "dados").mkdir()
    (world.root / "atalho").symlink_to(world.root / "dados")
    for destination in (world.root / "dados/x.voicegui", world.root / "atalho/x.voicegui"):
        assert code_of(lambda: packages.save(voice.id, str(destination))) == ErrorCode.EXPORT_FAILED
