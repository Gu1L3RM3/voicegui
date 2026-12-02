import json
import logging

import pytest

from voicegui.adapters.storage import (
    FsGenerationRepository,
    FsSourceRepository,
    FsVoiceRepository,
    directory_size,
)
from voicegui.domain.errors import DomainError, ErrorCode

BAD_IDS = ["", "..", "../x", "a/b", "A" * 32, "g" * 32, "a" * 31, "a" * 33, "a" * 32 + "\n", ".tmp-x"]


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


@pytest.fixture
def voices(tmp_path):
    return FsVoiceRepository(tmp_path / "voices")


def test_voice_round_trip_and_layout(voices, voice, wav, tmp_path):
    v = voice()
    voices.add(v, wav)
    assert voices.get(v.id) == v
    folder = tmp_path / "voices" / v.id
    assert sorted(p.name for p in folder.iterdir()) == ["reference.wav", "voice.json"]
    assert voices.reference_path(v.id) == folder / "reference.wav"
    assert (folder / "reference.wav").read_bytes() == wav.read_bytes()
    assert wav.exists()
    assert [p.name for p in (tmp_path / "voices").iterdir()] == [v.id]


def test_survives_a_restart(voices, voice, wav, tmp_path):
    voices.add(voice(), wav)
    assert FsVoiceRepository(tmp_path / "voices").list() == [voice()]


def test_lists_newest_first(voices, voice, wav):
    for n in (2, 3, 1):
        voices.add(voice(n), wav)
    assert [v.name for v in voices.list()] == ["Voice 3", "Voice 2", "Voice 1"]


def test_rename(voices, voice, wav):
    voices.add(voice(), wav)
    assert voices.rename(voice().id, "Novo").name == "Novo"
    assert voices.get(voice().id).name == "Novo"


def test_delete(voices, voice, wav, tmp_path):
    voices.add(voice(), wav)
    voices.delete(voice().id)
    assert voices.list() == [] and list((tmp_path / "voices").iterdir()) == []
    assert code_of(lambda: voices.delete(voice().id)) == ErrorCode.VOICE_NOT_FOUND


@pytest.mark.parametrize("bad", BAD_IDS)
def test_invalid_ids_are_not_found(voices, bad, tmp_path):
    (tmp_path / "x").mkdir()
    for operation in (voices.get, voices.delete, voices.reference_path, lambda i: voices.rename(i, "n")):
        assert code_of(lambda: operation(bad)) == ErrorCode.VOICE_NOT_FOUND
    assert (tmp_path / "x").exists()


def test_add_with_invalid_id_writes_nothing(voices, voice, wav, tmp_path):
    with pytest.raises(DomainError):
        voices.add(voice(id="../evil"), wav)
    assert not (tmp_path / "evil").exists()


def test_failed_add_leaves_no_trace(voices, voice, tmp_path):
    with pytest.raises(OSError):
        voices.add(voice(), tmp_path / "nao-existe.wav")
    assert voices.list() == [] and list((tmp_path / "voices").iterdir()) == []


@pytest.mark.parametrize(
    "damage",
    [
        lambda d: (d / "voice.json").write_text("{", "utf-8"),
        lambda d: (d / "voice.json").write_text("[]", "utf-8"),
        lambda d: (d / "voice.json").write_text('{"id": 1}', "utf-8"),
        lambda d: (d / "voice.json").write_bytes(b"\xff\xfe"),
        lambda d: (d / "voice.json").unlink(),
        lambda d: (d / "reference.wav").unlink(),
        lambda d: (d / "voice.json").write_text(
            json.dumps({**json.loads((d / "voice.json").read_text("utf-8")), "id": "f" * 32}), "utf-8"
        ),
    ],
)
def test_corrupt_entries_are_skipped_and_logged(voices, voice, wav, tmp_path, caplog, damage):
    voices.add(voice(1), wav)
    voices.add(voice(2), wav)
    damage(tmp_path / "voices" / voice(1).id)
    with caplog.at_level(logging.WARNING):
        assert [v.id for v in voices.list()] == [voice(2).id]
    assert voice(1).id in caplog.text
    assert code_of(lambda: voices.get(voice(1).id)) == ErrorCode.VOICE_NOT_FOUND
    voices.delete(voice(1).id)  # a broken entry can still be deleted


def test_leftovers_of_interrupted_writes_are_removed(tmp_path):
    (tmp_path / "voices/.tmp-abc").mkdir(parents=True)
    (tmp_path / "voices/.trash-def").mkdir()
    assert FsVoiceRepository(tmp_path / "voices").list() == []
    assert list((tmp_path / "voices").iterdir()) == []


def test_generations(tmp_path, generation, wav):
    repo = FsGenerationRepository(tmp_path / "generations")
    repo.add(generation(1), wav)
    repo.add(generation(2), wav)
    assert repo.list() == [generation(2), generation(1)]
    assert repo.audio_path(generation(1).id).name == "audio.wav"
    repo.delete(generation(1).id)
    assert code_of(lambda: repo.get(generation(1).id)) == ErrorCode.GENERATION_NOT_FOUND


def test_sources_and_clear(tmp_path, source, wav):
    repo = FsSourceRepository(tmp_path / "sources")
    repo.add(source, wav)
    assert repo.get(source.id) == source
    assert repo.audio_path(source.id).is_file()
    (tmp_path / "sources/solto.bin").write_bytes(b"x")
    repo.clear()
    assert list((tmp_path / "sources").iterdir()) == []
    assert code_of(lambda: repo.get(source.id)) == ErrorCode.SOURCE_NOT_FOUND
    repo.add(source, wav)
    repo.delete(source.id)
    assert code_of(lambda: repo.audio_path(source.id)) == ErrorCode.SOURCE_NOT_FOUND


def test_directory_size(tmp_path):
    (tmp_path / "a/b").mkdir(parents=True)
    (tmp_path / "a/x").write_bytes(b"123")
    (tmp_path / "a/b/y").write_bytes(b"12345")
    (tmp_path / "a/link").symlink_to("/etc/hostname")
    assert directory_size(tmp_path / "a") == 8
    assert directory_size(tmp_path / "nada") == 0
