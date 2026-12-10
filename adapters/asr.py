from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from core.types import Transcription


def _to_traditional(text: str, converter: Any | None = None) -> tuple[str, str | None]:
    if converter is not None:
        return converter.convert(text), None
    try:
        from opencc import OpenCC
        return OpenCC("s2t").convert(text), None
    except ImportError:
        return text, "traditional_conversion_unavailable"


class WhisperASR:
    """Lazy Whisper adapter. Pass a loaded model for tests or controlled deployment."""

    def __init__(self, model_name: str = "small", *, model: Any | None = None, converter: Any | None = None):
        self.model_name = model_name
        self._model = model
        self._converter = converter

    def _get_model(self):
        if self._model is None:
            import whisper  # imported only when transcription is requested
            self._model = whisper.load_model(self.model_name)
        return self._model

    def warmup(self) -> None:
        """Load weights during service startup, never during module import."""
        self._get_model()

    def transcribe(self, file_path: str) -> Transcription:
        path = Path(file_path)
        if not path.is_file():
            return Transcription("", None, "audio_file_not_found")
        try:
            model = self._get_model()
            device = getattr(model, "device", None)
            use_fp16 = getattr(device, "type", "") == "cuda"
            result = model.transcribe(str(path), language="zh", fp16=use_fp16)
            text = str(result.get("text") or "").strip()
            if not text:
                return Transcription("", 0.0, "empty_transcription")
            text, conversion_error = _to_traditional(text, self._converter)
            segments = result.get("segments") or []
            probabilities = [
                max(0.0, min(1.0, __import__("math").exp(float(segment["avg_logprob"]))))
                for segment in segments if isinstance(segment, dict) and "avg_logprob" in segment
            ]
            confidence = sum(probabilities) / len(probabilities) if probabilities else None
            return Transcription(text, confidence, conversion_error)
        except Exception as exc:
            # Error codes are stable and never include file paths or recognized content.
            return Transcription("", None, f"asr_failed:{type(exc).__name__}")


class CallableASR:
    """Thin adapter around a replaceable recognizer callable (useful for hosted ASR)."""

    def __init__(self, recognize: Callable[[str], tuple[str, float | None]], *, converter: Any | None = None):
        self.recognize = recognize
        self.converter = converter

    def transcribe(self, file_path: str) -> Transcription:
        if not Path(file_path).is_file():
            return Transcription("", None, "audio_file_not_found")
        try:
            text, confidence = self.recognize(file_path)
            text = (text or "").strip()
            if not text:
                return Transcription("", confidence, "empty_transcription")
            text, conversion_error = _to_traditional(text, self.converter)
            return Transcription(text, confidence, conversion_error)
        except Exception as exc:
            return Transcription("", None, f"asr_failed:{type(exc).__name__}")
