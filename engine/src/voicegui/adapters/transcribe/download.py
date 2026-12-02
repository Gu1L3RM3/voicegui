"""Downloads the transcription model: python -m voicegui.adapters.transcribe.download"""

import sys
from collections.abc import Callable

from .whisper import MODEL


def _fetch(name: str) -> str:
    from faster_whisper.utils import download_model

    return download_model(name)


def main(fetch: Callable[[str], str] = _fetch) -> int:
    print(f"Downloading the transcription model ({MODEL}, about 500 MB)...", flush=True)
    try:
        path = fetch(MODEL)
    except Exception as error:
        print(f"Could not download the model: {error}", file=sys.stderr)
        return 1
    print(f"Model ready at {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
