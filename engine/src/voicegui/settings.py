"""Engine configuration (see contracts/README.md)."""

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# From the venv (`<engine>/.venv`), not from `__file__`: once installed, the package lives in site-packages.
ENGINE_DIR = Path(sys.prefix).parent
DEFAULT_ORIGINS = ("tauri://localhost", "http://tauri.localhost", "http://localhost:1420")
WINDOWS = sys.platform == "win32"
# Where uv puts the interpreter inside a venv.
VENV_PYTHON = "Scripts/python.exe" if WINDOWS else "bin/python"


def default_data_dir(env: Mapping[str, str], windows: bool = WINDOWS) -> Path:
    """Same default as the desktop app (`data_dir` in `src-tauri/src/engine/location.rs`)."""
    if windows:
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
        return Path(base) / "VoiceGui/data"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(base) / "voicegui/data"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    token: str
    fake: bool = False
    port: int = 0
    ui_dir: Path | None = None
    worker_dir: Path = ENGINE_DIR / "workers/qwen"
    worker_python: Path = ENGINE_DIR / "workers/qwen/.venv" / VENV_PYTHON
    allowed_origins: tuple[str, ...] = DEFAULT_ORIGINS
    idle_timeout_s: float = 300.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **overrides) -> "Settings":
        """VOICEGUI_* variables; `overrides` (command line) that are not None take priority."""
        env = os.environ if env is None else env
        worker_dir = Path(env.get("VOICEGUI_WORKER_DIR") or ENGINE_DIR / "workers/qwen")
        origins = env.get("VOICEGUI_ALLOWED_ORIGINS")
        values = {
            "data_dir": Path(env.get("VOICEGUI_DATA_DIR") or default_data_dir(env)),
            "token": env.get("VOICEGUI_TOKEN") or "",
            "fake": env.get("VOICEGUI_FAKE") == "1",
            "worker_dir": worker_dir,
            "worker_python": Path(env.get("VOICEGUI_WORKER_PYTHON") or worker_dir / ".venv" / VENV_PYTHON),
            "allowed_origins": tuple(o for o in origins.split(",") if o) if origins else DEFAULT_ORIGINS,
            "idle_timeout_s": float(env.get("VOICEGUI_IDLE_TIMEOUT_S") or 300),
        }
        values.update({k: v for k, v in overrides.items() if v is not None})
        if not values["token"]:
            import secrets

            values["token"] = secrets.token_urlsafe(32)
        return cls(**values)
