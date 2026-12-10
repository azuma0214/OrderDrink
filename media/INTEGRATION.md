# Wiring media into the shared order flow

`bot.handle()` routes plain text, ASR transcription, and OCR text through the same callback. Install the shared core callback once during app startup:

```python
from adapters.asr import WhisperASR
from adapters.vision import VisionAdapter
from bot import configure_input_adapters
from core.handler import handle_text  # the team's core implementation

configure_input_adapters(
    asr=WhisperASR(),
    vision=VisionAdapter(),
    text_handler=handle_text,
    min_audio_confidence=0.55,
)
```

The callback signature is `handle_text(event, text, state) -> (state, list[Reply])`. It should use `event.user` for authorization and feed the text into the common NLU path. Image OCR returns text only; it does not ask a vision model to create order JSON. The NLU may return multiple operations for a page containing multiple people or drinks. Failed/empty OCR and failed/empty or low-confidence ASR return a clarification and do not call the shared handler.

`core.handler` is a placeholder module name in this example: the current `dev` branch still has no order core. Replace it with the actual agreed core callback when that implementation is merged. Until configured, `bot.handle()` acknowledges text but reports media recognition without applying an order.
