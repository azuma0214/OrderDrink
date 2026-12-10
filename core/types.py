"""Internal domain types for the Phase 2 order bot.

These types are private to the application. The external ``contract`` package
and its Event/Reply/OrderLine types remain unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, TypeAlias


OrderStatus: TypeAlias = Literal["ok", "待確認", "cancelled"]
OperationType: TypeAlias = Literal["add", "copy", "update", "cancel"]
MatchMethod: TypeAlias = Literal["exact", "ambiguous_exact", "fuzzy", "embedding"]


@dataclass
class Order:
    """One logical drink order. price is total price (unit price * qty)."""

    order_id: str
    person: str
    created_by: str
    item_id: str | None = None
    item_query: str = ""
    size: str | None = None
    sugar: str | None = None
    ice: str | None = None
    qty: int = 1
    price: int | None = None
    status: OrderStatus = "待確認"
    source_event_id: str = ""


@dataclass
class Operation:
    """An NLU proposal; the core validates and applies it using the real author.

    For update/cancel/copy, ``target`` is ``"latest"``, a concrete order_id,
    or None when the intent is clear but the target is ambiguous. In the last
    case the core asks a clarification question and changes no order.

    For add, absent drink details (size/sugar/ice) are None and the core may
    create a pending order and ask for the missing details. An unrecognized
    message or malformed NLU output is represented by no Operation (``[]``).

    ``fields`` is used only by update. Omitted keys mean unchanged; a key with
    value None explicitly clears that field. NLU must omit fields not mentioned
    by the user.
    """

    type: OperationType
    person: str | None = None
    item_query: str | None = None
    item_id: str | None = None
    size: str | None = None
    sugar: str | None = None
    ice: str | None = None
    qty: int | None = None
    source_person: str | None = None
    target: str | None = None  # "latest", order_id, or ambiguous/unresolved
    fields: dict[str, str | int | None] = field(default_factory=dict)


@dataclass(frozen=True)
class MenuCandidate:
    """A menu item and aliases that NLU is allowed to select."""

    item_id: str
    name: str
    aliases: tuple[str, ...] = ()
    score: float | None = None
    method: str = "candidate"


@dataclass(frozen=True)
class MatchResult:
    """Traceable result; uncertain matches carry no item_id."""

    query: str
    item_id: str | None
    confidence: float | None
    method: MatchMethod
    candidates: tuple[MenuCandidate, ...] = ()
    needs_confirmation: bool = False


@dataclass(frozen=True)
class Transcription:
    """ASR/OCR result with an estimated confidence and stable error code."""

    text: str
    confidence: float | None
    error: str | None = None


@dataclass
class OrderDraft:
    """One proposed drink; unknown or unreadable values remain None."""

    person: str | None = None
    item_query: str | None = None
    item_id: str | None = None
    size: str | None = None
    sugar: str | None = None
    ice: str | None = None
    qty: int | None = None
    field_confidence: dict[str, float | None] = field(default_factory=dict)
    source_line: str | None = None
    needs_confirmation: bool = False


@dataclass(frozen=True)
class OrderContext:
    """Minimal order summary supplied to NLU, not mutable application state."""

    order_id: str
    person: str
    created_by: str
    item_id: str | None
    item_query: str
    size: str | None
    sugar: str | None
    ice: str | None
    qty: int
    status: OrderStatus


@dataclass(frozen=True)
class ParseContext:
    """Context needed to resolve references such as '+1' and 'change mine'."""

    author: str
    orders: tuple[OrderContext, ...] = ()  # chronological order
    pending_order_ids: tuple[str, ...] = ()
    is_closed: bool = False
    summary: str = ""


@dataclass
class OrderState:
    """Mutable state for one group/event log."""

    orders: list[Order] = field(default_factory=list)
    seen_event_ids: set[str] = field(default_factory=set)
    is_closed: bool = False
    next_order_number: int = 1

