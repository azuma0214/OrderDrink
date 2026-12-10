"""Contract adapter joining LINE Events, media adapters, NLU, and core logic."""
from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from typing import Any

from contract import Reply
from adapters.asr import WhisperASR
from adapters.vision import VisionAdapter
from adapters.fake import FakeNLU, load_menu_candidates
from core.logic import apply_operation, close_orders, export_orders
from core.types import OrderContext, OrderState, ParseContext, Transcription
from adapters.menu_match import MenuMatcher

TextHandler = Callable[[Any, str, Any], tuple[Any, list[Reply]]]
DEFAULT_MIN_AUDIO_CONFIDENCE = 0.7584  # provisional: CER <= 0.10, zero false accepts on 5 Whisper small clips
DEFAULT_MIN_IMAGE_CONFIDENCE = 0.65  # provisional: rejects the single low-confidence OCR dev image


class InputAdapters:
    def __init__(self, asr: Any, vision: Any, text_handler: TextHandler | None, min_audio_confidence: float, min_image_confidence: float):
        if not 0 <= min_audio_confidence <= 1 or not 0 <= min_image_confidence <= 1:
            raise ValueError("media confidence thresholds must be between 0 and 1")
        self.asr = asr
        self.vision = vision
        self.text_handler = text_handler
        self.min_audio_confidence = min_audio_confidence
        self.min_image_confidence = min_image_confidence


_inputs = InputAdapters(WhisperASR(), VisionAdapter(), None, DEFAULT_MIN_AUDIO_CONFIDENCE, DEFAULT_MIN_IMAGE_CONFIDENCE)
_menu_matcher = MenuMatcher()


def configure_input_adapters(
    *, asr: Any | None = None, vision: Any | None = None,
    text_handler: TextHandler | None = None,
    min_audio_confidence: float = DEFAULT_MIN_AUDIO_CONFIDENCE,
    min_image_confidence: float = DEFAULT_MIN_IMAGE_CONFIDENCE,
) -> None:
    """Inject media ports and, optionally, a shared text/core callback for tests."""
    global _inputs
    _inputs = InputAdapters(
        asr=asr if asr is not None else WhisperASR(),
        vision=vision if vision is not None else VisionAdapter(),
        text_handler=text_handler,
        min_audio_confidence=min_audio_confidence,
        min_image_confidence=min_image_confidence,
    )


def _selected_nlu():
    """Choose an NLU adapter; fake remains the safe default for CI."""
    name = os.environ.get("ORDER_BOT_NLU", os.environ.get("NLU", "fake")).strip().lower()
    if name == "fake":
        return FakeNLU()
    module_name = f"adapters.nlu_{name}"
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise RuntimeError(f"NLU={name!r} is unavailable; configure an installed adapter.") from exc
    factory = getattr(module, "build_adapter", None)
    if not callable(factory):
        raise RuntimeError(f"{module_name} must provide build_adapter().")
    return factory()


def warmup_media_adapters() -> str | None:
    """Warm ASR weights before serving requests; return only a safe error code."""
    warmup = getattr(_inputs.asr, "warmup", None)
    if not callable(warmup):
        return None
    try:
        warmup()
        return None
    except Exception as exc:
        return type(exc).__name__


def new_state() -> OrderState:
    return OrderState()


def _parse_context(state: OrderState, author: str) -> ParseContext:
    orders = tuple(
        OrderContext(
            order_id=order.order_id, person=order.person, item_id=order.item_id,
            item_query=order.item_query, size=order.size, sugar=order.sugar,
            ice=order.ice, qty=order.qty, status=order.status,
        )
        for order in state.orders if order.status != "cancelled"
    )
    pending = tuple(order.order_id for order in state.orders if order.status == "\u5f85\u78ba\u8a8d")
    return ParseContext(author=author, orders=orders, pending_order_ids=pending, is_closed=state.is_closed)


def _reply(event: Any, text: str, kind: str = "clarify") -> Reply:
    return Reply(to_event=event.id, user=event.user, text=text, kind=kind)


def _process_text(event: Any, text: str, state: OrderState) -> tuple[OrderState, list[Reply]]:
    if not text.strip() or state.is_closed:
        return state, []
    if text.strip() == "/結單":
        return state, [close_orders(state, event.id, event.user)]
    nlu = _selected_nlu()
    candidates = load_menu_candidates()
    operations = nlu.parse_message(text, _parse_context(state, event.user), candidates)
    replies = []
    for operation in operations:
        if operation.type == "add":
            # NLU may suggest an item_id, but only a unique exact menu name/alias
            # is allowed to resolve it. Fuzzy hits remain unresolved for core clarification.
            match = _menu_matcher.resolve(operation.item_query or "")
            operation.item_id = (
                match.item_id if match is not None and match.method == "exact"
                and not match.needs_confirmation else None
            )
        replies.extend(apply_operation(state, event.user, event.id, operation))
    return state, replies


def _forward_text(event: Any, text: str, state: OrderState):
    if _inputs.text_handler is not None:
        try:
            return _inputs.text_handler(event, text, state)
        except Exception:
            return state, [_reply(event, "\u76ee\u524d\u7121\u6cd5\u8655\u7406\u9019\u5247\u8a0a\u606f\uff0c\u8acb\u7a0d\u5f8c\u91cd\u8a66\u3002")]
    return _process_text(event, text, state)


def _as_transcription(value: Any, *, media: str) -> Transcription:
    if isinstance(value, Transcription):
        return value
    if isinstance(value, str):  # compatibility with the original string-returning ports
        return Transcription(value, None, None if value.strip() else f"empty_{media}")
    return Transcription("", None, f"invalid_{media}_adapter_result")


def _media_reply(event: Any, result: Transcription, state: OrderState, *, audio: bool):
    if result.error or not result.text.strip():
        message = (
            "\u8a9e\u97f3\u6c92\u6709\u8fa8\u8b58\u6210\u529f\uff0c\u8acb\u518d\u50b3\u4e00\u6b21\u6e05\u695a\u7684\u8a9e\u97f3\uff0c\u6216\u6539\u7528\u6587\u5b57\u4e0b\u55ae\u3002"
            if audio else "\u7167\u7247\u6587\u5b57\u6c92\u6709\u8fa8\u8b58\u6210\u529f\uff0c\u8acb\u62cd\u6e05\u695a\u4e00\u9ede\uff0c\u6216\u6539\u7528\u6587\u5b57\u4e0b\u55ae\u3002"
        )
        return state, [_reply(event, message)]
    if audio and result.confidence is not None and result.confidence < _inputs.min_audio_confidence:
        return state, [_reply(event, "\u8a9e\u97f3\u5167\u5bb9\u4e0d\u592a\u6e05\u695a\uff0c\u8acb\u518d\u8aaa\u4e00\u6b21\u6216\u6539\u7528\u6587\u5b57\u4e0b\u55ae\u3002")]
    if not audio and result.confidence is not None and result.confidence < _inputs.min_image_confidence:
        return state, [_reply(event, "\u7167\u7247\u6587\u5b57\u8fa8\u8b58\u4fe1\u5fc3\u4e0d\u8db3\uff0c\u8acb\u91cd\u62cd\u6e05\u695a\u7167\u7247\u6216\u6539\u7528\u6587\u5b57\u4e0b\u55ae\u3002")]
    return _forward_text(event, result.text, state)


def handle(event, state):
    """Convert media to text, then use the same NLU/core path as text Events."""
    if event.id in state.seen_event_ids:
        return state, []
    state.seen_event_ids.add(event.id)
    if state.is_closed or event.type == "sticker":
        return state, []
    if event.type == "text":
        return _forward_text(event, event.text or "", state)
    if event.type == "audio":
        result = _as_transcription(_inputs.asr.transcribe(event.file or ""), media="audio")
        return _media_reply(event, result, state, audio=True)
    if event.type == "image":
        result = _as_transcription(_inputs.vision.extract_text(event.file or ""), media="image")
        return _media_reply(event, result, state, audio=False)
    return state, []


def export_table(state):
    return export_orders(state)
