#!/usr/bin/env python3
"""2189 Bandle «угадай по барабанам»: разметка СЛОЁВ каждого раунда в записях геймплея 2125 (888×1920 HEVC).

Раунд из downloads/2125/rounds/*.json (t0 = старт 1-го слоя). В игре на каждом слое горит зелёным свой ряд
(1 Drums, 2 Bass, 3 Synth…), прошлые ряды красные; между слоями — экран поиска (зелёного ряда нет).
Для каждого раунда пишем:
  layers — [{k, a, b, name}]: слой k идёт на экране игры и звучит (a…b, секунды клипа);
  win    — момент экрана «You got it» (зелёный текст наверху), −1 если не нашли;
  song   — ответ из rounds/*.json.
Признаки — один проход распаковки на видеокарте (hevc_cuvid -resize 444×960, 10 к/с), звук — silencedetect,
подписи рядов — easyocr на видеокарте по одному кадру на слой.

  python analyze_2189_layers.py [--jobs 4]
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import analyze_2125_rounds as A  # noqa: E402

SW, SH, FPS = 444, 960, 10
ROW0, STEP = 248.0, 62.5             # центр зелёного текста ряда 1 и шаг рядов (кадр 444×960)
OUT = ROOT / "downloads" / "2189" / "layers.json"


def feats(p: Path) -> np.ndarray:
    """По кадру каждые 0,1 с: номер зелёного ряда (1…6, 0 — нет), зелёный текст наверху (экран ответа)."""
    cmd = ["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-resize", f"{SW}x{SH}", "-i", str(p),
           "-vf", f"fps={FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, fsz = [], SW * SH * 3
    while True:
        b = pr.stdout.read(fsz)
        if len(b) < fsz:
            break
        im = np.frombuffer(b, np.uint8).reshape(SH, SW, 3)[:, 10:230].astype(np.int16)
        r, g, bb = im[..., 0], im[..., 1], im[..., 2]
        gy = np.where(((g > 160) & (r < 150) & (bb < 150)).sum(1) >= 3)[0]
        k, top = 0, 0
        if len(gy):
            lo = gy[gy > 200]
            if len(lo) and lo.max() - lo.min() < 30:
                k = int(round((lo.mean() - ROW0) / STEP)) + 1
                k = k if 1 <= k <= 6 else 0
            top = int((gy < 80).sum() > 8)
        out.append((k, top))
    pr.wait()
    return np.array(out, np.int16).reshape(-1, 2)


def sounds(p: Path) -> list[tuple[float, float]]:
    sil, dur = A.silences(p)
    res, prev = [], 0.0
    for a, b in sil:
        if a - prev > 0.3:
            res.append((prev, a))
        prev = b
    if dur - prev > 0.3:
        res.append((prev, dur))
    return res


def layer_name(p: Path, k: int, t: float) -> str:
    img = A.frame_full(p, t)
    if img is None:
        return ""
    yc = int((ROW0 + STEP * (k - 1)) * 2)
    txt = " ".join(A.ocr_lines(img[yc - 45:yc + 45, 20:700]))
    return txt.lstrip("0123456789 .").strip()


def analyze(clip: str, rounds: list[dict]) -> list[dict]:
    p = ROOT / rounds[0]["src"]
    F, S = feats(p), sounds(p)
    n = len(F)
    res = []
    for i, r in enumerate(rounds):
        t_end = rounds[i + 1]["t0"] - 0.2 if i + 1 < len(rounds) else n / FPS
        i0, i1 = int(r["t0"] * FPS), min(n, int(t_end * FPS))
        layers, win = [], -1.0
        j = i0
        while j < i1:
            k = int(F[j, 0])
            if F[j, 1] and win < 0 and layers:
                win = j / FPS
                break
            if k == 0:
                j += 1
                continue
            e = j
            while e + 1 < i1 and F[e + 1, 0] == k:
                e += 1
            a, b = j / FPS, (e + 1) / FPS
            # пересечь с участками звука: берём самый длинный звучащий кусок внутри
            best = max(((max(a, s0), min(b, s1)) for s0, s1 in S if s1 > a and s0 < b),
                       key=lambda x: x[1] - x[0], default=None)
            if best and best[1] - best[0] >= 1.5 and (not layers or k > layers[-1]["k"]):
                layers.append(dict(k=k, a=round(best[0], 2), b=round(best[1], 2)))
            j = e + 1
        for L in layers:
            L["name"] = layer_name(p, L["k"], min(L["b"] - 0.3, L["a"] + 1.0))
        res.append(dict(clip=clip, src=r["src"], t0=r["t0"], song=r.get("song", ""), banned=r.get("banned", False),
                        layers=layers, win=round(win, 2)))
        print(f"{clip} {r['t0']:7.1f} {len(layers)} сл. win {win:6.1f}  "
              + " | ".join(f"{L['k']}:{L['name'][:14]} {L['b'] - L['a']:.1f}s" for L in layers) + f"  «{r.get('song', '')[:30]}»",
              flush=True)
    return res


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 4
    by = {}
    for f in sorted((ROOT / "downloads" / "2125" / "rounds").glob("*.json")):
        rs = json.loads(f.read_text(encoding="utf-8"))
        if rs:
            by[f.stem] = rs
    with ThreadPoolExecutor(jobs) as ex:
        allr = [r for part in ex.map(lambda kv: analyze(*kv), by.items()) for r in part]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(allr, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = [r for r in allr if len(r["layers"]) >= 2 and not r["banned"]]
    print(f"раундов {len(allr)}, с 2+ слоями и без запретов {len(ok)} → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
