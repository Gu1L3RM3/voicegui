"""Optional exclusive GPU lock, shared with other GPU-heavy programs on the machine (flock on a file).

It only applies if the file already exists (VoiceGui creates nothing outside its own folders). It is held
while the model is loaded; the kernel releases it if the process dies. Set VOICEGUI_GPU_LOCK to use another
file.
"""

import fcntl
import os
from pathlib import Path

from .errors import WorkerError

DEFAULT_LOCK = Path.home() / ".cache/callboring/heavy.lock"


class GpuLock:
    def __init__(self, path: Path = DEFAULT_LOCK):
        self._path = Path(path)
        self._fd: int | None = None

    def acquire(self) -> None:
        if self._fd is not None:
            return
        try:
            fd = os.open(self._path, os.O_RDONLY)
        except FileNotFoundError:
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise WorkerError("gpu_busy", f"GPU lock busy: {self._path}") from None
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
