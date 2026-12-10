"""Deterministic order rules. This module has no LINE or model dependencies."""
from __future__ import annotations

import json
from pathlib import Path

from contract import Reply

from core.types import Operation, Order, OrderState


_ROOT = Path(__file__).resolve().parents[1]
_MENU_PATH = _ROOT / "tools" / "menu.json"


def _menu_data() -> dict:
    return json.loads(_MENU_PATH.read_text(encoding="utf-8"))


def _find_item(operation: Operation, menu_items: dict[str, dict]) -> str | None:
    if operation.item_id in menu_items:
        return operation.item_id
    query = (operation.item_query or "").strip().casefold()
    if not query:
        return None
    matches = [
        item_id
        for item_id, item in menu_items.items()
        if query == item["name"].casefold()
        or query in {alias.casefold() for alias in item.get("aliases", [])}
    ]
    return matches[0] if len(matches) == 1 else None


def _clarification(event_id: str, user: str, text: str) -> Reply:
    return Reply(to_event=event_id, user=user, text=text, kind="clarify")


def apply_operation(
    state: OrderState,
    author: str,
    event_id: str,
    operation: Operation,
) -> list[Reply]:
    """Apply one supported operation (currently ``add``) to state.

    Unsupported operation types are deliberately ignored until their phase is
    implemented. Invalid or ambiguous menu items are clarified without adding
    an order. Missing size/sugar/ice creates a pending order.
    """
    if state.is_closed or operation.type != "add":
        return []

    menu = _menu_data()
    items = {item["id"]: item for item in menu["items"]}
    item_id = _find_item(operation, items)
    person = (operation.person or author).strip() or author
    if item_id is None:
        query = operation.item_query or "這項飲料"
        return [_clarification(event_id, person, f"我找不到「{query}」的菜單品項，請確認品名或換一項。")]

    qty = operation.qty if operation.qty is not None else 1
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        return [_clarification(event_id, person, "杯數需要是 1 杯以上的整數，請再告訴我杯數。")]

    item = items[item_id]
    size = operation.size if operation.size in ("M", "L") else None
    sugar = operation.sugar if operation.sugar in menu["sugar_levels"] else None
    ice = operation.ice if operation.ice in menu["ice_levels"] else None
    unit_price = item["sizes"].get(size) if size else None
    missing = []
    if size is None:
        missing.append("大小（中杯或大杯）")
    if sugar is None:
        missing.append("甜度")
    if ice is None:
        missing.append("冰塊")

    status = "待確認" if missing else "ok"
    state.orders.append(
        Order(
            order_id=f"O{state.next_order_number:04d}",
            person=person,
            created_by=author,
            item_id=item_id,
            item_query=operation.item_query or item["name"],
            size=size,
            sugar=sugar,
            ice=ice,
            qty=qty,
            price=unit_price * qty if unit_price is not None else None,
            status=status,
            source_event_id=event_id,
        )
    )
    state.next_order_number += 1

    if missing:
        return [
            _clarification(
                event_id,
                person,
                f"{person}，{item['name']}還缺「{'、'.join(missing)}」，請一次補齊。",
            )
        ]
    return [
        Reply(
            to_event=event_id,
            user=person,
            text=f"已為{person}新增 {qty} 杯{item['name']}。",
            kind="confirm",
        )
    ]


def export_orders(state: OrderState):
    """Convert active internal orders to contract OrderLine rows.

    Identical orders for the same person are grouped into one row with qty
    summed. Orders without a valid menu item cannot cross the external contract.
    """
    from contract import OrderLine

    grouped: dict[tuple, dict] = {}
    for order in state.orders:
        if order.status == "cancelled" or order.item_id is None:
            continue
        key = (order.person, order.item_id, order.size, order.sugar, order.ice, order.status)
        if key not in grouped:
            grouped[key] = {"qty": 0, "price": 0, "price_unknown": False}
        bucket = grouped[key]
        bucket["qty"] += order.qty
        if order.price is None:
            bucket["price_unknown"] = True
        else:
            bucket["price"] += order.price

    result = []
    for (person, item_id, size, sugar, ice, status), bucket in grouped.items():
        price = None if bucket["price_unknown"] else bucket["price"]
        result.append(
            OrderLine(
                person=person,
                item_id=item_id,
                size=size,
                sugar=sugar,
                ice=ice,
                qty=bucket["qty"],
                price=price,
                status=status,
            )
        )
    return result


def build_closing_summary(state: OrderState) -> str:
    """Build a deterministic closing message from the current validated order table."""
    menu = _menu_data()
    items = {item["id"]: item for item in menu["items"]}
    size_names = menu.get("size_names", {})
    rows = export_orders(state)
    lines = [f"【{menu.get('store', '飲料店')}】"]
    person_totals: dict[str, int] = {}
    people_with_unknown: set[str] = set()
    total_cups = 0
    known_total = 0

    for row in rows:
        total_cups += row.qty
        item = items[row.item_id]
        name = item["name"]
        if row.status == "待確認":
            missing = []
            if row.size is None:
                missing.append("大小")
            if row.sugar is None:
                missing.append("甜度")
            if row.ice is None:
                missing.append("冰塊")
            detail = f"（待確認：{'、'.join(missing) or '訂單欄位'}）"
            lines.append(f"{name}{detail} ×{row.qty} → {row.person}")
            people_with_unknown.add(row.person)
            continue

        size = size_names.get(row.size, row.size or "大小未知")
        line = f"{name} {size} {row.sugar} {row.ice} ×{row.qty}"
        if row.price is not None:
            line += f" — NT${row.price:,}"
            known_total += row.price
            person_totals[row.person] = person_totals.get(row.person, 0) + row.price
        lines.append(line)

    lines.append(f"共 {total_cups} 杯，確定的金額 NT${known_total:,}")
    for person in dict.fromkeys(row.person for row in rows):
        amount = person_totals.get(person, 0)
        note = "（另有待確認品項）" if person in people_with_unknown else ""
        lines.append(f"{person}：NT${amount:,}{note}")
    if not rows:
        lines.append("目前沒有訂單。")
    return "\n".join(lines)


def close_orders(state: OrderState, event_id: str, user: str) -> Reply:
    """Close the order list and return the scoreable summary reply."""
    state.is_closed = True
    return Reply(
        to_event=event_id,
        user=user,
        text=build_closing_summary(state),
        kind="summary",
    )
