"""Speech-like synthetic audio: one tone "syllable" per word, with short pauses."""

import hashlib

import numpy as np

WORD_S = 0.35


def speech_like(words: int, rate: int, seed: str) -> np.ndarray:
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], "big"))
    size = int(WORD_S * rate)
    voiced = int(size * 0.8)
    t = np.arange(voiced) / rate
    envelope = np.sin(np.pi * np.arange(voiced) / voiced)
    out = np.zeros(words * size, np.float32)
    for index in range(words):
        pitch = rng.uniform(110, 260)
        tone = np.sin(2 * np.pi * pitch * t) + 0.4 * np.sin(2 * np.pi * 2 * pitch * t)
        out[index * size : index * size + voiced] = 0.25 * rng.uniform(0.5, 1) * envelope * tone
    return out
