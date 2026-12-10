"""Lazy-loaded Hugging Face local LLM adapter for the order bot.

The model is loaded only on the first parse call, so importing ``bot.py`` or
running CI does not require PyTorch, Transformers, a GPU, or model downloads.
The default target is a Colab T4; model output is validated by the same schema
validator as the Gemini adapter before it becomes an Operation.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

from contract.llm_cache import CacheMiss, cached
from core.types import MenuCandidate, Operation, ParseContext
from adapters.nlu_gemini import (
    NLUAdapterError,
    SYSTEM_INSTRUCTION,
    _as_operations,
    _to_plain,
)


MODEL = os.getenv("ORDER_BOT_LOCAL_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
MAX_NEW_TOKENS = int(os.getenv("ORDER_BOT_LOCAL_MAX_NEW_TOKENS", "512"))


def _generate_local(system_instruction: str, user_payload: str, model_name: str) -> str:
    """Run one deterministic generation on a CUDA device and return raw text."""
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        raise NLUAdapterError(
            "Install the optional requirements-local.txt in the Colab runtime"
        ) from exc

    if not torch.cuda.is_available():
        raise NLUAdapterError("Local NLU requires a CUDA GPU; select a Colab T4 runtime")

    try:
        tokenizer, model = _load_model(model_name, AutoTokenizer, AutoModelForCausalLM, torch)
        messages = [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_payload},
        ]
        input_ids = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
        ).to("cuda")
        with torch.inference_mode():
            output_ids = model.generate(
                input_ids,
                max_new_tokens=MAX_NEW_TOKENS,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        generated_ids = output_ids[0, input_ids.shape[-1]:]
        response = tokenizer.decode(generated_ids, skip_special_tokens=True).strip()
    except NLUAdapterError:
        raise
    except Exception as exc:
        raise NLUAdapterError(f"Local model failed: {type(exc).__name__}") from exc
    if not response:
        raise NLUAdapterError("Local model returned an empty response")
    return response


@lru_cache(maxsize=2)
def _load_model(model_name: str, tokenizer_class, model_class, torch_module):
    """Keep the lazily loaded model in GPU memory across messages."""
    tokenizer = tokenizer_class.from_pretrained(model_name)
    model = model_class.from_pretrained(
        model_name,
        torch_dtype=torch_module.float16,
    ).to("cuda")
    model.eval()
    return tokenizer, model


def generate_json(
    text: str,
    *,
    system_instruction: str,
    context: dict[str, Any] | None = None,
    menu_candidates: list[dict[str, Any]] | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate and parse one JSON object; replay cache avoids model loads."""
    chosen_model = model or MODEL
    payload = json.dumps(
        {
            "message": text,
            "context": context or {},
            "menu_candidates": menu_candidates or [],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    try:
        raw = cached(
            ["nlu-local-json-v1", chosen_model, system_instruction, payload],
            lambda: _generate_local(system_instruction, payload, chosen_model),
        )
        result = json.loads(raw)
    except CacheMiss:
        raise
    except Exception as exc:
        raise NLUAdapterError(f"Could not obtain valid JSON: {type(exc).__name__}") from exc
    if not isinstance(result, dict):
        raise NLUAdapterError("Local model response must be a JSON object")
    return result


class LocalNLU:
    """CUDA-backed implementation of ``ports.NLUPort`` with lazy model loading."""

    def __init__(self, model: str | None = None):
        self.model = model or MODEL

    def parse_message(
        self,
        text: str,
        context: ParseContext,
        menu_candidates: list[MenuCandidate],
    ) -> list[Operation]:
        if not text or not isinstance(text, str):
            return []
        try:
            result = generate_json(
                text,
                system_instruction=SYSTEM_INSTRUCTION,
                context=_to_plain(context),
                menu_candidates=[_to_plain(candidate) for candidate in menu_candidates],
                model=self.model,
            )
            return _as_operations(result, menu_candidates)
        except CacheMiss:
            # Keep score.py's replay accounting behavior: an unrecorded call is skipped.
            raise
        except NLUAdapterError:
            return []
