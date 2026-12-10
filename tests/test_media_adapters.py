from pathlib import Path
from core.types import OrderDraft, Transcription
from adapters.asr import CallableASR
from adapters.vision import VisionAdapter


def test_audio_missing_and_empty_failures_are_explicit(tmp_path):
    missing = CallableASR(lambda _path: ("", 0.0)).transcribe(str(tmp_path / "missing.wav"))
    assert missing == Transcription("", None, "audio_file_not_found")
    audio = tmp_path / "blank.wav"
    audio.write_bytes(b"audio fixture")
    empty = CallableASR(lambda _path: ("  ", 0.2)).transcribe(str(audio))
    assert empty.error == "empty_transcription"
    assert empty.text == ""


def test_audio_recognizer_failure_is_captured_without_path(tmp_path):
    audio = tmp_path / "private-name.wav"
    audio.write_bytes(b"audio fixture")
    result = CallableASR(lambda _path: (_ for _ in ()).throw(RuntimeError("secret path"))).transcribe(str(audio))
    assert result.error == "asr_failed:RuntimeError"
    assert "private-name" not in result.error
    assert "secret" not in result.error


def test_hosted_asr_converts_simplified_chinese_when_converter_is_supplied(tmp_path):
    audio = tmp_path / "fixture.wav"
    audio.write_bytes(b"audio fixture")
    class ConvertToTraditional:
        def convert(self, text):
            return text.replace("这", "這")
    result = CallableASR(lambda _path: ("这是一杯茶", 0.88), converter=ConvertToTraditional()).transcribe(str(audio))
    assert result.text == "這是一杯茶"
    assert result.confidence == 0.88
    assert result.error is None


class FakeOCR:
    def __init__(self, text):
        self.text = text

    def extract_text(self, _path):
        return self.text


def test_blurry_or_missing_ocr_fields_remain_unknown_and_multi_drink_split(tmp_path):
    image = tmp_path / "course-fixture.png"
    image.write_bytes(b"fake image")
    lines = "王小明：四季春 M 半糖\n李小華：珍珠奶茶，數量 2"

    def parse_shared_nlu(text):
        assert text == lines
        return [
            OrderDraft(person="王小明", item_query="四季春", size="M", sugar="半糖", ice=None, qty=1,
                       field_confidence={"person": 0.9, "item_query": 0.8, "ice": None}, needs_confirmation=True),
            OrderDraft(person="李小華", item_query="珍珠奶茶", size=None, sugar=None, ice=None, qty=2,
                       field_confidence={"person": 0.9, "item_query": 0.7}, needs_confirmation=True),
        ]

    adapter = VisionAdapter(ocr=FakeOCR(lines), draft_parser=parse_shared_nlu)
    drafts = adapter.extract_orders(str(image))
    assert len(drafts) == 2
    assert drafts[0].ice is None
    assert drafts[1].size is None
    assert drafts[1].qty == 2
    assert all(draft.needs_confirmation for draft in drafts)


def test_ocr_missing_file_and_blank_image_return_no_drafts(tmp_path):
    adapter = VisionAdapter(ocr=FakeOCR(""), draft_parser=lambda _text: [OrderDraft(item_query="guess")])
    assert adapter.extract_text(str(tmp_path / "missing.png")).error == "image_file_not_found"
    image = tmp_path / "blank.png"
    image.write_bytes(b"fake")
    assert adapter.extract_text(str(image)).error == "empty_ocr"
    assert adapter.extract_orders(str(image)) == []


def test_extract_orders_requires_shared_parser(tmp_path):
    image = tmp_path / "fixture.png"
    image.write_bytes(b"fake")
    adapter = VisionAdapter(ocr=FakeOCR("Wang 四季春"))
    try:
        adapter.extract_orders(str(image))
    except RuntimeError as exc:
        assert "shared NLU" in str(exc)
    else:
        raise AssertionError("expected explicit missing shared NLU integration")


def test_adapter_imports_do_not_load_large_model_packages():
    import sys
    import adapters.asr
    import adapters.vision
    assert "torch" not in sys.modules
    assert "transformers" not in sys.modules
    assert "whisper" not in sys.modules
    assert "pytesseract" not in sys.modules
