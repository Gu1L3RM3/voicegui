import pytest

from voicegui.domain.errors import DomainError, ErrorCode
from voicegui.domain.models import (
    ExportFormat,
    Language,
    Segment,
    validate_speed,
    validate_text,
    validate_voice_name,
)
from voicegui.i18n import LOCALES, use_locale


def code_of(fn):
    with pytest.raises(DomainError) as caught:
        fn()
    return caught.value.code


def test_segment_duration():
    assert Segment(1.0, 13.5).duration_s == pytest.approx(12.5)


@pytest.mark.parametrize(("start", "end"), [(-1, 5), (0, 2.9), (0, 30.1), (5, 5), (9, 3), (float("nan"), 5)])
def test_segment_rejects_out_of_bounds(start, end):
    assert code_of(lambda: Segment(start, end)) == ErrorCode.SEGMENT_INVALID


def test_segment_accepts_limits():
    Segment(0, 3)
    Segment(0, 30)


def test_languages_cover_the_model():
    assert len(Language) == 10
    assert Language("pt").model_name == "portuguese"
    assert Language.PT.label == "Portuguese"
    with use_locale("pt"):
        assert Language.PT.label == "Português"
    assert {lang.model_name for lang in Language} == {
        "chinese", "english", "german", "italian", "portuguese",
        "spanish", "japanese", "korean", "french", "russian",
    }


def test_export_formats():
    assert [f.value for f in ExportFormat] == ["wav", "mp3", "flac", "ogg", "m4a"]


def test_voice_name_is_trimmed_and_bounded():
    assert validate_voice_name("  Minha voz  ") == "Minha voz"
    assert code_of(lambda: validate_voice_name("   ")) == ErrorCode.INVALID_NAME
    assert code_of(lambda: validate_voice_name("x" * 61)) == ErrorCode.INVALID_NAME


def test_text_limits():
    assert validate_text("  Olá.  ") == "Olá."
    assert code_of(lambda: validate_text(" \n ")) == ErrorCode.EMPTY_TEXT
    assert code_of(lambda: validate_text("a" * 10_001)) == ErrorCode.TEXT_TOO_LONG


def test_speed_limits():
    assert validate_speed(0.75) == 0.75
    assert validate_speed(1.5) == 1.5
    for bad in (0.74, 1.51, float("inf")):
        assert code_of(lambda: validate_speed(bad)) == ErrorCode.INVALID_SPEED


def test_every_error_code_has_a_message_in_every_locale():
    for locale in LOCALES:
        with use_locale(locale):
            for code in ErrorCode:
                message = DomainError(code).message
                assert message and message[0].isupper() or message.startswith("ffmpeg")
