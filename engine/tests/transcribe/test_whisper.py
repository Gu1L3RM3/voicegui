"""The real model is not loaded: the loader and the cache are replaced."""

import threading
import weakref
from dataclasses import dataclass

import pytest

from voicegui.adapters.transcribe import FasterWhisperTranscriber, download
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import Language


@dataclass
class Piece:
    text: str


class Model:
    instances: list = []

    def __init__(self, name, **options):
        self.name, self.options, self.calls = name, options, []
        Model.instances.append(weakref.ref(self))
        Model.last = (name, options)

    def transcribe(self, path, **options):
        Model.last_call = (path, options)
        return (Piece(t) for t in (" Olá,", " mundo. ", "")), None


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


def cache(tmp_path, files=("model.bin", "config.json", "tokenizer.json")):
    snapshot = tmp_path / "hub/models--Systran--faster-whisper-small/snapshots/abc"
    snapshot.mkdir(parents=True)
    (snapshot.parent.parent / "refs").mkdir()
    (snapshot.parent.parent / "refs/main").write_text("abc")
    for name in files:
        (snapshot / name).write_bytes(b"x")
    return tmp_path / "hub"


def test_transcribes_with_the_small_int8_cpu_model_offline(tmp_path):
    transcriber = FasterWhisperTranscriber(loader=Model, cache_dir=cache(tmp_path))
    assert transcriber.transcribe(tmp_path / "a.wav", Language.PT) == "Olá, mundo."
    assert Model.last == ("small", {"device": "cpu", "compute_type": "int8", "local_files_only": True,
                                    "download_root": str(tmp_path / "hub")})
    assert Model.last_call[0] == str(tmp_path / "a.wav") and Model.last_call[1]["language"] == "pt"


def test_model_is_loaded_lazily_and_released_after_use(tmp_path):
    Model.instances = []
    transcriber = FasterWhisperTranscriber(loader=Model, cache_dir=cache(tmp_path))
    assert transcriber.available() and Model.instances == []
    transcriber.transcribe(tmp_path / "a.wav", Language.EN)
    transcriber.transcribe(tmp_path / "a.wav", Language.EN)
    assert len(Model.instances) == 2 and all(ref() is None for ref in Model.instances)


@pytest.mark.parametrize("files", [(), ("config.json", "tokenizer.json")])
def test_unavailable_without_the_cached_model(tmp_path, files):
    transcriber = FasterWhisperTranscriber(loader=Model, cache_dir=cache(tmp_path, files))
    assert not transcriber.available()
    assert code_of(
        lambda: transcriber.transcribe(tmp_path / "a.wav", Language.PT)
    ) == ErrorCode.TRANSCRIBER_UNAVAILABLE


def test_unavailable_when_the_cache_does_not_exist(tmp_path):
    assert not FasterWhisperTranscriber(cache_dir=tmp_path / "nada").available()


def test_load_and_inference_failures(tmp_path):
    def broken(*args, **options):
        raise RuntimeError("modelo corrompido")

    hub = cache(tmp_path)
    transcriber = FasterWhisperTranscriber(loader=broken, cache_dir=hub)
    assert code_of(
        lambda: transcriber.transcribe(tmp_path / "a.wav", Language.PT)
    ) == ErrorCode.TRANSCRIBER_UNAVAILABLE

    class Failing(Model):
        def transcribe(self, path, **options):
            raise ValueError("falhou")

    transcriber = FasterWhisperTranscriber(loader=Failing, cache_dir=hub)
    assert code_of(lambda: transcriber.transcribe(tmp_path / "a.wav", Language.PT)) == ErrorCode.INTERNAL


def test_one_model_in_memory_at_a_time(tmp_path):
    active, peak = [0], [0]
    gate = threading.Event()

    class Slow(Model):
        def transcribe(self, path, **options):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            gate.wait(0.05)
            active[0] -= 1
            return iter(()), None

    transcriber = FasterWhisperTranscriber(loader=Slow, cache_dir=cache(tmp_path))
    threads = [
        threading.Thread(target=transcriber.transcribe, args=(tmp_path / "a.wav", Language.PT))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert peak == [1]


def test_importing_the_adapter_does_not_import_faster_whisper():
    import subprocess
    import sys

    code = "import sys, voicegui.adapters.transcribe as t; t.FasterWhisperTranscriber().available(); " \
           "print('faster_whisper' in sys.modules or 'ctranslate2' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_download_command(capsys):
    calls = []
    assert download.main(lambda name: calls.append(name) or "/cache/modelo") == 0
    assert calls == ["small"] and "/cache/modelo" in capsys.readouterr().out

    def offline(name):
        raise OSError("no network")

    assert download.main(offline) == 1
    assert "no network" in capsys.readouterr().err
