# Media input integration

`bot.handle()` sends text Events, ASR transcription, and OCR text through the same NLU and core path.

- Audio uses `WhisperASR.transcribe(Event.file)`. Errors, empty text, or confidence below the provisional `0.7584` cutoff (provisional, CER <= 0.10) return a clarification.
- Images use `VisionAdapter.extract_text(Event.file)`. OCR confidence below the provisional `0.65` cutoff returns a clarification; otherwise OCR text goes to NLU, which can produce multiple operations for multiple people/drinks.
- Add operations are checked against the authoritative menu. Only a unique exact name/alias receives an `item_id`; fuzzy and ambiguous matches stay unresolved.
- The cutoffs are provisional measurements from five audio clips and one image. See `reports/media-evaluation-2026-12-10.md`; more labeled media are required before treating them as calibrated.
- The production server warms Whisper after startup, not at module import, to keep model loading out of the first message response. CUDA uses fp16.
- `ORDER_BOT_NLU` remains `fake` by default for CI; set it to `gemini` for the configured Gemini adapter. Tests use mocked adapters and model responses.
