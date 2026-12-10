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

        Example: a text requesting a large half-sugar tea returns an ``add``
        Operation with item_query, size="L", sugar="半糖", and qty=1.
        Return [] for non-orders or invalid/unusable model output. The core,
        not the adapter, decides whether to clarify and validates all fields.
        """
        ...


class SpeechToTextPort(Protocol):
    def transcribe(self, file_path: str) -> str:
        """Convert an audio file to text; return an empty string on unusable input."""
        ...


class ImageTextPort(Protocol):
    def extract_text(self, file_path: str) -> str:
        """Transcribe visible text in reading order without interpreting the order."""
        ...


class MenuMatchPort(Protocol):
    def candidates(self, query: str) -> list[MenuCandidate]:
        """Return plausible menu candidates; an empty list means no safe match."""
        ...

