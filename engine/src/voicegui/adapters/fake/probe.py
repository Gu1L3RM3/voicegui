"""Demo diagnostics: everything is fine."""

from ...domain.models import Check
from ...i18n import tr

_ITEMS = ("gpu", "voice_model", "worker", "ffmpeg", "microphone", "transcription")


class FakeProbe:
    def checks(self) -> list[Check]:
        return [Check(key, tr(f"check.{key}"), True, tr("check.demo")) for key in _ITEMS]
