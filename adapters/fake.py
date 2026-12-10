"""Deterministic placeholder adapters used while the real integrations are built."""
from __future__ import annotations

import json
from pathlib import Path

from core.types import MenuCandidate, Operation, ParseContext


_ROOT = Path(__file__).resolve().parents[1]
_MENU_PATH = _ROOT / "tools" / "menu.json"


def load_menu_candidates() -> list[MenuCandidate]:
    menu = json.loads(_MENU_PATH.read_text(encoding="utf-8"))
    return [
        MenuCandidate(
            item_id=item["id"],
            name=item["name"],
            aliases=tuple(item.get("aliases", ())),
        )
        for item in menu["items"]
    ]


class FakeNLU:
    """Step 0 stub: produce no operations until a real parser is connected."""

    def parse_message(
        self,
        text: str,
        context: ParseContext,
        menu_candidates: list[MenuCandidate],
    ) -> list[Operation]:
        return []


class FakeSpeechToText:
    def transcribe(self, file_path: str) -> str:
        return ""


class FakeImageText:
    def extract_text(self, file_path: str) -> str:
        return ""


class ExactMenuMatch:
    """Safe placeholder matching exact names or aliases only."""

    def __init__(self, menu_candidates: list[MenuCandidate] | None = None):
        self.menu_candidates = menu_candidates or load_menu_candidates()

    def candidates(self, query: str) -> list[MenuCandidate]:
        normalized = query.strip().casefold()
        if not normalized:
            return []
        return [
            item
            for item in self.menu_candidates
            if normalized == item.name.casefold()
            or normalized in {alias.casefold() for alias in item.aliases}
        ]
