from tools.evaluate_media import character_error_rate, normalized_characters


def test_character_error_rate_ignores_spaces_and_punctuation():
    assert normalized_characters("大杯，半糖 少冰") == "大杯半糖少冰"
    assert character_error_rate("大杯，半糖 少冰", "大杯半糖少冰") == 0


def test_character_error_rate_reports_substitution():
    assert character_error_rate("四季春", "四級春") == 1 / 3
    assert character_error_rate("", "四季春") is None
