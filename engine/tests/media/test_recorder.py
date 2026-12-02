"""Uses a fake pw-record and pactl: no microphone is touched."""

import json
import os
import sys
import textwrap
import time

import numpy as np
import pytest

from voicegui.adapters.media import PipeWireRecorder
from voicegui.application.wav import read_wav
from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import RecordingWarning

SOURCES = [
    {"name": "alsa_output.x.sink.monitor", "description": "Monitor", "properties": {"device.class": "monitor"}},
    {"name": "mic_usb", "description": "Microfone USB — mesa", "properties": {"device.class": "sound"}},
    {"name": "mic_interno", "description": "Interno", "properties": {}},
    {"name": "virtual", "description": "", "properties": {"device.class": "monitor"}},
]


def script(path, body):
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), "utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def pactl(tmp_path):
    return script(
        tmp_path / "pactl",
        f"""
        import sys
        if "get-default-source" in sys.argv:
            print("mic_interno")
        else:
            sys.stdout.write({json.dumps(json.dumps(SOURCES))})
        """,
    )


def fake_pw_record(tmp_path, amplitude=8000, chunk=4800, interval=0.01, chunks=None, ignore_int=False):
    return script(
        tmp_path / "pw-record",
        f"""
        import json, os, signal, struct, sys, time
        open({str(tmp_path / "args.json")!r}, "w").write(json.dumps(sys.argv[1:]))
        open({str(tmp_path / "pid")!r}, "w").write(str(os.getpid()))
        signal.signal(signal.SIGINT, signal.SIG_IGN if {ignore_int} else lambda *a: sys.exit(1))
        block = struct.pack("<h", {amplitude}) * {chunk}
        sent = 0
        while {chunks!r} is None or sent < {chunks!r}:
            sys.stdout.buffer.write(block)
            sys.stdout.buffer.flush()
            sent += 1
            time.sleep({interval})
        sys.exit(1)
        """,
    )


def alive(tmp_path):
    try:
        os.kill(int((tmp_path / "pid").read_text()), 0)
        return True
    except ProcessLookupError:
        return False


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "tempo esgotado"
        time.sleep(0.02)


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


@pytest.fixture
def make(tmp_path, pactl):
    created = []

    def build(max_seconds=60.0, stop_timeout_s=1.0, **options):
        recorder = PipeWireRecorder(
            pw_record=fake_pw_record(tmp_path, **options), pactl=pactl,
            max_seconds=max_seconds, stop_timeout_s=stop_timeout_s,
        )
        created.append(recorder)
        return recorder

    yield build
    for recorder in created:
        recorder.close()


def test_devices_exclude_monitors_and_put_the_default_first(make):
    devices = make().devices()
    assert [(d.id, d.name, d.is_default) for d in devices] == [
        ("mic_interno", "Interno", True),
        ("mic_usb", "Microfone USB — mesa", False),
    ]


def test_missing_tools(tmp_path):
    recorder = PipeWireRecorder(pw_record="/does/not/exist", pactl="/does/not/exist")
    assert code_of(recorder.devices) == ErrorCode.RECORDER_UNAVAILABLE
    assert code_of(lambda: recorder.start(None, tmp_path / "o.wav")) == ErrorCode.RECORDER_UNAVAILABLE
    assert not recorder.status().recording


def test_pactl_nonsense(tmp_path):
    bad = script(tmp_path / "bad-pactl", "print('this is not json')")
    assert code_of(PipeWireRecorder(pactl=bad).devices) == ErrorCode.RECORDER_UNAVAILABLE


def test_record_and_stop(make, tmp_path):
    recorder = make()
    recorder.start("mic_usb", tmp_path / "o.wav")
    wait_until(lambda: recorder.status().elapsed_s >= 0.5)
    status = recorder.status()
    assert status.recording and status.max_seconds == 60
    expected = 20 * np.log10(8000 / 32768)
    assert status.rms_dbfs == pytest.approx(expected, abs=0.1)
    assert status.peak_dbfs == pytest.approx(expected, abs=0.1)
    assert status.warning is None
    path = recorder.stop()
    samples, rate = read_wav(path)
    assert path == tmp_path / "o.wav" and rate == 48_000 and len(samples) >= 24_000
    assert not alive(tmp_path) and not recorder.status().recording
    args = json.loads((tmp_path / "args.json").read_text())
    assert args[args.index("--target") + 1] == "mic_usb"
    assert "--raw" in args and args[-1] == "-"


def test_default_device_has_no_target(make, tmp_path):
    recorder = make()
    recorder.start(None, tmp_path / "o.wav")
    recorder.cancel()
    assert "--target" not in json.loads((tmp_path / "args.json").read_text())


@pytest.mark.parametrize("device", ["alsa_output.x.sink.monitor", "--help", "inexistente"])
def test_unknown_devices_are_refused(make, tmp_path, device):
    recorder = make()
    assert code_of(lambda: recorder.start(device, tmp_path / "o.wav")) == ErrorCode.RECORDER_UNAVAILABLE
    assert not (tmp_path / "args.json").exists()


def test_only_one_recording_at_a_time(make, tmp_path):
    recorder = make()
    recorder.start(None, tmp_path / "o.wav")
    assert code_of(lambda: recorder.start(None, tmp_path / "p.wav")) == ErrorCode.ALREADY_RECORDING


def test_stop_without_recording(make):
    assert code_of(make().stop) == ErrorCode.NOT_RECORDING


def test_cancel_kills_the_process_and_writes_nothing(make, tmp_path):
    recorder = make()
    recorder.start(None, tmp_path / "o.wav")
    recorder.cancel()
    recorder.cancel()
    assert not alive(tmp_path) and not (tmp_path / "o.wav").exists()
    assert code_of(recorder.stop) == ErrorCode.NOT_RECORDING


def test_close_leaves_no_orphan(make, tmp_path):
    recorder = make(ignore_int=True, stop_timeout_s=0.2)
    recorder.start(None, tmp_path / "o.wav")
    recorder.close()
    assert not alive(tmp_path)


def test_stop_kills_a_process_that_ignores_sigint(make, tmp_path):
    recorder = make(ignore_int=True, stop_timeout_s=0.2)
    recorder.start(None, tmp_path / "o.wav")
    assert recorder.stop().exists()
    assert not alive(tmp_path)


def test_stops_by_itself_at_the_limit_and_stop_still_returns_the_file(make, tmp_path):
    recorder = make(max_seconds=0.5)
    recorder.start(None, tmp_path / "o.wav")
    wait_until(lambda: not recorder.status().recording)
    wait_until(lambda: not alive(tmp_path))
    assert recorder.status().elapsed_s == pytest.approx(0.5)
    samples, rate = read_wav(recorder.stop())
    assert len(samples) == rate // 2


def test_a_new_recording_replaces_a_finished_one(make, tmp_path):
    recorder = make(max_seconds=0.2)
    recorder.start(None, tmp_path / "o.wav")
    wait_until(lambda: not recorder.status().recording)
    recorder.start(None, tmp_path / "p.wav")
    assert recorder.status().recording


def test_wall_clock_limit_when_no_audio_arrives(make, tmp_path):
    recorder = make(max_seconds=0.3, chunks=1, chunk=10, interval=30, stop_timeout_s=0.2)
    recorder.start(None, tmp_path / "o.wav")
    wait_until(lambda: not alive(tmp_path))
    wait_until(lambda: not recorder.status().recording)


def test_process_that_fails_immediately(make, tmp_path):
    recorder = make(chunks=0)
    assert code_of(lambda: recorder.start(None, tmp_path / "o.wav")) == ErrorCode.RECORDER_UNAVAILABLE
    assert not recorder.status().recording
    assert code_of(recorder.stop) == ErrorCode.NOT_RECORDING


def test_silence_warning(make, tmp_path):
    recorder = make(amplitude=3)
    recorder.start(None, tmp_path / "o.wav")
    assert recorder.status().warning is None  # too early to warn
    wait_until(lambda: recorder.status().elapsed_s >= 2)
    assert recorder.status().warning == RecordingWarning.SILENT


def test_clipping_warning(make, tmp_path):
    recorder = make(amplitude=32767)
    recorder.start(None, tmp_path / "o.wav")
    wait_until(lambda: recorder.status().elapsed_s > 0.1)
    assert recorder.status().warning == RecordingWarning.CLIPPING
