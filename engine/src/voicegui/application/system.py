"""Machine diagnostics and disk usage."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..domain.models import Check, EngineState
from ..ports import SystemProbe, TtsEngine


@dataclass(frozen=True)
class DiagnosticsReport:
    checks: list[Check]
    engine_state: EngineState
    fake: bool


class Diagnose:
    def __init__(self, probe: SystemProbe, engine: TtsEngine, fake: bool) -> None:
        self._probe = probe
        self._engine = engine
        self._fake = fake

    def execute(self) -> DiagnosticsReport:
        return DiagnosticsReport(self._probe.checks(), self._engine.state(), self._fake)


@dataclass(frozen=True)
class Storage:
    path: str
    voices_bytes: int
    generations_bytes: int


class StorageUsage:
    def __init__(
        self, data_dir: Path, voices_dir: Path, generations_dir: Path, size_of: Callable[[Path], int]
    ) -> None:
        self._data_dir = data_dir
        self._voices_dir = voices_dir
        self._generations_dir = generations_dir
        self._size_of = size_of

    def execute(self) -> Storage:
        return Storage(
            str(self._data_dir), self._size_of(self._voices_dir), self._size_of(self._generations_dir)
        )
