"""Deterministic order rules. This module has no LINE or model dependencies."""
from __future__ import annotations

import json
from pathlib import Path

from contract import OrderLine, Reply

from core.types import Operation, Order, OrderState


_ROOT = Path(__file__).resolve().parents[1]
_MENU_PATH = _ROOT / "tools" / "menu.json"
_MENU_CACHE: dict | None = None


def _menu_data() -> dict:
    global _MENU_CACHE
    if _MENU_CACHE is None:
        _MENU_CACHE = json.loads(_MENU_PATH.read_text(encoding="utf-8"))
    return _MENU_CACHE


def _menu_items() -> dict[str, dict]:
    return {item["id"]: item for item in _menu_data()["items"]}


def _resolve_item(operation: Operation, items: dict[str, dict]) -> str | None:
    if isinstance(operation.item_id, str) and operation.item_id in items:
        return operation.item_id
    query = operation.item_query.strip().casefold() if isinstance(operation.item_query, str) else ""
    if not query:
        return None
    matches = [
        item_id
        for item_id, item in items.items()
        if query == item["name"].casefold()
        or query in {alias.casefold() for alias in item.get("aliases", [])}
    ]
    return matches[0] if len(matches) == 1 else None


def _set_price(order: Order, items: dict[str, dict]) -> None:
    item = items.get(order.item_id or "")
    unit_price = item["sizes"].get(order.size) if item and order.size in ("M", "L") else None
    order.price = unit_price * order.qty if unit_price is not None else None


def _missing(order: Order) -> list[str]:
    missing = []
    if not order.item_id:
        missing.append("品項")
    if order.size not in ("M", "L"):
        missing.append("大小（中杯或大杯）")
    if order.sugar is None:
        missing.append("甜度")
    if order.ice is None:
        missing.append("冰塊")
    return missing


def _item_name(order: Order, items: dict[str, dict]) -> str:
    return items.get(order.item_id or "", {}).get("name") or order.item_query or "未知品項"


def _describe(order: Order, items: dict[str, dict]) -> str:
    size = {"M": "中杯", "L": "大杯"}.get(order.size, "?")
    sugar = order.sugar or "?"
    ice = order.ice or "?"
    return f"{_item_name(order, items)} {size} {sugar} {ice} x{order.qty}"


def _clarification(event_id: str, user: str, text: str) -> Reply:
    return Reply(to_event=event_id, user=user, text=text, kind="clarify")


def _after_change(order: Order, author: str, event_id: str, verb: str, items: dict[str, dict]) -> Reply:
    missing = _missing(order)
    order.status = "待確認" if missing else "ok"
    _set_price(order, items)
    if missing:
        return _clarification(
            event_id,
            order.person,
            f"{order.person}，{_item_name(order, items)}還缺「{'、'.join(missing)}」，請一次補齊。",
        )
    return Reply(
        to_event=event_id,
        user=order.person,
        text=f"{verb}：{order.person}的{_describe(order, items)}。",
        kind="confirm",
    )


def _new_order_id(state: OrderState) -> str:
    order_id = f"O{state.next_order_number:04d}"
    state.next_order_number += 1
    return order_id


def _add(state: OrderState, author: str, event_id: str, operation: Operation, items: dict[str, dict]) -> list[Reply]:
    person = operation.person.strip() if isinstance(operation.person, str) else ""
    person = person or author
    item_id = _resolve_item(operation, items)
    if item_id is None:
        query = operation.item_query or "這項飲料"
        return [_clarification(event_id, person, f"我找不到「{query}」的菜單品項，請確認品名或換一項。")]

    qty = operation.qty if operation.qty is not None else 1
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        return [_clarification(event_id, person, "杯數需要是 1 杯以上的整數，請再告訴我杯數。")]

    menu = _menu_data()
    order = Order(
        order_id=_new_order_id(state),
        person=person,
        created_by=author,
        item_id=item_id,
        item_query=operation.item_query or items[item_id]["name"],
        size=operation.size if operation.size in ("M", "L") else None,
        sugar=operation.sugar if operation.sugar in menu["sugar_levels"] else None,
        ice=operation.ice if operation.ice in menu["ice_levels"] else None,
        qty=qty,
        source_event_id=event_id,
    )
    state.orders.append(order)
    return [_after_change(order, author, event_id, "已新增", items)]


def _active_orders(state: OrderState) -> list[Order]:
    return [order for order in state.orders if order.status != "cancelled"]


def _resolve_target(
    state: OrderState,
    operation: Operation,
    *,
    copy_source: bool = False,
) -> tuple[Order | None, str]:
    """Return (order, status) where status is ok, ambiguous, or missing."""
    candidates = _active_orders(state)
    source_person = operation.source_person if copy_source else None
    if source_person:
        candidates = [order for order in candidates if order.person == source_person]

    target = operation.target
    if target == "latest":
        return (candidates[-1], "ok") if candidates else (None, "missing")
    if target is None:
        if copy_source and source_person:
            if len(candidates) == 1:
                return candidates[0], "ok"
            return None, "ambiguous" if len(candidates) > 1 else "missing"
        return None, "ambiguous"
    if not isinstance(target, str):
        return None, "missing"
    found = next((order for order in candidates if order.order_id == target), None)
    if found is None:
        return None, "missing"
    return found, "ok"


def _target_question(operation: Operation, author: str, event_id: str, action: str) -> Reply:
    user = operation.person if isinstance(operation.person, str) and operation.person else author
    return _clarification(event_id, user, f"你想{action}哪一杯？請說品項或訂單對象。")


def _copy(state: OrderState, author: str, event_id: str, operation: Operation, items: dict[str, dict]) -> list[Reply]:
    source, result = _resolve_target(state, operation, copy_source=True)
    if result == "ambiguous":
        return [_target_question(operation, author, event_id, "複製")]
    if source is None:
        if operation.source_person:
            return [_clarification(event_id, operation.person or author, f"找不到{operation.source_person}可複製的有效訂單，請確認對象或品項。")]
        if operation.target == "latest":
            return [_clarification(event_id, operation.person or author, "目前沒有可供 +1 複製的訂單，請先告訴我飲料品項。")]
        return []
    person = operation.person.strip() if isinstance(operation.person, str) else ""
    person = person or author
    qty = operation.qty if operation.qty is not None else 1
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        return [_clarification(event_id, person, "杯數需要是 1 杯以上的整數，請再告訴我杯數。")]

    copied = Order(
        order_id=_new_order_id(state),
        person=person,
        created_by=author,
        item_id=source.item_id,
        item_query=source.item_query,
        size=source.size,
        sugar=source.sugar,
        ice=source.ice,
        qty=qty,
        status=source.status,
        source_event_id=event_id,
    )
    state.orders.append(copied)
    return [_after_change(copied, author, event_id, "已複製", items)]


def _can_edit(order: Order, author: str) -> bool:
    return author == order.person or author == order.created_by


def _update(state: OrderState, author: str, event_id: str, operation: Operation, items: dict[str, dict]) -> list[Reply]:
    order, result = _resolve_target(state, operation)
    if result == "ambiguous":
        return [_target_question(operation, author, event_id, "修改")]
    if order is None or not _can_edit(order, author):
        return []
    fields = operation.fields
    allowed = {"item_query", "item_id", "size", "sugar", "ice", "qty"}
    if not isinstance(fields, dict) or not fields or set(fields) - allowed:
        return []

    menu = _menu_data()
    for name in ("size",):
        value = fields.get(name)
        if name in fields and value is not None and value not in ("M", "L"):
            return []
    if "sugar" in fields and fields["sugar"] is not None and fields["sugar"] not in menu["sugar_levels"]:
        return []
    if "ice" in fields and fields["ice"] is not None and fields["ice"] not in menu["ice_levels"]:
        return []
    if "qty" in fields:
        qty = fields["qty"]
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            return []
    if "item_id" in fields:
        value = fields["item_id"]
        if value is not None and (not isinstance(value, str) or value not in items):
            return []
    if "item_query" in fields and fields["item_query"] is not None and not isinstance(fields["item_query"], str):
        return []

    for name in ("size", "sugar", "ice", "qty", "item_query"):
        if name in fields:
            setattr(order, name, fields[name])
    if "item_id" in fields:
        order.item_id = fields["item_id"]
    elif "item_query" in fields:
        query = order.item_query.strip().casefold() if isinstance(order.item_query, str) else ""
        matches = [
            item_id
            for item_id, item in items.items()
            if query and (
                query == item["name"].casefold()
                or query in {alias.casefold() for alias in item.get("aliases", [])}
            )
        ]
        order.item_id = matches[0] if len(matches) == 1 else None

    return [_after_change(order, author, event_id, "已修改", items)]


def _cancel(state: OrderState, author: str, event_id: str, operation: Operation, items: dict[str, dict]) -> list[Reply]:
    order, result = _resolve_target(state, operation)
    if result == "ambiguous":
        return [_target_question(operation, author, event_id, "取消")]
    if order is None or not _can_edit(order, author):
        return []
    order.status = "cancelled"
    return [
        Reply(
            to_event=event_id,
            user=order.person,
            text=f"已取消{order.person}的{_describe(order, items)}。",
            kind="confirm",
        )
    ]


def apply_operation(
    state: OrderState,
    author: str,
    event_id: str,
    operation: Operation,
) -> list[Reply]:
    """Validate and apply one operation; invalid IDs/permissions never crash."""
    if state.is_closed or not isinstance(operation, Operation):
        return []
    items = _menu_items()
    handlers = {
        "add": _add,
        "copy": _copy,
        "update": _update,
        "cancel": _cancel,
    }
    if not isinstance(operation.type, str):
        return []
    handler = handlers.get(operation.type)
    if handler is None:
        return []
    return handler(state, author, event_id, operation, items)


def state_summary(state: OrderState) -> str:
    """One chronological, numbered line per active order, for NLU context."""
    items = _menu_items()
    lines = []
    for number, order in enumerate(_active_orders(state), start=1):
        pending = "（等他回答）" if order.status == "待確認" else ""
        lines.append(f"{number} [id={order.order_id}] {order.person} {_describe(order, items)}{pending}")
    return "\n".join(lines) if lines else "（目前沒有訂單）"


def build_close_summary(state: OrderState) -> str:
    """Create deterministic group totals without asking a model to calculate."""
    items = _menu_items()
    active = _active_orders(state)
    grouped: dict[tuple, int] = {}
    person_totals: dict[str, int] = {}
    known_total = 0
    known_qty = 0
    pending_lines = []
    for order in active:
        if order.status == "待確認":
            price_note = f"可計 {order.price} 元" if order.price is not None else "金額未知"
            pending_lines.append(f"- {order.person}：{_describe(order, items)}（待確認，{price_note}）")
        if order.price is None:
            continue
        if order.status == "待確認":
            known_total += order.price
            person_totals[order.person] = person_totals.get(order.person, 0) + order.price
            continue
        key = (order.item_id, order.size, order.sugar, order.ice)
        grouped[key] = grouped.get(key, 0) + order.qty
        known_total += order.price
        known_qty += order.qty
        person_totals[order.person] = person_totals.get(order.person, 0) + order.price

    lines = ["團購結單總表"]
    if grouped:
        lines.append("品項（已確認）：")
        for (item_id, size, sugar, ice), qty in grouped.items():
            sample = Order("", "", "", item_id=item_id, size=size, sugar=sugar, ice=ice, qty=qty)
            lines.append(f"- {_describe(sample, items)}")
    else:
        lines.append("目前沒有已確認的訂單。")
    lines.append(f"已確認杯數：{known_qty}；總金額（只計有價格的列）：{known_total} 元")
    if person_totals:
        lines.append("各人金額：")
        lines.extend(f"- {person}：{amount} 元" for person, amount in person_totals.items())
    if pending_lines:
        lines.append("待確認訂單：")
        lines.extend(pending_lines)
    lines.append(f"全部訂單杯數（含待確認）：{sum(order.qty for order in active)}")
    return "\n".join(lines)


def export_orders(state: OrderState) -> list[OrderLine]:
    """Export valid, non-cancelled orders; combine identical lines and price by menu."""
    items = _menu_items()
    grouped: dict[tuple, dict] = {}
    for order in state.orders:
        if order.status == "cancelled" or order.item_id not in items:
            continue
        key = (order.person, order.item_id, order.size, order.sugar, order.ice, order.status)
        bucket = grouped.setdefault(key, {"qty": 0, "price": 0, "price_unknown": False})
        bucket["qty"] += order.qty
        unit_price = items[order.item_id]["sizes"].get(order.size) if order.size in ("M", "L") else None
        if unit_price is None:
            bucket["price_unknown"] = True
        else:
            bucket["price"] += unit_price * order.qty

    result = []
    for (person, item_id, size, sugar, ice, status), bucket in grouped.items():
        result.append(
            OrderLine(
                person=person,
                item_id=item_id,
                size=size,
                sugar=sugar,
                ice=ice,
                qty=bucket["qty"],
                price=None if bucket["price_unknown"] else bucket["price"],
                status=status,
            )
        )
    return result
