"""Fake runtime and model for the backend (no torch). Also used by the engine contract test."""

import time
from types import SimpleNamespace

import numpy as np

SAMPLE_RATE = 24_000


class FakeOom(Exception):
    pass


class FakeTalker:
    def __init__(self):
        self.hooks = []

    def register_forward_pre_hook(self, hook):
        self.hooks.append(hook)
        return SimpleNamespace(remove=lambda: self.hooks.remove(hook))

    def step(self):
        for hook in list(self.hooks):
            hook(self, ())


class FakeModel:
    """Imitates Qwen3TTSModel: one talker step per 80 ms frame."""

    def __init__(self):
        self.model = SimpleNamespace(talker=FakeTalker())
        self.prompts_built = []
        self.calls = []
        self.steps = None  # generated frames; defaults to proportional to the text
        self.step_s = 0.0
        self.amplitude = 0.3
        self.error = None

    def create_voice_clone_prompt(self, ref_audio, ref_text, x_vector_only_mode):
        audio, sample_rate = ref_audio
        self.prompts_built.append((audio.size, sample_rate, ref_text, x_vector_only_mode))
        return [SimpleNamespace(ref_text=ref_text)]

    def generate_voice_clone(self, text, language, voice_clone_prompt, max_new_tokens):
        self.calls.append(
            dict(text=text, language=language, prompt=voice_clone_prompt, max_new_tokens=max_new_tokens)
        )
        wanted = self.steps if self.steps is not None else max(8, len(text))
        steps = min(wanted, max_new_tokens)
        for _ in range(steps):
            self.model.talker.step()
            if self.step_s:
                time.sleep(self.step_s)
        if self.error:
            error, self.error = self.error, None
            raise error
        t = np.arange((steps - 1) * 1920) / SAMPLE_RATE
        return [(self.amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)], SAMPLE_RATE


class FakeRuntime:
    dtype_names = ("bfloat16", "float16", "float32")

    def __init__(self):
        self.mem_mb = 8000
        self.model_error = None
        self.cuda = True
        self.vram = (5900, 6141)
        self.load_errors = {}  # dtype -> exception
        self.model = FakeModel()
        self.events = []
        self.seeds = []

    def mem_available_mb(self):
        return self.mem_mb

    def locate_model(self):
        self.events.append("locate")
        if self.model_error:
            raise self.model_error
        return "/modelo"

    def cuda_available(self):
        self.events.append("cuda")
        return self.cuda

    def vram_mb(self):
        return self.vram

    def device_name(self):
        return "GPU falsa"

    def set_memory_fraction(self, fraction):
        self.events.append(f"fraction={fraction}")

    def load_model(self, path, dtype_name):
        self.events.append(f"load:{dtype_name}")
        if dtype_name in self.load_errors:
            raise self.load_errors[dtype_name]
        return self.model

    def is_out_of_memory(self, error):
        return isinstance(error, FakeOom)

    def release_memory(self):
        self.events.append("release")

    def decode_audio(self, data):
        if not data.startswith(b"RIFF"):
            raise ValueError("not a WAV")
        return np.zeros(len(data), np.float32), SAMPLE_RATE

    def seed(self, seed):
        self.seeds.append(seed)

    def reset_peak_memory(self):
        pass

    def peak_memory_mb(self):
        return 2800, 3500
