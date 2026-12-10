"""Stable interfaces between the core and replaceable adapters.

Adapter implementations (cloud/local NLU, ASR, image OCR, fake adapters) must
follow these signatures. Keep business rules and state mutation in core.
"""
from __future__ import annotations

from typing import Protocol

from core.types import MenuCandidate, Operation, ParseContext


class NLUPort(Protocol):
    def parse_message(
        self,
        text: str,
        context: ParseContext,
        menu_candidates: list[MenuCandidate],
    ) -> list[Operation]:
        """Return zero or more proposed operations; never mutate order state.

        Example: ``text="我要大杯半糖四季春"`` with ``context.author="Amy"``
        and the TE03 menu candidate returns an ``add`` Operation with
        person="Amy", item_query="四季春", item_id="TE03", size="L",
        sugar="半糖", and qty=1. ``context.author`` is the event sender; use
        it as the default owner when the message does not name another person.
        If an add intent is clear but size/sugar/ice are missing, return an
        ``add`` with those values None. If an update/cancel/copy intent is clear
        but its target is ambiguous, return that operation with target=None.
        Return [] for non-orders or malformed/unusable model output. The core,
        using the real Event.user, validates permissions, updates state,
        computes prices, and decides when/how to clarify.

        For update, ``fields`` contains only user-mentioned fields; omitted
        keys remain unchanged, while an explicit None clears that field.
        """
        ...


class SpeechToTextPort(Protocol):
    def transcribe(self, file_path: str) -> str:
        """Convert audio to text; e.g. audio ``/tmp/a.m4a`` -> ``"珍奶大杯半糖"``."""
        ...


class ImageTextPort(Protocol):
    def extract_text(self, file_path: str) -> str:
        """Transcribe visible text only; e.g. ``/tmp/a.jpg`` -> its lines in reading order."""
        ...


class MenuMatchPort(Protocol):
    def candidates(self, query: str) -> list[MenuCandidate]:
        """Return plausible menu candidates (example: ``"珍奶"`` -> CH02).

        An empty list means no safe match; never invent a menu item.
        """
        ...

