#!/usr/bin/env python3
"""2517 OneState US: распознавание речи стримов (whisper-large-v3-turbo, видеокарта, half), английский, фразы с временем.

  python asr_2517.py   → downloads/2517/asr/<id>.json  [{"t": текст, "a": начало, "b": конец}, …]
Берёт звук стримов из downloads/2517/audio по мере скачивания (список — downloads/2517/src/ids.txt).
Длинный стрим режется на куски по 20 мин (память), время фраз — от начала стрима.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "downloads" / "2517" / "src"
AUD = ROOT / "downloads" / "2517" / "audio"
SRC2 = ROOT / "downloads" / "2517" / "src2"   # короткие ролики с взаимодействием (троллинг, аресты) — первыми
OUT = ROOT / "downloads" / "2517" / "asr"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
CH = 20 * 60


def pcm(p: Path, s: float, d: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(s), "-t", str(d), "-i", str(p), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout.strip() or 0)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    import torch
    from transformers import pipeline
    OUT.mkdir(parents=True, exist_ok=True)
    torch.cuda.set_per_process_memory_fraction(0.7)
    asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo",
                   torch_dtype=torch.float16, device="cuda:0")
    ids2 = [x.strip() for x in (SRC2 / "ids.txt").read_text().split() if x.strip()]
    sg = ["_cY7fvoUB0A", "L-VG9zZ6dLg", "9eGuHtgxFBk", "LQkBN6GOTm8"]   # SG LEET — полицейский RP
    have = ["H300sHuAMlk", "m25bFnM0pDo", "x4i66qi-bn8", "APrvLfuterU", "Kplhc20_E0Y", "8Mn8adFKu7k"]  # скачаны целиком
    ids = sg[:2] + have + [i for i in ids2 if i not in have] + sg[2:]
    while True:
        status = "\n".join((d / n).read_text(errors="ignore") for d, n in ((AUD, "status.txt"), (SRC2, "status.txt"), (SRC, "dl_status.txt"))
                           if (d / n).exists())
        status = "\n".join(l for l in status.splitlines() if not (l.startswith("FAIL") and f"OK {l.split()[-1]}" in status))
        failed = {l.split()[1] for l in status.splitlines() if l.startswith("FAIL")}
        todo = [i for i in ids if i not in failed and not (OUT / f"{i}.json").exists()]
        def fpath(i):
            c = [SRC2 / f"{i}.mp4", AUD / f"{i}.m4a", AUD / f"{i}.webm", SRC / f"{i}.mp4"]
            return next((x for x in c if x.exists()), None)
        ready = [i for i in todo if f"OK {i}" in status and fpath(i)]
        if not ready and all((f"OK {i}" in status or f"FAIL {i}" in status) for i in todo) and len(status) > 0:
            break
        done_n = len(ids) - len(todo)
        PROG.parent.mkdir(parents=True, exist_ok=True)
        PROG.write_text(json.dumps({"name": "2517 распознавание речи стримов", "stage": "ASR", "done": done_n, "total": len(ids),
                                    "t": time.time()}, ensure_ascii=False), encoding="utf-8")
        if not todo:
            break
        if not ready:
            time.sleep(20)
            continue
        i = ready[0]
        f = fpath(i)
        D = dur(f)
        segs = []
        t0 = time.time()
        for s in np.arange(0, D, CH):
            a = pcm(f, float(s), CH + 2)
            if len(a) < 16000:
                continue
            r = asr({"raw": a, "sampling_rate": 16000}, return_timestamps=True, chunk_length_s=30, batch_size=12,
                    generate_kwargs={"language": "en", "task": "transcribe"})
            for c in r["chunks"]:
                a0, b0 = c["timestamp"]
                if a0 is None:
                    continue
                b0 = b0 if b0 is not None else a0 + 2
                if a0 >= CH:  # хвост 2 с перекрытия — в следующем куске
                    continue
                segs.append(dict(t=c["text"].strip(), a=round(float(s) + a0, 2), b=round(float(s) + b0, 2)))
            torch.cuda.empty_cache()
        (OUT / f"{i}.json").write_text(json.dumps(segs, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{i}: {D / 60:.0f} мин, {len(segs)} фраз за {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
