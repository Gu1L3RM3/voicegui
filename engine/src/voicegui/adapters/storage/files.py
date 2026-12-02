"""File utilities: atomic writes and folder sizes."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def atomic_path(destination: Path) -> Iterator[Path]:
    """Yields a temporary path in the same folder; it becomes `destination` only if the block succeeds."""
    temporary = destination.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        yield temporary
        with temporary.open("rb") as written:
            os.fsync(written.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def directory_size(root: Path) -> int:
    """Sum of regular files (links do not count). A missing folder counts as zero."""
    total = 0
    for folder, _, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            try:
                if not path.is_symlink():
                    total += path.stat().st_size
            except OSError:
                pass  # deleted while counting
    return total
