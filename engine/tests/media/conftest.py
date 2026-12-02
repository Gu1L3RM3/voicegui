import subprocess

import numpy as np
import pytest

from voicegui.application.wav import write_wav


def tone(seconds, sr=48_000, amp=0.3, freq=220.0):
    t = np.arange(int(round(seconds * sr))) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


@pytest.fixture
def ffmpeg():
    def run(*args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True, stdin=subprocess.DEVNULL)

    return run


@pytest.fixture
def probe_stream():
    def run(path):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels",
             "-of", "default=nw=1", str(path)],
            check=True, capture_output=True, text=True,
        ).stdout
        return dict(line.split("=", 1) for line in out.split())

    return run


@pytest.fixture
def tone_wav(tmp_path):
    def build(seconds=4.0, sr=48_000, name="tom.wav", amp=0.3):
        write_wav(tmp_path / name, tone(seconds, sr, amp), sr)
        return tmp_path / name

    return build
