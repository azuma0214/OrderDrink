"""Connect contract Events, replaceable adapters, and deterministic core logic."""
from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from typing import Any

from adapters.asr import WhisperASR
from adapters.fake import FakeNLU, load_menu_candidates
from adapters.menu_match import MenuMatcher
from adapters.vision import VisionAdapter
from contract import Reply
from core.logic import apply_operation, build_close_summary, export_orders, state_summary
from core.types import OrderContext, OrderState, ParseContext, Transcription


TextHandler = Callable[[Any, str, Any], tuple[Any, list[Reply]]]
DEFAULT_MIN_AUDIO_CONFIDENCE = 0.55


class InputAdapters:
    """Injectable media ports, primarily for tests and alternate deployments."""

    def __init__(self, asr: Any, vision: Any, text_handler: TextHandler | None, min_audio_confidence: float):
        if not 0 <= min_audio_confidence <= 1:
            raise ValueError("min_audio_confidence must be between 0 and 1")
        self.asr = asr
        self.vision = vision
        self.text_handler = text_handler
        self.min_audio_confidence = min_audio_confidence


_inputs = InputAdapters(WhisperASR(), VisionAdapter(), None, DEFAULT_MIN_AUDIO_CONFIDENCE)
_menu_matcher = MenuMatcher()


def configure_input_adapters(
    *, asr: Any | None = None, vision: Any | None = None,
    text_handler: TextHandler | None = None,
    min_audio_confidence: float = DEFAULT_MIN_AUDIO_CONFIDENCE,
) -> None:
    """Replace media adapters and optionally the shared text handler."""
    global _inputs
    _inputs = InputAdapters(
        asr=asr if asr is not None else WhisperASR(),
        vision=vision if vision is not None else VisionAdapter(),
        text_handler=text_handler,
        min_audio_confidence=min_audio_confidence,
    )


def _selected_nlu():
    """Choose an NLU adapter; fake remains the default for CI."""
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


def new_state() -> OrderState:
    return OrderState()


def _parse_context(state: OrderState, author: str) -> ParseContext:
    orders = tuple(
        OrderContext(
            order_id=order.order_id,
            person=order.person,
            created_by=order.created_by,
            item_id=order.item_id,
            item_query=order.item_query,
            size=order.size,
            sugar=order.sugar,
            ice=order.ice,
            qty=order.qty,
            status=order.status,
        )
        for order in state.orders
        if order.status != "cancelled"
    )
    pending = tuple(order.order_id for order in state.orders if order.status == "待確認")
    return ParseContext(
        author=author,
        orders=orders,
        pending_order_ids=pending,
        is_closed=state.is_closed,
        summary=state_summary(state),
    )


def _reply(event: Any, text: str, kind: str = "clarify") -> Reply:
    return Reply(to_event=event.id, user=event.user, text=text, kind=kind)


def _process_text(event: Any, text: str, state: OrderState) -> tuple[OrderState, list[Reply]]:
    if not text.strip() or state.is_closed:
        return state, []
    nlu = _selected_nlu()
    candidates = load_menu_candidates()
    operations = nlu.parse_message(text, _parse_context(state, event.user), candidates)
    replies = []
    for operation in operations:
        if operation.type == "add":
            # Exact menu names and aliases are deterministic. Fuzzy matches stay
            # unresolved so the core asks instead of guessing an item.
            match = _menu_matcher.resolve(operation.item_query or "", candidates)
            operation.item_id = (
                match.item_id
                if match is not None and match.method == "exact" and not match.needs_confirmation
                else None
            )
        replies.extend(apply_operation(state, event.user, event.id, operation))
    return state, replies


def _forward_text(event: Any, text: str, state: OrderState):
    if _inputs.text_handler is not None:
        try:
            return _inputs.text_handler(event, text, state)
        except Exception:
            return state, [_reply(event, "目前無法處理這則訊息，請稍後重試。", "other")]
    return _process_text(event, text, state)


def _as_transcription(value: Any, *, media: str) -> Transcription:
    if isinstance(value, Transcription):
        return value
    if isinstance(value, str):
        return Transcription(value, None, None if value.strip() else f"empty_{media}")
    return Transcription("", None, f"invalid_{media}_adapter_result")


def _media_reply(event: Any, result: Transcription, state: OrderState, *, audio: bool):
    if result.error or not result.text.strip():
        message = (
            "語音沒有辨識成功，請再傳一次清楚的語音，或改用文字下單。"
            if audio else "照片文字沒有辨識成功，請拍清楚一點，或改用文字下單。"
        )
        return state, [_reply(event, message)]
    if audio and result.confidence is not None and result.confidence < _inputs.min_audio_confidence:
        return state, [_reply(event, "語音內容不太清楚，請再說一次或改用文字下單。")]
    return _forward_text(event, result.text, state)


def handle(event, state):
    """Handle one event, deduplicate it, and route text/audio/image to the ports."""
    if event.id in state.seen_event_ids:
        return state, []
    state.seen_event_ids.add(event.id)

    if event.type == "text" and (event.text or "").strip() == "/結單":
        if state.is_closed:
            return state, []
        state.is_closed = True
        return state, [_reply(event, build_close_summary(state), "summary")]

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
