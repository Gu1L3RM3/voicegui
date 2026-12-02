"""Reading and writing WAV as float32 mono arrays."""

import wave
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def _pcm(raw: bytes, width: int) -> np.ndarray:
    if width == 2:
        return np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    if width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        return np.where(v >= 1 << 23, v - (1 << 24), v).astype(np.float32) / (1 << 23)
    if width == 4:
        return np.frombuffer(raw, "<i4").astype(np.float32) / (1 << 31)
    raise ValueError(f"unsupported sample width: {width}")


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """-> (float32 mono, rate). Accepts 16/24/32-bit PCM and float; ValueError if unreadable."""
    try:
        with wave.open(str(path), "rb") as w:
            channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            samples = _pcm(w.readframes(w.getnframes()), width)
        return samples.reshape(-1, channels).mean(1, dtype=np.float32), rate
    except (wave.Error, EOFError):
        pass  # float and WAVE_FORMAT_EXTENSIBLE are left to scipy
    try:
        rate, data = wavfile.read(str(path))
    except (EOFError, ValueError, OSError) as error:
        raise ValueError(f"unreadable WAV: {path.name}") from error
    samples = data.astype(np.float32)
    if data.dtype.kind == "i":
        samples /= np.iinfo(data.dtype).max + 1.0
    if samples.ndim > 1:
        samples = samples.mean(1)
    return samples, rate


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    """16-bit PCM mono, clipping anything beyond [-1, 1]."""
    quantised = np.clip(np.round(np.asarray(samples, np.float64) * 32767), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(quantised.tobytes())
