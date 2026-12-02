import wave

import numpy as np
import pytest

from voicegui.adapters.media import FfmpegConverter
from voicegui.application.wav import read_wav
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import ExportFormat, Segment

converter = FfmpegConverter()


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


ENCODERS = {
    "wav": [], "mp3": ["-c:a", "libmp3lame"], "m4a": ["-c:a", "aac"], "aac": ["-c:a", "aac"],
    "ogg": ["-c:a", "libvorbis"], "opus": ["-c:a", "libopus"], "flac": [], "webm": ["-c:a", "libopus"],
    "aiff": [], "aif": ["-f", "aiff"], "wma": ["-c:a", "wmav2"], "mp4": ["-c:a", "aac"], "mkv": ["-c:a", "flac"],
}


@pytest.mark.parametrize("extension", sorted(ENCODERS))
def test_decodes_every_input_format_to_the_master_wav(tmp_path, ffmpeg, tone_wav, extension):
    source = tmp_path / f"in with space.{extension.upper() if extension == 'mp3' else extension}"
    ffmpeg("-i", tone_wav(4, 44_100), "-ac", "2", *ENCODERS[extension], source)
    info = converter.decode(source, tmp_path / "out.wav")
    assert (info.sample_rate, info.channels) == (48_000, 1)
    assert info.duration_s == pytest.approx(4, abs=0.2)
    with wave.open(str(tmp_path / "out.wav")) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48_000, 1, 2)
    assert converter.probe(source).channels == 2


def test_video_stream_is_ignored(tmp_path, ffmpeg, tone_wav):
    ffmpeg("-f", "lavfi", "-i", "color=size=32x32:duration=4", "-i", tone_wav(4), "-shortest", tmp_path / "v.mp4")
    assert converter.decode(tmp_path / "v.mp4", tmp_path / "o.wav").channels == 1


def test_video_without_audio_is_invalid(tmp_path, ffmpeg):
    ffmpeg("-f", "lavfi", "-i", "color=size=32x32:duration=4", tmp_path / "mudo.mp4")
    assert code_of(lambda: converter.decode(tmp_path / "mudo.mp4", tmp_path / "o.wav")) == ErrorCode.INVALID_AUDIO


@pytest.mark.parametrize("data", [b"", b"none of this is audio" * 100])
def test_garbage_is_invalid_audio(tmp_path, data):
    (tmp_path / "x.mp3").write_bytes(data)
    for operation in (lambda: converter.probe(tmp_path / "x.mp3"),
                      lambda: converter.decode(tmp_path / "x.mp3", tmp_path / "o.wav")):
        assert code_of(operation) == ErrorCode.INVALID_AUDIO
    assert not (tmp_path / "o.wav").exists()


@pytest.mark.parametrize("name", ["x.txt", "x.m3u8", "x", "x.wav.exe"])
def test_unknown_extension_is_unsupported(tmp_path, tone_wav, name):
    (tmp_path / name).write_bytes(tone_wav().read_bytes())
    assert code_of(lambda: converter.decode(tmp_path / name, tmp_path / "o.wav")) == ErrorCode.UNSUPPORTED_FORMAT


@pytest.mark.parametrize(
    "content",
    [
        "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n{target}\n#EXT-X-ENDLIST\n",
        "ffconcat version 1.0\nfile '{target}'\n",
        "[playlist]\nFile1={target}\n",
        '<?xml version="1.0"?><MPD></MPD>',
        "﻿  \n#EXTM3U\n{target}\n",
    ],
)
def test_playlists_disguised_as_audio_are_rejected(tmp_path, tone_wav, content):
    (tmp_path / "x.mp3").write_text(content.format(target=tone_wav()), "utf-8")
    for operation in (lambda: converter.probe(tmp_path / "x.mp3"),
                      lambda: converter.decode(tmp_path / "x.mp3", tmp_path / "o.wav")):
        assert code_of(operation) in (ErrorCode.UNSUPPORTED_FORMAT, ErrorCode.INVALID_AUDIO)
    assert not (tmp_path / "o.wav").exists()


def test_demuxers_are_restricted(tmp_path, ffmpeg, tone_wav):
    """Even with a valid extension, a container outside the list is not opened."""
    ffmpeg("-i", tone_wav(), "-f", "au", tmp_path / "x.wav")
    assert code_of(lambda: converter.decode(tmp_path / "x.wav", tmp_path / "o.wav")) == ErrorCode.INVALID_AUDIO


def test_decoding_is_capped_just_above_the_source_limit(tmp_path, ffmpeg):
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "700", tmp_path / "long.flac")
    assert converter.probe(tmp_path / "long.flac").duration_s == pytest.approx(700, abs=1)
    info = converter.decode(tmp_path / "long.flac", tmp_path / "o.wav")
    assert 600 < info.duration_s <= 601.01


def test_size_limit(tmp_path, tone_wav):
    small = FfmpegConverter(max_input_bytes=1000)
    assert code_of(lambda: small.decode(tone_wav(), tmp_path / "o.wav")) == ErrorCode.FILE_TOO_LARGE


def test_time_limit(tmp_path, tone_wav):
    slow = tmp_path / "lento"
    slow.write_text("#!/bin/sh\nexec sleep 30\n")
    slow.chmod(0o755)
    hurried = FfmpegConverter(ffmpeg=str(slow), ffprobe=str(slow), timeout_s=0.3)
    assert code_of(lambda: hurried.decode(tone_wav(), tmp_path / "o.wav")) == ErrorCode.TIMEOUT


def test_missing_ffmpeg(tmp_path, tone_wav):
    broken = FfmpegConverter(ffmpeg="/does/not/exist", ffprobe="/does/not/exist")
    assert code_of(lambda: broken.probe(tone_wav())) == ErrorCode.FFMPEG_MISSING
    assert code_of(lambda: broken.export(tone_wav(), tmp_path / "o.mp3", ExportFormat.MP3)) == ErrorCode.FFMPEG_MISSING


def test_prepare_reference_cuts_normalises_and_adds_silence(tmp_path, tone_wav):
    source = tone_wav(10, amp=0.02)
    info = converter.prepare_reference(source, Segment(2, 7), tmp_path / "ref.wav")
    samples, rate = read_wav(tmp_path / "ref.wav")
    assert rate == 48_000 and info.duration_s == pytest.approx(5.5, abs=0.01)
    assert len(samples) / rate == pytest.approx(5.5, abs=0.01)
    assert not samples[-int(0.5 * rate):].any()
    assert 20 * np.log10(np.sqrt(np.mean(samples[: 5 * rate] ** 2))) == pytest.approx(-21, abs=0.5)


def test_prepare_reference_outside_the_audio(tmp_path, tone_wav):
    assert code_of(
        lambda: converter.prepare_reference(tone_wav(4), Segment(5, 9), tmp_path / "r.wav")
    ) == ErrorCode.SEGMENT_INVALID


CODECS = {"wav": "pcm_s16le", "mp3": "mp3", "flac": "flac", "ogg": "opus", "m4a": "aac"}


@pytest.mark.parametrize("fmt", list(ExportFormat))
def test_export_formats(tmp_path, tone_wav, probe_stream, fmt):
    source = tone_wav(2)
    original = source.read_bytes()
    destination = tmp_path / "saida" / f"fala.{fmt.value}"
    destination.parent.mkdir()
    converter.export(source, destination, fmt)
    assert probe_stream(destination)["codec_name"] == CODECS[fmt.value]
    assert source.read_bytes() == original
    assert list(destination.parent.iterdir()) == [destination]


@pytest.mark.parametrize("speed", [0.75, 1.25, 1.5])
def test_export_changes_speed(tmp_path, tone_wav, speed):
    converter.export(tone_wav(6), tmp_path / "o.wav", ExportFormat.WAV, speed)
    samples, rate = read_wav(tmp_path / "o.wav")
    assert len(samples) / rate == pytest.approx(6 / speed, rel=0.03)


def test_export_accepts_odd_destination_names(tmp_path, tone_wav):
    destination = tmp_path / "-my: audio %03d.mp3"
    converter.export(tone_wav(), destination, ExportFormat.MP3)
    assert destination.stat().st_size > 0


def test_export_failures_leave_the_destination_untouched(tmp_path, tone_wav):
    source = tone_wav()
    assert code_of(
        lambda: converter.export(source, tmp_path / "nao/existe.wav", ExportFormat.WAV)
    ) == ErrorCode.EXPORT_FAILED
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.mp3").write_bytes(b"antigo")
    (tmp_path / "ruim.wav").write_bytes(b"ruim")
    assert code_of(
        lambda: converter.export(tmp_path / "ruim.wav", out / "a.mp3", ExportFormat.MP3)
    ) == ErrorCode.EXPORT_FAILED
    assert (out / "a.mp3").read_bytes() == b"antigo" and list(out.iterdir()) == [out / "a.mp3"]
    assert code_of(lambda: converter.export(source, source, ExportFormat.WAV)) == ErrorCode.EXPORT_FAILED
    assert code_of(lambda: converter.export(source, out, ExportFormat.WAV)) == ErrorCode.EXPORT_FAILED


def test_export_rejects_bad_speed(tmp_path, tone_wav):
    assert code_of(
        lambda: converter.export(tone_wav(), tmp_path / "o.wav", ExportFormat.WAV, 3.0)
    ) == ErrorCode.INVALID_SPEED
