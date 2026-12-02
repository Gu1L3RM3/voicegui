import wave

import numpy as np
import pytest

from voicegui.application.wav import read_wav, write_wav


def test_round_trip(tmp_path):
    x = np.array([0.0, 0.5, -0.5, 1.5, -1.5], np.float32)
    write_wav(tmp_path / "a.wav", x, 24_000)
    y, sr = read_wav(tmp_path / "a.wav")
    assert sr == 24_000
    assert y == pytest.approx([0, 0.5, -0.5, 1, -1], abs=1e-3)
    with wave.open(str(tmp_path / "a.wav")) as w:
        assert (w.getnchannels(), w.getsampwidth()) == (1, 2)


@pytest.mark.parametrize("width", [3, 4])
def test_reads_wider_pcm_and_downmixes(tmp_path, width):
    half = (1 << (8 * width - 2)).to_bytes(width, "little", signed=True)
    with wave.open(str(tmp_path / "b.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(width)
        w.setframerate(8000)
        w.writeframes((half + bytes(width)) * 4)
    y, sr = read_wav(tmp_path / "b.wav")
    assert (sr, len(y)) == (8000, 4)
    assert y == pytest.approx([0.25] * 4, abs=1e-4)


def test_reads_float_wav(tmp_path):
    from scipy.io import wavfile

    wavfile.write(tmp_path / "f.wav", 16_000, np.array([0.25, -0.25], np.float32))
    y, sr = read_wav(tmp_path / "f.wav")
    assert sr == 16_000 and y == pytest.approx([0.25, -0.25])


def test_unreadable_file_is_a_value_error(tmp_path):
    (tmp_path / "x.wav").write_bytes(b"nada")
    with pytest.raises(ValueError):
        read_wav(tmp_path / "x.wav")
