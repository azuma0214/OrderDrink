"""Deterministic tests for the initial order-add core slice."""
from core.logic import apply_operation, build_closing_summary, close_orders, export_orders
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


def test_closing_summary_includes_grouped_total_and_per_person_amounts():
    state = OrderState()
    for author, event_id, person in [
        ("Amy", "e1", "Amy"), ("Amy", "e2", "Amy"), ("Amy", "e3", "Ben")
    ]:
        apply_operation(
            state,
            author=author,
            event_id=event_id,
            operation=Operation(
                type="add", person=person, item_id="TE03", item_query="四季春青茶",
                size="M", sugar="微糖", ice="去冰", qty=1,
            ),
        )

    text = build_closing_summary(state)
    assert "四季春青茶 中杯 微糖 去冰 ×2 — NT$80" in text
    assert "共 3 杯，確定的金額 NT$120" in text
    assert "Amy：NT$80" in text
    assert "Ben：NT$40" in text


def test_closing_reply_is_scoreable_and_closes_state():
    from contract import Event
    import bot

    state = OrderState()
    state, replies = bot.handle(
        Event(id="close", ts="12:00:00", user="Amy", type="text", text="/結單"),
        state,
    )

    assert state.is_closed is True
    assert len(replies) == 1
    assert replies[0].kind == "summary"
    assert "共 0 杯" in replies[0].text
    _, ignored = bot.handle(
        Event(id="after-close", ts="12:01:00", user="Amy", type="text", text="/結單"),
        state,
    )
    assert ignored == []
