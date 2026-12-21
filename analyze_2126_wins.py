#!/usr/bin/env python3
"""2126 Bandle: в каждой записи игры найти моменты победы «You got it! The song was: …».

Для раундов из downloads/2125/rounds/*.json: после t0 ищем закрытие клавиатуры (ответ введён) → кадр результата,
easyocr на видеокарте читает «You got it» под рядами. → downloads/2126/wins.json
  [{clip, t0, row1, song, banned, t_win}, …]   t_win — первый кадр экрана «You got it!» (до прокрутки вниз ~1 с).
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "2125"
SW, SH, FPS = 270, 584, 4


def kb_track(p: Path) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", f"{SW}x{SH}", "-i", str(p),
           "-vf", f"fps={FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, fs = [], SW * SH * 3
    while True:
        b = pr.stdout.read(fs)
        if len(b) < fs:
            break
        im = np.frombuffer(b, np.uint8).reshape(SH, SW, 3).astype(np.int16)
        bot, mid = im[470:580, 10:260].mean((0, 1)), im[150:450, 20:250].mean((0, 1))
        out.append(int(bot[0] > 55 and mid[2] > 106))        # экран поиска ответа (серо-синий поверх игры)
    pr.wait()
    return np.array(out, np.int8)


def frame(p: Path, t: float) -> np.ndarray | None:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(2336, 1080, 3) if len(raw) == 1080 * 2336 * 3 else None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    import easyocr
    ocr = easyocr.Reader(["en"], gpu=True, verbose=False)
    rounds = {}
    for f in sorted((D / "rounds").glob("*.json")):
        rr = json.loads(f.read_text(encoding="utf-8"))
        if rr:
            rounds[f.stem] = rr
    with ThreadPoolExecutor(7) as ex:
        kbs = dict(zip(rounds, ex.map(lambda c: kb_track(D / "proxy" / "game" / f"{c}.mp4"), rounds)))
    wins = []
    for c, rr in rounds.items():
        p, kb = D / "proxy" / "game" / f"{c}.mp4", kbs[c]
        for i, r in enumerate(rr):
            nxt = rr[i + 1]["t0"] if i + 1 < len(rr) else len(kb) / FPS
            a, b = int(r["t0"] * FPS), int(nxt * FPS)
            seg = kb[a:b]
            ends = [j for j in range(1, len(seg)) if seg[j - 1] == 1 and seg[j] == 0]   # поиск закрыт → ответ
            t_win, done = None, False
            for j in ends:
                t_off = (a + j) / FPS
                for dt in (0.0, 0.25, 0.5, 0.75, 1.0):
                    im = frame(p, t_off + dt)
                    if im is None:
                        continue
                    txt = " ".join(ocr.readtext(im[1250:1800], detail=0)).lower()
                    if "got it" in txt:
                        t_win, done = round(t_off + dt, 2), True
                        break
                    if "song was" in txt:
                        done = True
                        break
                if done:
                    break
            if t_win is not None:
                wins.append(dict(clip=c, t0=r["t0"], clean=r["clean"], row1=r["row1"], song=r["song"],
                                 banned=r["banned"], t_win=t_win))
                print(f"{c} {r['t0']:7.2f} → win {t_win:7.2f}  {r['row1'][:20]:20s} {r['song'][:40]}"
                      f"{'  ЗАПРЕТ' if r['banned'] else ''}", flush=True)
    out = ROOT / "downloads" / "2126" / "wins.json"
    out.write_text(json.dumps(wins, ensure_ascii=False, indent=1), encoding="utf-8")
    print("побед:", len(wins), "без запрета:", sum(not w["banned"] for w in wins))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
