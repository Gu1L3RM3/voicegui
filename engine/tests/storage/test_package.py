import io
import json
import stat
import zipfile

import pytest

from voicegui.adapters.storage import ZipVoicePackager
from voicegui.domain.errors import DomainError, ErrorCode

packager = ZipVoicePackager()


@pytest.fixture
def manifest():
    return {
        "format": "voicegui-voice",
        "version": 1,
        "voice": {
            "name": "Ana", "language": "pt", "transcript": "Olá.", "duration_s": 4.0,
            "created_at": "2026-01-02T03:04:05+00:00", "consent_at": "2026-01-02T03:04:05+00:00",
            "source_filename": "a.mp3",
        },
    }


def build(tmp_path, members, name="p.voicegui", compression=zipfile.ZIP_DEFLATED):
    path = tmp_path / name
    with zipfile.ZipFile(path, "w", compression) as z:
        for member, data in members:
            z.writestr(member, data)
    return path


def package(tmp_path, manifest, wav, **extra):
    return build(tmp_path, [("manifest.json", json.dumps(manifest)), ("reference.wav", wav.read_bytes())], **extra)


def rejected(path, tmp_path):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    with pytest.raises(DomainError) as caught:
        packager.read(path, work)
    assert caught.value.code == ErrorCode.INVALID_PACKAGE
    assert list(work.iterdir()) == []


def test_round_trip(tmp_path, voice, wav):
    destination = tmp_path / "saida.voicegui"
    packager.write(voice(), wav, destination)
    with zipfile.ZipFile(destination) as z:
        assert sorted(z.namelist()) == ["manifest.json", "reference.wav"]
        data = json.loads(z.read("manifest.json"))
    assert (data["format"], data["version"]) == ("voicegui-voice", 1)
    assert sorted(data["voice"]) == sorted(
        ["name", "language", "transcript", "duration_s", "created_at", "consent_at", "source_filename"]
    )
    work = tmp_path / "work"
    work.mkdir()
    restored, reference = packager.read(destination, work)
    assert reference.parent == work and reference.read_bytes() == wav.read_bytes()
    original = voice()
    for field in ("name", "language", "transcript", "duration_s", "created_at", "consent_at", "source_filename"):
        assert getattr(restored, field) == getattr(original, field)


def test_write_failure_is_atomic(tmp_path, voice, wav):
    with pytest.raises(DomainError) as caught:
        packager.write(voice(), wav, tmp_path / "nao/existe/x.voicegui")
    assert caught.value.code == ErrorCode.EXPORT_FAILED
    destination = tmp_path / "out" / "x.voicegui"
    destination.parent.mkdir()
    destination.write_bytes(b"antigo")
    with pytest.raises(DomainError):
        packager.write(voice(), tmp_path / "sumiu.wav", destination)
    assert destination.read_bytes() == b"antigo"
    assert list(destination.parent.iterdir()) == [destination]


def test_not_a_zip(tmp_path):
    (tmp_path / "x").write_bytes(b"this is not a zip")
    rejected(tmp_path / "x", tmp_path)
    rejected(tmp_path / "nao-existe", tmp_path)


@pytest.mark.parametrize("extra", ["../evil", "/etc/passwd", "other.txt", "dir/", "Reference.wav"])
def test_unexpected_members_are_rejected(tmp_path, manifest, wav, extra):
    path = build(
        tmp_path,
        [("manifest.json", json.dumps(manifest)), ("reference.wav", wav.read_bytes()), (extra, b"x")],
    )
    rejected(path, tmp_path)
    assert not (tmp_path / "evil").exists()


def test_missing_member(tmp_path, manifest):
    rejected(build(tmp_path, [("manifest.json", json.dumps(manifest))]), tmp_path)


def test_duplicate_member(tmp_path, manifest, wav):
    with pytest.warns(UserWarning):
        path = build(
            tmp_path,
            [("manifest.json", json.dumps(manifest)), ("reference.wav", wav.read_bytes()), ("reference.wav", b"")],
        )
    rejected(path, tmp_path)


def test_oversized_member_is_rejected(tmp_path, manifest):
    huge = bytes(21 * 1024 * 1024)
    path = build(tmp_path, [("manifest.json", json.dumps(manifest)), ("reference.wav", huge)])
    assert path.stat().st_size < 1024 * 1024  # zip bomb: compresses well
    rejected(path, tmp_path)


def test_oversized_manifest_is_rejected(tmp_path, manifest, wav):
    manifest["lixo"] = "x" * 200_000
    rejected(package(tmp_path, manifest, wav), tmp_path)


def test_lying_header_size_is_rejected(tmp_path, manifest, wav):
    path = package(tmp_path, manifest, wav, compression=zipfile.ZIP_STORED)
    raw = bytearray(path.read_bytes())
    index = raw.rindex(b"PK\x01\x02")  # central directory entry of reference.wav
    raw[index + 24 : index + 28] = (10).to_bytes(4, "little")
    path.write_bytes(raw)
    rejected(path, tmp_path)


def test_unsupported_compression_is_rejected(tmp_path, manifest, wav):
    rejected(package(tmp_path, manifest, wav, compression=zipfile.ZIP_BZIP2), tmp_path)


def test_symlink_member_is_rejected(tmp_path, manifest):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        info = zipfile.ZipInfo("reference.wav")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    (tmp_path / "p").write_bytes(buffer.getvalue())
    rejected(tmp_path / "p", tmp_path)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("format", "other"), ("version", 2), ("version", "1"), ("version", True), ("voice", []),
    ],
)
def test_bad_manifest_header(tmp_path, manifest, wav, key, value):
    manifest[key] = value
    rejected(package(tmp_path, manifest, wav), tmp_path)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("name", "   "), ("name", "x" * 61), ("name", 3), ("language", "xx"), ("transcript", ""),
        ("transcript", "a" * 10_001), ("duration_s", "4"), ("created_at", "ontem"), ("consent_at", None),
        ("consent_at", "2026-01-02T03:04:05"), ("source_filename", None),
    ],
)
def test_bad_manifest_fields(tmp_path, manifest, wav, key, value):
    manifest["voice"][key] = value
    rejected(package(tmp_path, manifest, wav), tmp_path)


@pytest.mark.parametrize("data", [b"{", b"[]", b"\xff", b"[" * 60_000])
def test_unparseable_manifest(tmp_path, wav, data):
    rejected(build(tmp_path, [("manifest.json", data), ("reference.wav", wav.read_bytes())]), tmp_path)


@pytest.mark.parametrize(
    "options",
    [dict(seconds=1.0), dict(seconds=40.0, rate=8000), dict(channels=2), dict(width=3), dict(rate=1000)],
)
def test_bad_reference_audio(tmp_path, manifest, wav_factory, options):
    rejected(package(tmp_path, manifest, wav_factory(tmp_path / "bad.wav", **options)), tmp_path)


def test_truncated_or_fake_wav(tmp_path, manifest, wav):
    cut = tmp_path / "cut.wav"
    cut.write_bytes(wav.read_bytes()[:1000])
    rejected(package(tmp_path, manifest, cut), tmp_path)
    cut.write_bytes(b"RIFF....lixo")
    rejected(package(tmp_path, manifest, cut), tmp_path)
