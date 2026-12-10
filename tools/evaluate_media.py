"""Evaluate speech/OCR adapters against the course Phase 2 media_text labels."""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from adapters.asr import WhisperASR
from adapters.vision import VisionAdapter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "tools" / "phase2" / "dev"


def _edit_distance(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for i, lchar in enumerate(left, start=1):
        current = [i]
        for j, rchar in enumerate(right, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (lchar != rchar)))
        previous = current
    return previous[-1]


def normalized_characters(text: str) -> str:
    return "".join(char for char in text if not char.isspace() and not re.match(r"[，。！？、；：,.!?;:]", char))


def evaluation_cer(reference: str, hypothesis: str, *, error: str | None) -> float | None:
    """Return CER only for successful, non-empty recognizer output."""
    if error or not hypothesis.strip():
        return None
    return character_error_rate(reference, hypothesis)


def character_error_rate(reference: str, hypothesis: str) -> float | None:
    ref = normalized_characters(reference)
    hyp = normalized_characters(hypothesis)
    if not ref:
        return None
    return _edit_distance(ref, hyp) / len(ref)


def calibrate_confidence_threshold(
    rows: list[dict[str, Any]], *, media_type: str = "audio", max_cer: float = 0.0
) -> dict[str, Any]:
    """Choose the lowest ASR confidence cutoff with zero bad accepted dev samples.

    This is a provisional threshold from a tiny course dev set, not a calibrated
    probability. A transcript is considered safe only when its CER <= max_cer.
    """
    samples = [
        row for row in rows
        if row.get("type") == media_type
        and row.get("error") is None
        and row.get("cer") is not None
        and row.get("confidence") is not None
    ]
    if not samples:
        return {"status": "no_data", "media_type": media_type, "sample_count": 0, "threshold": None}
    values = sorted({float(row["confidence"]) for row in samples})
    candidates = values + [values[-1] + 1e-9]
    safe = []
    for threshold in candidates:
        accepted = [row for row in samples if float(row["confidence"]) >= threshold]
        correct = [row for row in accepted if float(row["cer"]) <= max_cer]
        false_accepts = len(accepted) - len(correct)
        if false_accepts == 0:
            safe.append((len(correct), threshold, accepted))
    correct_count, threshold, accepted = min(
        (entry for entry in safe if entry[0] == max(item[0] for item in safe)),
        key=lambda entry: entry[1],
    )
    return {
        "status": "ok" if correct_count else "no_safe_accepts",
        "media_type": media_type,
        "threshold": threshold,
        "sample_count": len(samples),
        "accepted_count": len(accepted),
        "correct_accepts": correct_count,
        "false_accepts": 0,
        "max_cer": max_cer,
    }


def evaluate(data_dir: Path, *, asr: Any, vision: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for event_file in sorted(data_dir.glob("chat*.jsonl")):
        gold_path = event_file.with_name(f"gold{event_file.stem[-2:]}.json")
        gold = json.loads(gold_path.read_text(encoding="utf-8-sig"))
        events = [json.loads(line) for line in event_file.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        for event in events:
            if event.get("type") not in {"audio", "image"}:
                continue
            expected = gold.get("media_text", {}).get(event["id"], "")
            path = data_dir / event["file"]
            started = time.perf_counter()
            result = asr.transcribe(str(path)) if event["type"] == "audio" else vision.extract_text(str(path))
            elapsed = time.perf_counter() - started
            rows.append({
                "event_id": event["id"],
                "log": event_file.name,
                "type": event["type"],
                "reference": expected,
                "hypothesis": result.text,
                "confidence": result.confidence,
                "error": result.error,
                "cer": evaluation_cer(expected, result.text, error=result.error),
                "latency_seconds": round(elapsed, 3),
            })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="folder containing chatNN.jsonl, goldNN.json, and media/")
    parser.add_argument("--asr-model", default="small", help="Whisper model name; model is loaded only when audio is evaluated")
    parser.add_argument("--report", type=Path, help="optional local JSON report (contains recognized course fixture text)")
    parser.add_argument("--max-cer", type=float, default=0.0, help="maximum CER accepted for provisional ASR threshold calibration")
    args = parser.parse_args()

    rows = evaluate(args.data, asr=WhisperASR(args.asr_model), vision=VisionAdapter())
    for row in rows:
        print(f"{row['log']} {row['event_id']} {row['type']}: CER={row['cer']!s} confidence={row['confidence']!s} latency={row['latency_seconds']:.3f}s error={row['error']}")
        print(f"  參考：{row['reference']}")
        print(f"  辨識：{row['hypothesis']}")
    for media_type in ("audio", "image"):
        calibration = calibrate_confidence_threshold(rows, media_type=media_type, max_cer=args.max_cer)
        print(f"{media_type} confidence calibration (provisional): {calibration}")
    valid = [row["cer"] for row in rows if row["cer"] is not None]
    if valid:
        print(f"\nMedia {len(rows)}; usable {len(valid)}; mean CER {sum(valid) / len(valid):.3f}")
    else:
        failed = sum(bool(row["error"]) or not row["hypothesis"].strip() for row in rows)
        print(f"\nMedia {len(rows)}; usable 0; failed/blank {failed}; no CER to report.")
    if args.report:
        args.report.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"本機報告：{args.report}")
    return 0 if rows and not any(row["error"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
