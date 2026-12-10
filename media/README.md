# Media test fixtures and evaluation

Fixtures in adapter tests are synthetic text/image/audio byte stubs. They contain no real user or colleague media. Tests inject fake OCR and speech recognizers, so CI does not need model downloads, API keys, Tesseract, Whisper, torch, or transformers.

Evaluate the six course media examples against `goldNN.json` labels:

```powershell
py -m tools.evaluate_media --asr-model tiny
```

Speech evaluation requires the optional Whisper package, FFmpeg, and OpenCC for Simplified-to-Traditional conversion. Image OCR requires Pillow, the Tesseract executable, and its Traditional Chinese language data. Those dependencies are loaded only when their adapter methods run; they are not needed for import or tests. The tool prints per-file character error rate, confidence, error code, and latency. It exits nonzero when an adapter reports an error. `--report <path>` writes recognized course text locally; do not commit generated reports.

For app integration, pass the `Event.file` path directly to the configured adapter. The server should manage temporary upload lifetime. Do not log media paths or commit real recordings, handwriting, names, or order images. OCR returns line text only; the shared NLU parser must create drafts/operations and preserve unknown fields.
