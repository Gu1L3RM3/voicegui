"""Voice: the adapter that talks to the Qwen3-TTS worker in another Python environment.

This package does not import torch.
"""

from .engine import QwenWorkerEngine

__all__ = ["QwenWorkerEngine"]
