"""Stable interfaces between the core and replaceable adapters."""
from __future__ import annotations

from typing import Protocol

from core.types import MatchResult, MenuCandidate, Operation, OrderDraft, ParseContext, Transcription


class NLUPort(Protocol):
    def parse_message(self, text: str, context: ParseContext, menu_candidates: list[MenuCandidate]) -> list[Operation]:
        """Return proposed operations; never mutate order state."""
        ...


class SpeechToTextPort(Protocol):
    def transcribe(self, file_path: str) -> Transcription:
        """Return text, confidence estimate, and explicit error information."""
        ...


class ImageTextPort(Protocol):
    def extract_text(self, file_path: str) -> Transcription:
        """Transcribe visible text in reading order; do not infer missing values."""
        ...


class MenuMatchPort(Protocol):
    def candidates(self, query: str) -> list[MenuCandidate]:
        """Return plausible menu candidates; an empty list means no safe match."""
        ...

    def resolve(self, query: str, candidates: list[MenuCandidate] | None = None) -> MatchResult | None:
        """Resolve exact names; uncertain matches require confirmation."""
        ...


class PhotoOrderPort(Protocol):
    def extract_orders(self, file_path: str) -> list[OrderDraft]:
        """Return one draft per drink/person; unreadable fields remain None."""
        ...
