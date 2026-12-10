from contract import Event, Reply
from core.types import Transcription
import bot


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
