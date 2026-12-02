"""Optional exclusive GPU lock, shared with other GPU-heavy programs on the machine (flock on a file).

It only applies if the file already exists (VoiceGui creates nothing outside its own folders). It is held
while the model is loaded; the kernel releases it if the process dies. Set VOICEGUI_GPU_LOCK to use another
file. On Windows the first byte of the file is locked instead (msvcrt), with the same semantics.
"""

import os
import sys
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
            _lock(fd)
        except (BlockingIOError, PermissionError):  # held elsewhere (PermissionError on Windows)
            os.close(fd)
            raise WorkerError("gpu_busy", f"GPU lock busy: {self._path}") from None
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        # Non-blocking; raises OSError if another process holds it. Released when the fd is closed.
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
