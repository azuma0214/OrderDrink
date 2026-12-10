# Media test fixtures

Fixtures in `tests/test_media_adapters.py` are synthetic text/image/audio byte stubs. They contain no real user or colleague media. Tests inject fake OCR and speech recognizers, so CI does not need model downloads, API keys, Tesseract, Whisper, torch, or transformers.

For local integration, pass the `Event.file` path directly to an adapter. The server should manage file lifetime and remove temporary uploads after handling. Do not log that path or commit real recordings, handwriting, names, or order images. The optional `WhisperASR` imports Whisper only when `transcribe()` is called. `VisionAdapter` imports Pillow/Tesseract only when `extract_text()` is called. Connect `draft_parser` to the shared NLU parser; OCR itself returns text only and does not create orders.
