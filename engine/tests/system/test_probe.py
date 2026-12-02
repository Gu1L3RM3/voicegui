import sys

import pytest

from voicegui.adapters.system import SystemProbe, default_hf_cache
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import InputDevice

IDS = ["gpu", "voice_model", "worker", "ffmpeg", "microphone", "transcription"]


class Recorder:
    def __init__(self, devices=(InputDevice("m", "Mic USB", True),), error=False):
        self.items, self.error = list(devices), error

    def devices(self):
        if self.error:
            raise DomainError(ErrorCode.RECORDER_UNAVAILABLE)
        return self.items


class Transcriber:
    def __init__(self, ready=True):
        self.ready = ready

    def available(self):
        return self.ready


def tool(tmp_path, body, name="nvidia-smi"):
    path = tmp_path / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return str(path)


def model(hub, files=("config.json", "model.safetensors")):
    snapshot = hub / "models--Qwen--Qwen3-TTS-12Hz-0.6B-Base/snapshots/abc"
    snapshot.mkdir(parents=True)
    for name in files:
        (snapshot / name).write_text("x")


def build(tmp_path, **changes):
    values = dict(
        worker_python=type(tmp_path)(sys.executable),
        recorder=Recorder(),
        transcriber=Transcriber(),
        hf_cache=tmp_path / "hub",
        nvidia_smi=tool(tmp_path, "echo 'NVIDIA RTX 3060, 6144, 5000'"),
        which=lambda name: f"/usr/bin/{name}",
        windows=False,
    )
    return SystemProbe(**{**values, **changes})


def by_id(probe):
    return {c.id: c for c in probe.checks()}


def test_everything_ok(tmp_path):
    model(tmp_path / "hub")
    checks = build(tmp_path).checks()
    assert [c.id for c in checks] == IDS
    assert all(c.ok and c.fix is None and c.label and c.detail for c in checks)
    assert "RTX 3060" in checks[0].detail and "Mic USB" in checks[4].detail


def test_everything_missing(tmp_path):
    probe = build(
        tmp_path,
        worker_python=tmp_path / "nada/python",
        recorder=Recorder(error=True),
        transcriber=Transcriber(False),
        nvidia_smi="/nao/existe",
        which=lambda name: None,
    )
    checks = probe.checks()
    assert [c.id for c in checks] == IDS
    assert all(not c.ok and c.fix and c.detail for c in checks)


@pytest.mark.parametrize("body", ["exit 9", "echo", "sleep 30"])
def test_broken_gpu_query(tmp_path, body):
    probe = build(tmp_path, nvidia_smi=tool(tmp_path, body, "smi-ruim"), timeout_s=0.3)
    assert not by_id(probe)["gpu"].ok


@pytest.mark.parametrize("files", [(), ("config.json",), ("model.safetensors",)])
def test_incomplete_model(tmp_path, files):
    model(tmp_path / "hub", files)
    assert not by_id(build(tmp_path))["voice_model"].ok


def test_dangling_model_link_is_not_a_model(tmp_path):
    model(tmp_path / "hub", ("config.json",))
    link = tmp_path / "hub/models--Qwen--Qwen3-TTS-12Hz-0.6B-Base/snapshots/abc/model.safetensors"
    link.symlink_to(tmp_path / "blob-incompleto")
    assert not by_id(build(tmp_path))["voice_model"].ok


def test_no_microphone(tmp_path):
    assert not by_id(build(tmp_path, recorder=Recorder(devices=())))["microphone"].ok


def test_windows_needs_no_recorder_tool_and_gets_its_own_fixes(tmp_path):
    checks = by_id(build(tmp_path, which=lambda name: None, recorder_tool=None, windows=True))
    assert checks["microphone"].ok
    assert "winget" in checks["ffmpeg"].fix
    assert "install.cmd" in by_id(build(tmp_path, worker_python=tmp_path / "x", windows=True))["worker"].fix


def test_one_tool_of_ffmpeg_missing(tmp_path):
    probe = build(tmp_path, which=lambda name: None if name == "ffprobe" else "/usr/bin/ffmpeg")
    assert not by_id(probe)["ffmpeg"].ok


def test_a_crashing_check_does_not_break_the_others(tmp_path):
    class Exploding:
        def available(self):
            raise RuntimeError("boom")

    checks = by_id(build(tmp_path, transcriber=Exploding()))
    assert not checks["transcription"].ok and checks["ffmpeg"].ok


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"HF_HUB_CACHE": "/a", "HF_HOME": "/b"}, "/a"),
        ({"HUGGINGFACE_HUB_CACHE": "/c"}, "/c"),
        ({"HF_HOME": "/b"}, "/b/hub"),
        ({"XDG_CACHE_HOME": "/x"}, "/x/huggingface/hub"),
    ],
)
def test_hf_cache_location(env, expected):
    assert str(default_hf_cache(env)) == expected
