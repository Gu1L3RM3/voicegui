import wave

import numpy as np
import pytest

from qwen_worker.wav import write_wav_atomic


def test_writes_pcm16_mono_at_the_given_rate(tmp_path):
    path = tmp_path / "out.wav"
    write_wav_atomic(path, np.array([0.0, 0.5, -0.5, 1.5, -1.5], np.float32), 24_000)
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24_000)
        samples = np.frombuffer(w.readframes(10), "<i2")
    assert list(samples) == [0, 16384, -16384, 32767, -32768]


def test_leaves_no_temporary_file_and_replaces_the_target(tmp_path):
    path = tmp_path / "out.wav"
    path.write_bytes(b"velho")
    write_wav_atomic(path, np.zeros(10, np.float32), 24_000)
    assert [p.name for p in tmp_path.iterdir()] == ["out.wav"]
    assert path.read_bytes()[:4] == b"RIFF"


def test_failure_keeps_the_previous_file_intact(tmp_path, monkeypatch):
    path = tmp_path / "out.wav"
    path.write_bytes(b"velho")

    def boom(*_):
        raise OSError("disco cheio")

    monkeypatch.setattr("os.replace", boom)
    with pytest.raises(OSError):
        write_wav_atomic(path, np.zeros(10, np.float32), 24_000)
    assert path.read_bytes() == b"velho"
    assert [p.name for p in tmp_path.iterdir()] == ["out.wav"]
