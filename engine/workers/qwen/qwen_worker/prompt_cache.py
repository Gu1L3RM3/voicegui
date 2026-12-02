"""Cache of the cloning prompt, keyed by the content of the reference WAV + transcript."""

import hashlib
from collections import OrderedDict
from collections.abc import Callable


def prompt_key(wav: bytes, transcript: str) -> str:
    digest = hashlib.sha256()
    digest.update(len(wav).to_bytes(8, "big"))
    digest.update(wav)
    digest.update(transcript.encode("utf-8"))
    return digest.hexdigest()


class PromptCache:
    """Small LRU: each entry holds tensors in VRAM."""

    def __init__(self, max_entries: int = 8):
        self._max = max_entries
        self._entries: OrderedDict[str, object] = OrderedDict()

    def get(self, key: str, build: Callable[[], object]):
        if key in self._entries:
            self._entries.move_to_end(key)
            return self._entries[key]
        value = build()
        self._entries[key] = value
        while len(self._entries) > self._max:
            self._entries.popitem(last=False)
        return value

    def clear(self) -> None:
        self._entries.clear()
