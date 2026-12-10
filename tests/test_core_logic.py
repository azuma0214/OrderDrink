"""Deterministic tests for the initial order-add core slice."""
from core.logic import apply_operation, export_orders
from core.types import Operation, OrderState


def test_complete_add_creates_order_and_calculates_total_price():
    state = OrderState()
    replies = apply_operation(
        state,
        author="Amy",
        event_id="e1",
        operation=Operation(
            type="add",
            item_id="TE03",
            item_query="四季春青茶",
            size="M",
            sugar="微糖",
            ice="去冰",
            qty=2,
        ),
    )

    rows = export_orders(state)
    assert len(rows) == 1
    assert rows[0].person == "Amy"
    assert rows[0].item_id == "TE03"
    assert rows[0].qty == 2
    assert rows[0].price == 80
    assert rows[0].status == "ok"
    assert replies[0].kind == "confirm"


def test_missing_spec_creates_pending_order_and_clarifies():
    state = OrderState()
    replies = apply_operation(
        state,
        author="Ben",
        event_id="e2",
        operation=Operation(type="add", item_id="CH02", item_query="珍珠奶茶"),
    )

    rows = export_orders(state)
    assert len(rows) == 1
    assert rows[0].status == "待確認"
    assert rows[0].size is None
    assert rows[0].sugar is None
    assert rows[0].ice is None
    assert rows[0].price is None
    assert replies[0].kind == "clarify"


def test_unknown_menu_item_is_not_added():
    state = OrderState()
    replies = apply_operation(
        state,
        author="Amy",
        event_id="e3",
        operation=Operation(type="add", item_query="不存在的飲料", size="M", sugar="半糖", ice="少冰"),
    )

    assert state.orders == []
    assert export_orders(state) == []
    assert replies[0].kind == "clarify"


def test_fake_nlu_keeps_bot_wired_but_returns_no_orders():
    from contract import Event
    import bot

    state = bot.new_state()
    state, replies = bot.handle(
        Event(id="e4", ts="12:00:00", user="Amy", type="text", text="我要四季春"),
        state,
    )
    assert replies == []
    assert bot.export_table(state) == []
