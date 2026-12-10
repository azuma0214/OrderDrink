# Media input integration

`bot.handle()` now sends text Events, ASR transcription, and OCR text through the same NLU and core path.

- Audio uses `WhisperASR.transcribe(Event.file)` and routes successful, sufficiently confident text to NLU. Empty/error results and confidence below `0.55` return a clarification without creating an order.
- Images use `VisionAdapter.extract_text(Event.file)`. OCR text goes to NLU as text; the NLU may return multiple `add` operations for a page with several people/drinks.
- `bot._process_text()` passes NLU operations to `core.logic.apply_operation()`. For add operations, `item_id` is replaced by the menu resolver result; only a unique exact name/alias is accepted. Fuzzy and ambiguous matches remain unresolved and core asks for clarification.
- NLU selection remains controlled by `ORDER_BOT_NLU` (`fake` by default; `gemini` selects the Gemini adapter). Tests inject fake media adapters and mock Gemini JSON; they do not need model packages or credentials.
- `configure_input_adapters()` is available for tests or a different deployment backend. Its optional `text_handler(event, text, state)` callback overrides the built-in NLU/core path only when explicitly supplied.

The adapter unit tests verify error and confidence behavior. Integration tests verify that transcribed audio creates one core order and OCR text can produce multiple orders. Real Whisper/Tesseract recognition and confidence calibration are still measured with `python -m tools.evaluate_media` in the configured Colab runtime.
