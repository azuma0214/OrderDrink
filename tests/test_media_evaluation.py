from tools.evaluate_media import character_error_rate, normalized_characters


def test_character_error_rate_ignores_spaces_and_punctuation():
    assert normalized_characters("\u5927\u676f\uff0c\u534a\u7cd6 \u5c11\u51b0") == "\u5927\u676f\u534a\u7cd6\u5c11\u51b0"
    assert character_error_rate("\u5927\u676f\uff0c\u534a\u7cd6 \u5c11\u51b0", "\u5927\u676f\u534a\u7cd6\u5c11\u51b0") == 0


def test_character_error_rate_reports_substitution():
    assert character_error_rate("\u56db\u5b63\u6625", "\u56db\u7d1a\u6625") == 1 / 3
    assert character_error_rate("", "\u56db\u5b63\u6625") is None


def test_failed_or_blank_recognition_is_not_a_cer_score():
    from tools.evaluate_media import evaluation_cer
    ref = "\u4e00\u676f\u98f2\u6599"
    assert evaluation_cer(ref, "", error="asr_failed:ModuleNotFoundError") is None
    assert evaluation_cer(ref, "", error=None) is None
    assert evaluation_cer(ref, "\u4e00\u676f\u8336", error=None) == 0.5
