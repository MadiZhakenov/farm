#!/usr/bin/env python3
"""2126 Bandle: распознавание речи по словам (whisper-large-v3-turbo, видеокарта, half) для клипов и готовых роликов.

  python asr_2126.py <видео или папка> …   → downloads/2126/asr/<имя>.json  [{"w": слово, "a": начало, "b": конец}, …]
Звук: ffmpeg → 16 кГц моно в память; без demucs (голос пары громче игры; при плохом разборе — demucs отдельно).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "downloads" / "2195" / "asr_seg"


def pcm16k(p: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    import torch
    from transformers import pipeline
    files: list[Path] = []
    for a in sys.argv[1:]:
        p = Path(a)
        files += sorted(x for x in p.rglob("*") if x.suffix.lower() in (".mp4", ".mov")) if p.is_dir() else [p]
    OUT.mkdir(parents=True, exist_ok=True)
    torch.cuda.set_per_process_memory_fraction(0.55)   # ≤ ~5 ГБ (лимит 5800, синий экран при 7,98)
    asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo",
                   torch_dtype=torch.float16, device="cuda:0")
    for f in files:
        dst = OUT / f"{f.stem.replace(' ', '_')}.json"
        if dst.exists():
            continue
        a = pcm16k(f)
        if not len(a):
            continue
        r = asr({"raw": a, "sampling_rate": 16000}, return_timestamps=True, chunk_length_s=30, batch_size=4,
                generate_kwargs={"language": "ru", "task": "transcribe"})
        words = [dict(w=c["text"].strip(), a=round(c["timestamp"][0] or 0, 2),
                      b=round(c["timestamp"][1] or c["timestamp"][0] or 0, 2)) for c in r["chunks"]]
        dst.write_text(json.dumps(words, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{f.name}: {len(a) / 16000:.1f} с | {r['text'].strip()[:300]}", flush=True)
        torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
