import pytest

from voicegui.application.sources import TranscribeSegment, ensure_within
from voicegui.domain.errors import ErrorCode
from voicegui.domain.models import Language, Segment


def test_upload_becomes_a_decoded_source(world):
    upload = world.audio(("pause", 1), ("speech", 8), ("pause", 1), ("speech", 8))
    source = world.create_source().execute(upload, "../pasta/Minha\x00 voz.wav")
    assert world.sources.get(source.id) == source
    assert source.filename == "Minha voz.wav"
    assert source.duration_s == pytest.approx(18, abs=0.01)
    assert len(source.peaks) == 400 and max(source.peaks) == 1
    assert source.suggested.start_s == pytest.approx(0.85, abs=0.05)
    assert source.suggested.end_s == pytest.approx(9.2, abs=0.1)
    assert world.sources.audio_path(source.id).is_file()
    assert upload.is_file() and world.leftovers() == []


@pytest.mark.parametrize(("name", "expected"), [("", "audio"), ("\n\t", "audio"), ("a" * 400, "a" * 200)])
def test_filename_is_cleaned(world, name, expected):
    assert world.create_source().execute(world.audio(("speech", 4)), name).filename == expected


@pytest.mark.parametrize(("seconds", "code"), [(2.9, ErrorCode.AUDIO_TOO_SHORT), (600.5, ErrorCode.AUDIO_TOO_LONG)])
def test_duration_limits(world, code_of, seconds, code):
    upload = world.audio(("speech", seconds))
    assert code_of(lambda: world.create_source().execute(upload, "a.wav")) == code
    assert list((world.root / "sources").iterdir()) == [] and world.leftovers() == []


def test_accepts_the_limits(world):
    assert world.create_source().execute(world.audio(("speech", 3)), "a.wav").suggested == Segment(0, 3)


def test_segment_must_fit_in_the_source(world, code_of):
    source = world.create_source().execute(world.audio(("speech", 5)), "a.wav")
    ensure_within(source, Segment(0, 5.02))  # rounding slack
    assert code_of(lambda: ensure_within(source, Segment(1, 6))) == ErrorCode.SEGMENT_INVALID


class Transcriber:
    def __init__(self, available=True):
        self.ready, self.heard = available, []

    def available(self):
        return self.ready

    def transcribe(self, wav, language):
        self.heard.append((wav.is_file(), wav.stat().st_size, language))
        return "  Olá.  "


def transcribe(world, transcriber):
    return TranscribeSegment(world.sources, world.converter, transcriber, world.workspace)


def test_transcribes_only_the_chosen_segment(world):
    source = world.create_source().execute(world.audio(("speech", 20)), "a.wav")
    transcriber = Transcriber()
    assert transcribe(world, transcriber).execute(source.id, Segment(2, 6), Language.EN) == "Olá."
    [(existed, size, language)] = transcriber.heard
    assert existed and language == Language.EN
    assert size == pytest.approx(4.5 * 96_000, rel=0.01)
    assert world.leftovers() == []


def test_transcription_errors(world, code_of):
    source = world.create_source().execute(world.audio(("speech", 5)), "a.wav")
    use_case = transcribe(world, Transcriber(available=False))
    assert code_of(
        lambda: use_case.execute(source.id, Segment(0, 4), Language.PT)
    ) == ErrorCode.TRANSCRIBER_UNAVAILABLE
    assert code_of(lambda: use_case.execute("f" * 32, Segment(0, 4), Language.PT)) == ErrorCode.SOURCE_NOT_FOUND
    assert code_of(lambda: use_case.execute(source.id, Segment(0, 9), Language.PT)) == ErrorCode.SEGMENT_INVALID
