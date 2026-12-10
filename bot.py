"""Contract adapter: connect incoming Events, replaceable ports, and core logic."""
from __future__ import annotations

import importlib
import os

from adapters.fake import (
    FakeImageText,
    FakeNLU,
    FakeSpeechToText,
    load_menu_candidates,
)
from core.logic import apply_operation, build_close_summary, export_orders, state_summary
from core.types import OrderContext, OrderState, ParseContext


def _selected_nlu():
    """Choose an NLU adapter; fake is the safe default for Step 1 and CI."""
    name = os.environ.get("ORDER_BOT_NLU", os.environ.get("NLU", "fake")).strip().lower()
    if name == "fake":
        return FakeNLU()
    module_name = f"adapters.nlu_{name}"
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise RuntimeError(
            f"NLU={name!r} was selected, but {module_name} is not implemented yet; use NLU=fake."
        ) from exc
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


def handle(event, state):
    """Process one contract Event and return updated state plus contract Replies."""
    if event.id in state.seen_event_ids:
        return state, []
    state.seen_event_ids.add(event.id)

    if event.type == "text" and (event.text or "").strip() == "/結單":
        state.is_closed = True
        from contract import Reply
        return state, [Reply(
            to_event=event.id,
            user=event.user,
            text=build_close_summary(state),
            kind="summary",
        )]

    if state.is_closed or event.type == "sticker":
        return state, []

    text = event.text or ""
    if event.type == "audio":
        text = FakeSpeechToText().transcribe(event.file or "")
    elif event.type == "image":
        text = FakeImageText().extract_text(event.file or "")
    if not text.strip():
        return state, []

    nlu = _selected_nlu()
    operations = nlu.parse_message(text, _parse_context(state, event.user), load_menu_candidates())
    replies = []
    for operation in operations:
        replies.extend(apply_operation(state, event.user, event.id, operation))
    return state, replies


def export_table(state):
    return export_orders(state)
