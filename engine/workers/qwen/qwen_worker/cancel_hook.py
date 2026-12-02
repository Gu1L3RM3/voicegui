"""Cancellation inside generation.

qwen_tts' `generate` builds the arguments of `talker.generate` from scratch, so `stopping_criteria`
and the like never get there. A forward pre-hook on the `talker` runs at every step: it counts the steps
(to detect the token cap) and raises an exception when the request was cancelled.
"""

from collections.abc import Callable
from contextlib import contextmanager


class GenerationCancelled(Exception):
    pass


class TalkerGuard:
    def __init__(self, talker) -> None:
        self.steps = 0
        self._cancelled: Callable[[], bool] | None = None
        self._handle = talker.register_forward_pre_hook(self._before_step)

    def remove(self) -> None:
        self._handle.remove()

    @contextmanager
    def watch(self, cancelled: Callable[[], bool]):
        self.steps = 0
        self._cancelled = cancelled
        try:
            yield self
        finally:
            self._cancelled = None

    def _before_step(self, _module, _args) -> None:
        if self._cancelled is None:
            return
        if self._cancelled():
            raise GenerationCancelled()
        self.steps += 1
