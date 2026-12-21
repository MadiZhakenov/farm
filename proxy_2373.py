#!/usr/bin/env python3
"""POST-2373: облегчённые копии исходников (один раз) — 1080p, 30 к/с, ключевой кадр каждые 15 кадров.
Сборка 2560×1440 60 к/с упиралась в видеодекодер (dec 64–72 % при 13 роликах/мин); копия распаковывается в ~3,5 раза
легче, ноутбуку (распаковка процессором) — ещё сильнее. Кроп плана переводится в пиксели копии (build_2373.src_input).

  python proxy_2373.py [--jobs 3]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work" / "2373"
PROXY = WORK / "proxy"


def name(src: str) -> str:
    return src.replace("/", "__")


def one(s: dict) -> str:
    src = ROOT / s["path"]
    out = PROXY / name(s["path"])
    meta = out.with_suffix(".json")
    if meta.exists():
        return f"есть {out.name}"
    w, h = s["w"], s["h"]
    k = min(1.0, 1920 / max(w, h)) if w >= h else min(1.0, 1920 / h)
    pw, ph = (round(w * k / 2) * 2, round(h * k / 2) * 2)
    tmp = out.with_suffix(".part.mp4")
    dec = ["-c:v", "h264_cuvid"] + (["-resize", f"{pw}x{ph}"] if (pw, ph) != (w, h) else [])
    cmd = ["ffmpeg", "-v", "error", "-y", *dec, "-i", str(src), "-t", f"{s.get('lo', 0) + s['dur']:.3f}",
           "-vf", "fps=30:round=near", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "15",
           "-bf", "0", "-an", "-map_metadata", "-1", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        return f"ОШИБКА {s['path']}: {r.stderr[-400:]}"
    tmp.replace(out)
    meta.write_text(json.dumps(dict(src=s["path"], w=pw, h=ph, sw=w, sh=h)), encoding="utf-8")
    return f"готово {out.name} {pw}×{ph}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    PROXY.mkdir(parents=True, exist_ok=True)
    srcs = json.loads((WORK / "sources.json").read_text(encoding="utf-8"))
    srcs.sort(key=lambda s: -s["dur"])                    # длинные — первыми
    with ThreadPoolExecutor(a.jobs) as ex:
        for msg in ex.map(one, srcs):
            print(msg, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
