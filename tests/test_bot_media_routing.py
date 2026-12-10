import pytest
from contract import Event, Reply
from core.types import Transcription
import bot


@pytest.fixture(autouse=True)
def reset_input_adapters():
    bot.configure_input_adapters()
    yield
    bot.configure_input_adapters()


class FakeASR:
    def __init__(self, result):
        self.result = result
        self.paths = []

    def transcribe(self, path):
        self.paths.append(path)
        return self.result


class FakeVision:
    def __init__(self, result):
        self.result = result
        self.paths = []

    def extract_text(self, path):
        self.paths.append(path)
        return self.result


def make_event(event_id, kind, *, text=None, file=None):
    return Event(id=event_id, ts="2026-12-10T00:00:00Z", user="Amy", type=kind, text=text, file=file)


def test_text_audio_and_image_all_use_the_same_text_handler():
    seen = []
    asr = FakeASR(Transcription("我要四季春", 0.9))
    vision = FakeVision(Transcription("Amy 四季春 半糖", None))

    def shared_handler(event, text, state):
        seen.append((event.type, text))
        return state, [Reply(to_event=event.id, user=event.user, text="已送到共同解析流程", kind="confirm")]

    bot.configure_input_adapters(asr=asr, vision=vision, text_handler=shared_handler)
    state = bot.new_state()
    for event in [
        make_event("t1", "text", text="文字訂單"),
        make_event("a1", "audio", file="audio.m4a"),
        make_event("i1", "image", file="order.jpg"),
    ]:
        state, replies = bot.handle(event, state)
        assert replies[0].kind == "confirm"
    assert seen == [
        ("text", "文字訂單"),
        ("audio", "我要四季春"),
        ("image", "Amy 四季春 半糖"),
    ]
    assert asr.paths == ["audio.m4a"]
    assert vision.paths == ["order.jpg"]


def test_low_confidence_and_failed_media_do_not_reach_text_handler():
    calls = []
    bot.configure_input_adapters(
        asr=FakeASR(Transcription("可能是珍珠奶茶", 0.2)),
        vision=FakeVision(Transcription("", None, "empty_ocr")),
        text_handler=lambda event, text, state: (calls.append(text) or state, []),
    )
    state = bot.new_state()
    state, audio_replies = bot.handle(make_event("a2", "audio", file="unclear.m4a"), state)
    state, image_replies = bot.handle(make_event("i2", "image", file="blank.jpg"), state)
    assert not calls
    assert all(reply.kind == "clarify" for reply in audio_replies + image_replies)


def test_duplicate_media_event_is_not_processed_twice():
    calls = []
    bot.configure_input_adapters(
        asr=FakeASR(Transcription("四季春", 0.9)),
        vision=FakeVision(Transcription("", None, "empty_ocr")),
        text_handler=lambda event, text, state: (state, calls.append(text) or []),
    )
    state = bot.new_state()
    event = make_event("a3", "audio", file="once.m4a")
    bot.handle(event, state)
    _, replies = bot.handle(event, state)
    assert calls == ["四季春"]
    assert replies == []


def test_low_audio_confidence_can_be_configured():
    calls = []
    bot.configure_input_adapters(
        asr=FakeASR(Transcription("四季春", 0.49)),
        vision=FakeVision(Transcription("", None, "empty_ocr")),
        text_handler=lambda event, text, state: (state, calls.append(text) or []),
        min_audio_confidence=0.4,
    )
    _, replies = bot.handle(make_event("a4", "audio", file="audio.m4a"), bot.new_state())
    assert calls == ["四季春"]
    assert replies == []



def test_audio_transcription_reaches_nlu_and_core(monkeypatch, tmp_path):
    import os
    from unittest.mock import patch
    from adapters import nlu_gemini

    audio = tmp_path / "course-audio.m4a"
    audio.write_bytes(b"synthetic audio")
    bot.configure_input_adapters(asr=FakeASR(Transcription("\u56db\u5b63\u6625\u9752\u8336", 0.95)))
    response = {"operations": [{
        "type": "add", "person": None, "item_query": "\u56db\u5b63\u6625\u9752\u8336",
        "item_id": "TE03", "size": "L", "sugar": "\u534a\u7cd6", "ice": "\u5c11\u51b0", "qty": 1,
    }]}
    with patch.dict(os.environ, {"ORDER_BOT_NLU": "gemini", "ORDER_BOT_LLM_CACHE": "off"}):
        with patch.object(nlu_gemini, "generate_json", return_value=response):
            state, replies = bot.handle(make_event("audio-core", "audio", file=str(audio)), bot.new_state())
    rows = bot.export_table(state)
    assert len(rows) == 1
    assert rows[0].item_id == "TE03"
    assert rows[0].size == "L"
    assert replies[0].kind == "confirm"


def test_photo_ocr_text_can_create_multiple_orders_through_shared_nlu(monkeypatch, tmp_path):
    import os
    from unittest.mock import patch
    from adapters import nlu_gemini

    image = tmp_path / "synthetic-orders.jpg"
    image.write_bytes(b"synthetic image")
    ocr_text = "\u6e2c\u8a66\u7532 \u56db\u5b63\u6625\u9752\u8336\n\u6e2c\u8a66\u4e59 \u73cd\u73e0\u5976\u8336"
    bot.configure_input_adapters(vision=FakeVision(Transcription(ocr_text, None)))
    response = {"operations": [
        {"type": "add", "person": "\u6e2c\u8a66\u7532", "item_query": "\u56db\u5b63\u6625\u9752\u8336", "item_id": "TE03", "size": "M", "sugar": "\u534a\u7cd6", "ice": "\u5c11\u51b0", "qty": 1},
        {"type": "add", "person": "\u6e2c\u8a66\u4e59", "item_query": "\u73cd\u73e0\u5976\u8336", "item_id": "CH02", "size": "L", "sugar": "\u7121\u7cd6", "ice": "\u53bb\u51b0", "qty": 2},
    ]}
    with patch.dict(os.environ, {"ORDER_BOT_NLU": "gemini", "ORDER_BOT_LLM_CACHE": "off"}):
        with patch.object(nlu_gemini, "generate_json", return_value=response):
            state, replies = bot.handle(make_event("image-core", "image", file=str(image)), bot.new_state())
    rows = bot.export_table(state)
    assert [(row.person, row.item_id, row.qty) for row in rows] == [
        ("\u6e2c\u8a66\u7532", "TE03", 1),
        ("\u6e2c\u8a66\u4e59", "CH02", 2),
    ]
    assert len(replies) == 2
    assert all(reply.kind == "confirm" for reply in replies)



def test_low_confidence_image_does_not_reach_nlu():
    calls = []
    bot.configure_input_adapters(
        asr=FakeASR(Transcription("", None, "unused")),
        vision=FakeVision(Transcription("ocr text", 0.5964)),
        text_handler=lambda event, text, state: (state, calls.append(text) or []),
    )
    state, replies = bot.handle(make_event("low-ocr", "image", file="blurry.jpg"), bot.new_state())
    assert not calls
    assert len(replies) == 1
    assert replies[0].kind == "clarify"
