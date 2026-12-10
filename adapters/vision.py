from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from core.types import OrderDraft, Transcription


class VisionAdapter:
    """OCR adapter plus a replaceable shared-NLU draft parser.

    The OCR engine supplies line text only. It never fills missing order fields.
    ``draft_parser`` should be the team's shared text-to-draft/NLU integration.
    """

    def __init__(self, *, ocr: Any | None = None, draft_parser: Callable[[str], list[OrderDraft]] | None = None):
        self._ocr = ocr
        self.draft_parser = draft_parser

    def _get_ocr(self):
        if self._ocr is None:
            import pytesseract  # optional; imported only when OCR is requested
            from PIL import Image
            self._ocr = (pytesseract, Image)
        return self._ocr

    @staticmethod
    def _tesseract_confidence(pytesseract: Any, image: Any) -> float | None:
        """Mean word confidence from Tesseract, scaled to [0, 1]."""
        try:
            data = pytesseract.image_to_data(
                image, lang="chi_tra+eng", output_type=pytesseract.Output.DICT
            )
            scores = [
                float(score) / 100.0
                for score, word in zip(data.get("conf", []), data.get("text", []))
                if str(word).strip() and float(score) >= 0
            ]
            return sum(scores) / len(scores) if scores else None
        except Exception:
            # OCR text is still useful; lack of a confidence API remains explicit.
            return None

    def extract_text(self, file_path: str) -> Transcription:
        path = Path(file_path)
        if not path.is_file():
            return Transcription("", None, "image_file_not_found")
        try:
            if isinstance(self._ocr, tuple):
                pytesseract, image_module = self._ocr
                image = image_module.open(path)
                text = pytesseract.image_to_string(image, lang="chi_tra+eng")
                confidence = self._tesseract_confidence(pytesseract, image)
            else:
                engine = self._get_ocr()
                if isinstance(engine, tuple):
                    pytesseract, image_module = engine
                    image = image_module.open(path)
                    text = pytesseract.image_to_string(image, lang="chi_tra+eng")
                    confidence = self._tesseract_confidence(pytesseract, image)
                else:
                    text = engine.extract_text(str(path))
                    confidence = getattr(engine, "confidence", None)
            text = "\n".join(line.strip() for line in str(text).splitlines() if line.strip())
            if not text:
                return Transcription("", 0.0, "empty_ocr")
            return Transcription(text, confidence)
        except Exception as exc:
            return Transcription("", None, f"ocr_failed:{type(exc).__name__}")

    def extract_orders(self, file_path: str) -> list[OrderDraft]:
        if self.draft_parser is None:
            raise RuntimeError("draft_parser_required: connect the shared NLU parser")
        transcription = self.extract_text(file_path)
        if transcription.error or not transcription.text:
            return []
        try:
            drafts = self.draft_parser(transcription.text)
            return [draft for draft in drafts if isinstance(draft, OrderDraft)]
        except Exception:
            # A failed parse produces no speculative order and cannot crash the webhook.
            return []
