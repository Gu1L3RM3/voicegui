import numpy as np
import pytest

from voicegui.adapters.media import WavPeakAnalyzer
from voicegui.application.wav import write_wav
from voicegui.domain.errors import DomainError, ErrorCode

analyzer = WavPeakAnalyzer()


def test_bucket_count_and_shape(tmp_path):
    x = np.concatenate([np.full(1000, 0.1), np.zeros(1000), np.full(1000, -0.5)]).astype(np.float32)
    write_wav(tmp_path / "a.wav", x, 8000)
    peaks = analyzer.peaks(tmp_path / "a.wav", 3)
    assert peaks == (pytest.approx(0.2, abs=0.01), 0.0, 1.0)
    assert len(analyzer.peaks(tmp_path / "a.wav", 400)) == 400


@pytest.mark.parametrize("length", [0, 1, 7])
def test_fewer_samples_than_buckets(tmp_path, length):
    write_wav(tmp_path / "a.wav", np.full(length, 0.5, np.float32), 8000)
    peaks = analyzer.peaks(tmp_path / "a.wav", 40)
    assert len(peaks) == 40 and all(0 <= p <= 1 for p in peaks)


def test_silence_is_all_zero(tmp_path):
    write_wav(tmp_path / "a.wav", np.zeros(100, np.float32), 8000)
    assert analyzer.peaks(tmp_path / "a.wav", 10) == (0.0,) * 10


def test_unreadable(tmp_path):
    with pytest.raises(DomainError) as caught:
        analyzer.peaks(tmp_path / "nao.wav", 10)
    assert caught.value.code == ErrorCode.INVALID_AUDIO
