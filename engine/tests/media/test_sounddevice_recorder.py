"""The Windows recorder with a fake `sounddevice`: no microphone is touched."""

import struct
import threading
import time
import types

import pytest

from voicegui.adapters.media import SoundDeviceRecorder
from voicegui.application.wav import read_wav
from voicegui.domain.errors import DomainError, ErrorCode

MME, WASAPI = 0, 1
DEVICES = [
    {"index": 0, "name": "Microsoft Sound Mapper - Input", "hostapi": MME, "max_input_channels": 2},
    {"index": 1, "name": "Microphone (USB)", "hostapi": MME, "max_input_channels": 1},
    {"index": 2, "name": "Speakers", "hostapi": MME, "max_input_channels": 0},
    {"index": 3, "name": "Line In", "hostapi": MME, "max_input_channels": 2},
    {"index": 4, "name": "Microphone (USB)", "hostapi": WASAPI, "max_input_channels": 1},
]


class CallbackStop(Exception):
    pass


def fake_sd(amplitude=8000, chunk=4800, chunks=None, fail=None):
    opened = []

    class Stream:
        def __init__(self, samplerate, channels, dtype, device, callback, finished_callback):
            if fail:
                raise fail
            self.args = dict(samplerate=samplerate, channels=channels, dtype=dtype, device=device)
            self.callback, self.finished = callback, finished_callback
            self.active = False
            self._stopping = threading.Event()
            opened.append(self)

        def start(self):
            self.active = True
            threading.Thread(target=self._run, daemon=True).start()

        def _run(self):
            block = struct.pack("<h", amplitude) * chunk
            sent = 0
            try:
                while not self._stopping.is_set() and (chunks is None or sent < chunks):
                    self.callback(memoryview(block), chunk, None, None)
                    sent += 1
                    time.sleep(0.005)
            except CallbackStop:
                pass
            self.active = False
            self.finished()

        def stop(self):
            self._stopping.set()
            self.active = False

        def close(self):
            self.closed = True

    module = types.SimpleNamespace(
        RawInputStream=Stream,
        CallbackStop=CallbackStop,
        default=types.SimpleNamespace(hostapi=MME, device=[3, 5]),
        query_devices=lambda: DEVICES,
        opened=opened,
    )
    return module


def test_lists_inputs_of_the_default_host_api_default_first():
    devices = SoundDeviceRecorder(backend=fake_sd()).devices()
    assert [(d.id, d.is_default) for d in devices] == [("Line In", True), ("Microphone (USB)", False)]


def test_records_the_chosen_device_at_48k_mono(tmp_path):
    sd = fake_sd()
    recorder = SoundDeviceRecorder(backend=sd)
    recorder.start("Microphone (USB)", tmp_path / "rec.wav")
    assert sd.opened[0].args == dict(samplerate=48_000, channels=1, dtype="int16", device=1)
    time.sleep(0.05)
    status = recorder.status()
    assert status.recording and status.elapsed_s > 0
    path = recorder.stop()
    samples, rate = read_wav(path)
    assert rate == 48_000 and len(samples) > 0
    assert not recorder.status().recording


def test_none_records_the_default_device(tmp_path):
    sd = fake_sd()
    recorder = SoundDeviceRecorder(backend=sd)
    recorder.start(None, tmp_path / "rec.wav")
    assert sd.opened[0].args["device"] is None
    recorder.cancel()


def test_unknown_device_is_refused(tmp_path):
    with pytest.raises(DomainError) as error:
        SoundDeviceRecorder(backend=fake_sd()).start("nope", tmp_path / "rec.wav")
    assert error.value.message_key == "error.microphone_unavailable"


def test_stops_by_itself_at_the_limit(tmp_path):
    recorder = SoundDeviceRecorder(max_seconds=0.3, backend=fake_sd())
    recorder.start(None, tmp_path / "rec.wav")
    deadline = time.monotonic() + 5
    while recorder.status().recording and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not recorder.status().recording
    samples, _ = read_wav(recorder.stop())
    assert len(samples) == int(0.3 * 48_000)


def test_a_stream_that_cannot_open_is_reported(tmp_path):
    with pytest.raises(DomainError) as error:
        SoundDeviceRecorder(backend=fake_sd(fail=OSError("access denied"))).start(None, tmp_path / "x.wav")
    assert error.value.code == ErrorCode.RECORDER_UNAVAILABLE


def test_a_stream_without_audio_is_reported(tmp_path):
    with pytest.raises(DomainError) as error:
        SoundDeviceRecorder(backend=fake_sd(chunks=0)).start(None, tmp_path / "x.wav")
    assert error.value.code == ErrorCode.RECORDER_UNAVAILABLE


def test_second_start_while_recording_is_refused(tmp_path):
    recorder = SoundDeviceRecorder(backend=fake_sd())
    recorder.start(None, tmp_path / "a.wav")
    with pytest.raises(DomainError) as error:
        recorder.start(None, tmp_path / "b.wav")
    assert error.value.code == ErrorCode.ALREADY_RECORDING
    recorder.close()
