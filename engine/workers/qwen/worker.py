"""Worker entry point: `<worker environment>/python worker.py` (see PROTOCOL.md)."""

import os

# before any Hugging Face library: VoiceGui never goes online to generate
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

from qwen_worker import server  # noqa: E402
from qwen_worker.backend import QwenBackend  # noqa: E402
from qwen_worker.gpu_lock import DEFAULT_LOCK, GpuLock  # noqa: E402
from qwen_worker.torch_runtime import TorchRuntime  # noqa: E402


def build_backend() -> QwenBackend:
    return QwenBackend(TorchRuntime(), GpuLock(os.environ.get("VOICEGUI_GPU_LOCK") or DEFAULT_LOCK))


if __name__ == "__main__":
    server.main(build_backend)
