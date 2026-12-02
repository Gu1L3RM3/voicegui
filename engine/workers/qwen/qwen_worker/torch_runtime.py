"""The only part of the worker that touches torch, qwen_tts and the Hugging Face cache.

All heavy imports are deferred: the protocol starts (and is tested) without them.
"""

import gc
import io
import sys
from pathlib import Path

from .errors import WorkerError
from .memory import mem_available_mb

MODEL_ID = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
MODEL_FILES = (
    "config.json",
    "generation_config.json",
    "model.safetensors",
    "preprocessor_config.json",
    "tokenizer_config.json",
    "vocab.json",
    "merges.txt",
    "speech_tokenizer/config.json",
    "speech_tokenizer/model.safetensors",
    "speech_tokenizer/preprocessor_config.json",
)


class TorchRuntime:
    dtype_names = ("bfloat16", "float16", "float32")

    def mem_available_mb(self) -> int | None:
        return mem_available_mb()

    def locate_model(self) -> str:
        """Local folder of the model.

        Loading from the folder is required: by repository name, transformers 4.57.3 queries the
        hub while building the tokenizer and fails with HF_HUB_OFFLINE=1.
        """
        from huggingface_hub import snapshot_download

        try:
            folder = Path(snapshot_download(MODEL_ID, local_files_only=True))
        except Exception as error:
            raise WorkerError("model_missing", f"{MODEL_ID} is not in the cache: {error}") from error
        missing = [name for name in MODEL_FILES if not (folder / name).is_file()]
        if missing:
            raise WorkerError("model_missing", f"files missing from the cache: {', '.join(missing)}")
        return str(folder)

    def _torch(self):
        try:
            import torch
        except ImportError as error:
            raise WorkerError("worker_failed", f"ambiente do worker incompleto: {error}") from error
        return torch

    def cuda_available(self) -> bool:
        return self._torch().cuda.is_available()

    def vram_mb(self) -> tuple[int, int]:
        torch = self._torch()
        try:
            free, total = torch.cuda.mem_get_info()
        except RuntimeError as error:
            # creating the context already fails when another program took the card
            code = "gpu_busy" if "memory" in str(error) or "busy" in str(error) else "gpu_unavailable"
            raise WorkerError(code, str(error)) from error
        return free // 2**20, total // 2**20

    def device_name(self) -> str:
        return self._torch().cuda.get_device_name(0)

    def set_memory_fraction(self, fraction: float) -> None:
        self._torch().cuda.set_per_process_memory_fraction(fraction)

    def load_model(self, path: str, dtype_name: str):
        torch = self._torch()
        from qwen_tts import Qwen3TTSModel
        from transformers import AutoTokenizer

        model = Qwen3TTSModel.from_pretrained(
            path, device_map="cuda:0", dtype=getattr(torch, dtype_name), attn_implementation="sdpa"
        )
        # The wrapper forces fix_mistral_regex=True, and when loading from a folder transformers 4.57.3 swaps
        # the Qwen tokenizer regex for Mistral's (changing the tokens). We reload the original tokenizer.
        model.processor.tokenizer = AutoTokenizer.from_pretrained(path, fix_mistral_regex=False)
        return model

    def is_out_of_memory(self, error: BaseException) -> bool:
        torch = sys.modules.get("torch")
        if torch is not None and isinstance(error, torch.cuda.OutOfMemoryError):
            return True
        return "out of memory" in str(error).lower()

    def release_memory(self) -> None:
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_initialized():
            torch.cuda.empty_cache()

    def decode_audio(self, data: bytes):
        import soundfile

        audio, sample_rate = soundfile.read(io.BytesIO(data), dtype="float32", always_2d=True)
        if not len(audio):
            raise ValueError("empty audio")
        return audio.mean(axis=1), int(sample_rate)

    def seed(self, seed: int) -> None:
        self._torch().manual_seed(seed % 2**63)  # seeds CPU and CUDA

    def reset_peak_memory(self) -> None:
        self._torch().cuda.reset_peak_memory_stats()

    def peak_memory_mb(self) -> tuple[int, int]:
        torch = self._torch()
        return (
            round(torch.cuda.max_memory_allocated() / 2**20),
            round(torch.cuda.max_memory_reserved() / 2**20),
        )
