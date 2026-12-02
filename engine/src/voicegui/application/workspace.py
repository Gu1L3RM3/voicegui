"""Scratch area of the use cases (wiped when the engine starts)."""

import re
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_UNSAFE = re.compile(r"[^\w .()-]+")


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root

    def folder(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def new_scratch(self) -> Path:
        """Disposable folder; the caller is responsible for calling `discard`."""
        return Path(tempfile.mkdtemp(dir=self.folder("scratch")))

    def discard(self, path: Path) -> None:
        shutil.rmtree(path, ignore_errors=True)

    @contextmanager
    def scratch(self) -> Iterator[Path]:
        path = self.new_scratch()
        try:
            yield path
        finally:
            self.discard(path)

    def clear(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


@dataclass(frozen=True)
class Download:
    """Temporary file for the client to download."""

    path: Path
    filename: str

    def discard(self) -> None:
        self.path.unlink(missing_ok=True)


def safe_name(text: str, fallback: str) -> str:
    """Free text -> file name without separators or odd characters."""
    return " ".join(_UNSAFE.sub(" ", text).split())[:60].strip(" .") or fallback
