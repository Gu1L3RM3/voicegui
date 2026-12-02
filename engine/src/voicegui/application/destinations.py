"""Where the user may save files."""

from pathlib import Path

from ..domain.errors import DomainError, ErrorCode


class DestinationPolicy:
    """Requires an absolute path, in an existing folder, outside the VoiceGui data."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def check(self, destination: str) -> Path:
        path = Path(destination)
        try:
            valid = path.is_absolute() and path.parent.is_dir() and not path.is_dir()
            inside = valid and path.resolve().is_relative_to(self._data_dir.resolve())
        except (OSError, ValueError):
            valid = inside = False
        if inside:
            raise DomainError(ErrorCode.EXPORT_FAILED, "error.destination_inside_data")
        if not valid:
            raise DomainError(ErrorCode.EXPORT_FAILED, detail=f"invalid destination: {destination!r}")
        return path
