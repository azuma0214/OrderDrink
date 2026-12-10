"""Stable interfaces between the core and replaceable adapters.

Adapter implementations (cloud/local NLU, ASR, image OCR, fake adapters) must
follow these signatures. Keep business rules and state mutation in core.
"""
from __future__ import annotations

from typing import Protocol

from core.types import MatchResult, MenuCandidate, Operation, OrderDraft, ParseContext, Transcription


class NLUPort(Protocol):
    def parse_message(
        self,
        text: str,
        context: ParseContext,
        menu_candidates: list[MenuCandidate],
    ) -> list[Operation]:
        """Return zero or more proposed operations; never mutate order state.

        Example: a text requesting a large half-sugar tea returns an ``add``
        Operation with item_query, size="L", sugar="半糖", and qty=1.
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
    def transcribe(self, file_path: str) -> Transcription:
        """Return text, confidence estimate, and explicit error information."""
        ...


class ImageTextPort(Protocol):
    def extract_text(self, file_path: str) -> Transcription:
        """Transcribe visible text in reading order without interpreting the order."""
        ...


class MenuMatchPort(Protocol):
    def candidates(self, query: str) -> list[MenuCandidate]:
        """Return plausible menu candidates; an empty list means no safe match."""
        ...

    def resolve(
        self,
        query: str,
        candidates: list[MenuCandidate] | None = None,
    ) -> MatchResult | None:
        """Resolve exact names; uncertain matches require confirmation."""
        ...



class PhotoOrderPort(Protocol):
    def extract_orders(self, file_path: str) -> list[OrderDraft]:
        """Return one draft per drink/person; unreadable fields remain None."""
        ...
