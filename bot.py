"""Phase 2 bot boundary with a replaceable shared text-processing callback.

The order core/NLU owns ``text_handler`` and state mutation. This module only
turns LINE media into text and forwards it through the same callback as text.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from contract import Reply
from adapters.asr import WhisperASR
from adapters.vision import VisionAdapter
from core.types import Transcription


TextHandler = Callable[[Any, str, Any], tuple[Any, list[Reply]]]
DEFAULT_MIN_AUDIO_CONFIDENCE = 0.55


class InputAdapters:
    def __init__(self, asr: Any, vision: Any, text_handler: TextHandler | None, min_audio_confidence: float):
        if not 0 <= min_audio_confidence <= 1:
            raise ValueError("min_audio_confidence must be between 0 and 1")
        self.asr = asr
        self.vision = vision
        self.text_handler = text_handler
        self.min_audio_confidence = min_audio_confidence


_inputs = InputAdapters(
    asr=WhisperASR(),
    vision=VisionAdapter(),
    text_handler=None,
    min_audio_confidence=DEFAULT_MIN_AUDIO_CONFIDENCE,
)


def configure_input_adapters(
    *,
    asr: Any | None = None,
    vision: Any | None = None,
    text_handler: TextHandler | None = None,
    min_audio_confidence: float = DEFAULT_MIN_AUDIO_CONFIDENCE,
) -> None:
    """Install adapters and the shared text/core handler during app startup.

    Model imports and downloads remain deferred until ``handle`` receives media.
    ``text_handler(event, text, state)`` must be the same handler used for text.
    """
    global _inputs
    _inputs = InputAdapters(
        asr=asr if asr is not None else WhisperASR(),
        vision=vision if vision is not None else VisionAdapter(),
        text_handler=text_handler,
        min_audio_confidence=min_audio_confidence,
    )


def new_state():
    return {"seen": set()}


def _reply(event: Any, text: str, kind: str = "clarify") -> Reply:
    return Reply(to_event=event.id, user=event.user, text=text, kind=kind)


def _forward_text(event: Any, text: str, state: Any) -> tuple[Any, list[Reply]]:
    if _inputs.text_handler is None:
        return state, [_reply(event, f"收到：{text}", "confirm")]
    try:
        return _inputs.text_handler(event, text, state)
    except Exception:
        # Do not include the media path, recognized content, or exception text.
        return state, [_reply(event, "目前無法處理這則訊息，請稍後重試或改用文字。")]


def _media_reply(event: Any, result: Transcription, state: Any, *, audio: bool) -> tuple[Any, list[Reply]]:
    if result.error or not result.text.strip():
        message = (
            "語音沒有辨識成功，請再傳一次清楚的語音，或改用文字下單。"
            if audio else "照片文字沒有辨識成功，請拍清楚一點，或改用文字下單。"
        )
        return state, [_reply(event, message)]
    if audio and result.confidence is not None and result.confidence < _inputs.min_audio_confidence:
        return state, [_reply(event, "語音內容不太清楚，請再說一次或改用文字下單。")]
    return _forward_text(event, result.text, state)


def handle(event, state):
    """Route text/audio/image into one shared text handler; ignore duplicate IDs."""
    if event.id in state["seen"]:
        return state, []
    state["seen"].add(event.id)

    if event.type == "text":
        return _forward_text(event, event.text or "", state)
    if event.type == "audio":
        result = _inputs.asr.transcribe(event.file or "")
        return _media_reply(event, result, state, audio=True)
    if event.type == "image":
        result = _inputs.vision.extract_text(event.file or "")
        return _media_reply(event, result, state, audio=False)
    return state, []


def export_table(state):
    return []  # The shared order core supplies the real order table.
