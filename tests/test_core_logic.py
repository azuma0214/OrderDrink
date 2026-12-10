"""Deterministic, model-free tests for order state and safety rules."""
from core.logic import apply_operation, build_close_summary, export_orders
from core.types import Operation, OrderState


def _add(state, *, author="Amy", person=None, item="TE03", size="M", sugar="半糖", ice="少冰", qty=1):
    reply = apply_operation(
        state,
        author,
        f"add-{state.next_order_number}",
        Operation(
            type="add", person=person, item_id=item, item_query="四季春青茶",
            size=size, sugar=sugar, ice=ice, qty=qty,
        ),
    )
    return reply


def test_add_prices_from_menu_and_records_owner_and_creator():
    state = OrderState()
    replies = _add(state, author="Amy", person="小美", qty=2)

    assert state.orders[0].person == "小美"
    assert state.orders[0].created_by == "Amy"
    assert export_orders(state)[0].price == 80
    assert replies[0].kind == "confirm"


def test_add_with_missing_fields_creates_pending_order_and_asks_once():
    state = OrderState()
    replies = apply_operation(
        state, "Ben", "e1",
        Operation(type="add", item_id="CH02", item_query="珍珠奶茶"),
    )
    row = export_orders(state)[0]

    assert row.status == "待確認"
    assert row.size is row.sugar is row.ice is None
    assert row.price is None
    assert replies[0].kind == "clarify"
    assert all(word in replies[0].text for word in ("大小", "甜度", "冰塊"))


def test_copy_is_independent_and_update_changes_only_target():
    state = OrderState()
    _add(state, author="Amy", sugar="半糖")
    source = state.orders[0]
    copied_replies = apply_operation(
        state, "Ben", "copy-1",
        Operation(type="copy", person=None, target=source.order_id, qty=1),
    )
    copied = state.orders[1]
    assert copied is not source
    assert copied.person == "Ben"
    assert copied.sugar == "半糖"
    assert copied_replies[0].kind == "confirm"

    replies = apply_operation(
        state, "Amy", "update-1",
        Operation(type="update", target=source.order_id, fields={"sugar": "無糖"}),
    )
    assert source.sugar == "無糖"
    assert copied.sugar == "半糖"
    assert replies[0].kind == "confirm"


def test_pending_answer_updates_same_order_and_recalculates_status():
    state = OrderState()
    _add(state, author="Ben", item="CH02", size=None, sugar=None, ice=None)
    order = state.orders[0]
    replies = apply_operation(
        state, "Ben", "answer-1",
        Operation(type="update", target=order.order_id, fields={
            "size": "L", "sugar": "半糖", "ice": "少冰",
        }),
    )

    assert len(state.orders) == 1
    assert state.orders[0] is order
    assert order.status == "ok"
    assert order.price == 65
    assert replies[0].kind == "confirm"


def test_only_owner_or_original_creator_can_edit_or_cancel():
    state = OrderState()
    _add(state, author="Amy", person="小美")
    order = state.orders[0]

    denied = apply_operation(
        state, "Mallory", "bad-update",
        Operation(type="update", target=order.order_id, fields={"sugar": "無糖"}),
    )
    assert denied == []
    assert order.sugar == "半糖"

    denied = apply_operation(
        state, "Mallory", "bad-cancel",
        Operation(type="cancel", target=order.order_id),
    )
    assert denied == []
    assert order.status == "ok"


def test_ambiguous_target_asks_but_invalid_order_id_is_ignored():
    state = OrderState()
    _add(state)
    replies = apply_operation(
        state, "Amy", "ambiguous",
        Operation(type="update", target=None, fields={"sugar": "無糖"}),
    )
    assert len(replies) == 1 and replies[0].kind == "clarify"
    assert state.orders[0].sugar == "半糖"

    assert apply_operation(
        state, "Amy", "missing-id",
        Operation(type="cancel", target="not-an-order"),
    ) == []
    assert state.orders[0].status == "ok"


def test_copy_ambiguous_person_asks_instead_of_guessing():
    state = OrderState()
    _add(state, author="Amy", item="TE03")
    _add(state, author="Amy", item="CH02")
    replies = apply_operation(
        state, "Ben", "ambiguous-copy",
        Operation(type="copy", source_person="Amy", target=None),
    )
    assert len(replies) == 1 and replies[0].kind == "clarify"
    assert len(state.orders) == 2


def test_untrusted_price_cannot_override_menu_and_duplicate_event_is_separate_layer():
    state = OrderState()
    _add(state, author="Amy", qty=2)
    row = export_orders(state)[0]
    assert row.price == 80
    assert not hasattr(Operation(type="add"), "price")


def test_cancel_retains_internal_record_but_removes_export_row():
    state = OrderState()
    _add(state)
    order = state.orders[0]
    replies = apply_operation(
        state, "Amy", "cancel-1", Operation(type="cancel", target=order.order_id)
    )
    assert order.status == "cancelled"
    assert len(state.orders) == 1
    assert export_orders(state) == []
    assert replies[0].kind == "confirm"


def test_state_summary_is_chronological_numbered_and_excludes_cancelled():
    state = OrderState()
    _add(state, author="Amy")
    _add(state, author="Ben", item="CH02", size=None, sugar=None, ice=None)
    first = state.orders[0]
    apply_operation(state, "Amy", "cancel", Operation(type="cancel", target=first.order_id))
    from core.logic import state_summary
    summary = state_summary(state)
    assert "1 [id=" in summary
    assert "Ben" in summary and "等他回答" in summary
    assert "Amy" not in summary


def test_close_summary_totals_and_state_rejects_later_operations():
    state = OrderState()
    _add(state, author="Amy", qty=2)
    summary = build_close_summary(state)
    assert "總金額（只計有價格的列）：80 元" in summary
    assert "Amy：80 元" in summary
    state.is_closed = True
    assert apply_operation(
        state, "Amy", "late", Operation(type="add", item_id="TE03", size="M", sugar="半糖", ice="少冰")
    ) == []
    assert len(state.orders) == 1


def test_unknown_menu_item_is_not_added():
    state = OrderState()
    replies = apply_operation(
        state, "Amy", "unknown",
        Operation(type="add", item_query="不存在的飲料", size="M", sugar="半糖", ice="少冰"),
    )
    assert state.orders == []
    assert export_orders(state) == []
    assert replies[0].kind == "clarify"
