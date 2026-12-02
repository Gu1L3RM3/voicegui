"""Machine diagnostics: what VoiceGui is missing and how to fix it."""

import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from ...domain.models import Check
from ...i18n import has_message, tr
from ...ports import Recorder, Transcriber

log = logging.getLogger(__name__)

VOICE_MODEL = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
_SETUP = "check.setup.fix"


def default_hf_cache(env: Mapping[str, str] | None = None) -> Path:
    """Same rule huggingface_hub uses to find its cache."""
    env = os.environ if env is None else env
    explicit = env.get("HF_HUB_CACHE") or env.get("HUGGINGFACE_HUB_CACHE")
    if explicit:
        return Path(explicit).expanduser()
    cache = env.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    home = env.get("HF_HOME") or str(Path(cache) / "huggingface")
    return Path(home).expanduser() / "hub"


class SystemProbe:
    def __init__(
        self,
        worker_python: Path,
        recorder: Recorder,
        transcriber: Transcriber,
        hf_cache: Path | None = None,
        nvidia_smi: str = "nvidia-smi",
        which: Callable[[str], str | None] = shutil.which,
        timeout_s: float = 5.0,
        recorder_tool: str | None = "pw-record",
        windows: bool = sys.platform == "win32",
    ) -> None:
        self._worker_python = worker_python
        self._recorder = recorder
        self._transcriber = transcriber
        self._hf_cache = hf_cache or default_hf_cache()
        self._nvidia_smi = nvidia_smi
        self._which = which
        self._timeout_s = timeout_s
        self._recorder_tool = recorder_tool
        self._windows = windows

    def checks(self) -> list[Check]:
        items = (
            ("gpu", self._gpu, "check.gpu.fix"),
            ("voice_model", self._voice_model, _SETUP),
            ("worker", self._worker, _SETUP),
            ("ffmpeg", self._ffmpeg, "check.ffmpeg.fix"),
            ("microphone", self._microphone, "check.microphone.fix"),
            ("transcription", self._transcription, "check.transcription.fix"),
        )
        return [self._check(*item) for item in items]

    def _check(self, key: str, run: Callable[[], tuple[bool, str]], fix_key: str) -> Check:
        try:
            ok, detail = run()
        except Exception as error:  # one broken check does not break the whole report
            log.warning("check %s failed: %s", key, error)
            ok, detail = False, tr("check.failed")
        return Check(key, tr(f"check.{key}"), ok, detail, None if ok else tr(self._fix(fix_key)))

    def _fix(self, key: str) -> str:
        """Windows has its own instructions for some fixes (`<key>.windows`)."""
        return f"{key}.windows" if self._windows and has_message(f"{key}.windows") else key

    def _gpu(self) -> tuple[bool, str]:
        query = ["--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"]
        try:
            output = subprocess.run(
                [self._nvidia_smi, *query],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=self._timeout_s,
                check=True,
            ).stdout.strip()
            name, total, free = (field.strip() for field in output.splitlines()[0].rsplit(",", 2))
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            return False, tr("check.gpu.missing")
        return True, tr("check.gpu.ok", name=name, free=free, total=total)

    def _voice_model(self) -> tuple[bool, str]:
        folder = self._hf_cache / f"models--{VOICE_MODEL.replace('/', '--')}" / "snapshots"
        for snapshot in folder.glob("*"):
            # is_file follows the symlink: an incomplete download does not count
            if (snapshot / "config.json").is_file() and any(
                p.is_file() for p in snapshot.glob("*.safetensors")
            ):
                return True, tr("check.voice_model.ok", model=VOICE_MODEL)
        return False, tr("check.voice_model.missing", model=VOICE_MODEL)

    def _worker(self) -> tuple[bool, str]:
        if self._worker_python.is_file():
            return True, tr("check.worker.ok")
        return False, tr("check.worker.missing", path=self._worker_python)

    def _ffmpeg(self) -> tuple[bool, str]:
        missing = [tool for tool in ("ffmpeg", "ffprobe") if not self._which(tool)]
        if missing:
            return False, tr("check.ffmpeg.missing", tools=", ".join(missing))
        return True, tr("check.ffmpeg.ok")

    def _microphone(self) -> tuple[bool, str]:
        if self._recorder_tool and not self._which(self._recorder_tool):
            return False, tr("check.microphone.no_recorder")
        devices = self._recorder.devices()
        if not devices:
            return False, tr("check.microphone.none")
        return True, tr("check.microphone.ok", name=devices[0].name)

    def _transcription(self) -> tuple[bool, str]:
        if self._transcriber.available():
            return True, tr("check.transcription.ok")
        return False, tr("check.transcription.missing")
