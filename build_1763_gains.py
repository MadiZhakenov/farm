#!/usr/bin/env python3
"""1763 Gains — повтор 1646 «5 trading apps I'll never uninstall» с НОВЫМ визуалом (26.11).

  500 TT каруселей 3:4 (6 слайдов) → pub_booster.py (Photo Unique Booster) → NAS;
  500 TT + 500 YT видео 9:16 — слайд-шоу тех же 6 слайдов (те же фоны, раскладка под 9:16), просто сочетания.
Фоны — кадры Flow (downloads/gains_1763/flow/s{1..6}_*, по 6 на слайд): крыша с бассейном, яхта, машина, балкон
с ноутбуком, кафе на набережной, телефон с экраном Gains. Тексты, иконки, плашки — как 1646 (build_1646_gains).
Без зума/цвета: каждая карусель и каждый ролик — своё сочетание кадров (жадно — кадры поровну).

  python build_1763_gains.py --test
  python build_1763_gains.py --carousels 500
  python build_1763_gains.py --videos 500 500
"""
from __future__ import annotations

import argparse
import itertools
import random
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1646_gains as G6  # noqa: E402
import build_essenherb as E  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

D = ROOT / "downloads" / "gains_1763"
FLOW = D / "flow"
WORK = ROOT / "output" / "_work" / "gains_1763"
ID = "1763"
FPS, SR = 30, 48000
DUR = [1.7, 1.25, 1.25, 1.25, 1.25, 2.1]                      # обложка, 5..2, Gains
TT_TRACKS = [(ROOT / "downloads" / "gains_1645" / "music" / "oh_no_kreepa_6586947002464996102.mp3", 12.4),
             (ROOT / "downloads" / "gains_1760" / "music" / "ary_original.mp3", 0.0)]
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = [NOCID / f for f in ("house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3",
                                  "funk_527077.mp3", "hiphop_525029.mp3")]


def pool(k: int) -> list[Path]:
    return sorted(FLOW.glob(f"s{k}_*"))


def combos(total: int, seed: int) -> list[tuple]:
    """total разных сочетаний (кадр на каждый из 6 слайдов), кадры используются поровну."""
    pools = [pool(k) for k in range(1, 7)]
    allc = list(itertools.product(*[range(len(p)) for p in pools]))
    rng = random.Random(seed)
    rng.shuffle(allc)
    use = [dict() for _ in pools]
    out = []
    while len(out) < total:
        best = min(allc[:300], key=lambda c: sum(use[i].get(v, 0) for i, v in enumerate(c)))
        allc.remove(best)
        out.append(best)
        for i, v in enumerate(best):
            use[i][v] = use[i].get(v, 0) + 1
    return [[pools[i][v] for i, v in enumerate(c)] for c in out]


def slides(frames: list[Path], rng: random.Random, w: int, h: int, top0: int) -> list[Image.Image]:
    """6 слайдов размером w×h (3:4 — карусель, 9:16 — видео): фон без зума, слои как в 1646."""
    G6.W, G6.H, E.W, E.H = w, h, w, h
    out = []
    bg = lambda p: ImageOps.fit(ImageOps.exif_transpose(Image.open(p)).convert("RGB"), (w, h),  # noqa: E731
                                Image.Resampling.LANCZOS).convert("RGBA")
    s1 = bg(frames[0])
    E.place_text(s1, G6.COVER, 78, w // 2 + rng.randint(-8, 8), top0 + 60 + rng.randint(-60, 100), 1)
    out.append(s1)
    for k in range(2, 7):
        im = bg(frames[k - 1])
        name, lines, ic = G6.APPS[k]
        ico = G6.icon(ic, 230)
        top = top0 + rng.randint(-90, 120)
        G6.shadowed(im, ico, (w - ico.width) // 2 + rng.randint(-6, 6), top)
        y = G6.pill(im, name, top + ico.height + 95 + rng.randint(-6, 8), px=58)
        if k in (3, 6):                                        # пёстрый экран телефона: тёмная подложка под подписью
            tmp = Image.new("RGBA", im.size, (0, 0, 0, 0))
            bx = E.place_text(tmp, lines, 50, w // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
            lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(lay).rounded_rectangle((bx[0] - 26, bx[1] - 16, bx[2] + 26, bx[3] + 18), 22,
                                                  fill=(10, 12, 14, 175))
            im.alpha_composite(lay)
            im.alpha_composite(tmp)
        else:
            E.place_text(im, lines, 50, w // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
        out.append(im)
    return out


def carousels(total: int, seed: int = 17630) -> Path:
    out = ROOT / "output" / f"gains_{ID}_carousel_{total}"
    out.mkdir(parents=True, exist_ok=True)
    cs = combos(total, seed)

    def one(n):
        for k, im in enumerate(slides(cs[n - 1], random.Random(seed * 1000 + n), 1080, 1440, 300), 1):
            im.convert("RGB").save(out / f"sort_{k}_{n}_{ID}.jpg", quality=94)
    for n in range(1, total + 1):                               # PIL + глобальные W/H модулей → по одному
        one(n)
    print("карусели:", out, len(list(out.glob("*.jpg"))), flush=True)
    return out


def audio(track: Path, t0: float, dur: float, dest: Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.2f}", "-t", f"{dur + 0.2:.2f}", "-i", str(track),
                    "-af", f"afade=t=in:d=0.05,afade=t=out:st={dur - 0.5:.2f}:d=0.5,loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-ar", str(SR), "-ac", "2", str(dest)], check=True)


def video(frames: list[Path], plat: str, n: int, seed: int, dest: Path) -> None:
    keep = WORK / "v" / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed * 1000 + n)
    ims = slides(frames, rng, 1080, 1920, 470)
    for k, im in enumerate(ims, 1):
        im.convert("RGB").save(keep / f"s{k}.png")
    dur = sum(DUR)
    if plat == "TT":
        track, t0 = TT_TRACKS[n % len(TT_TRACKS)]
        t0 += rng.uniform(0, 3)
    else:
        track = YT_TRACKS[n % len(YT_TRACKS)]
        t0 = rng.uniform(5, 40)
    audio(track, t0, dur, keep / "a.wav")
    ins, fc = [], []
    for k, d in enumerate(DUR):
        ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(keep / f"s{k + 1}.png")]
        fc.append(f"[{k}:v]trim=end_frame={round(d * FPS)},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[p{k}]")
    nf = sum(round(d * FPS) for d in DUR)
    fc.append("".join(f"[p{k}]" for k in range(6)) + f"concat=n=6:v=1:a=0,settb=1/{FPS},setpts=N,fps={FPS}[v]")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(keep / "a.wav"), "-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", "6:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])


def _job(args) -> str:
    """Один ролик в отдельном процессе: слайды PIL (свои глобальные W/H) + ffmpeg."""
    plat, j, seed, frames, dest = args
    dest = Path(dest)
    keep = WORK / "v" / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    for k, im in enumerate(slides([Path(f) for f in frames], random.Random(seed * 1000 + j), 1080, 1920, 470), 1):
        im.convert("RGB").save(keep / f"s{k}.png", compress_level=1)
    import time
    for a in range(5):                                           # кодировщик занят (много сессий NVENC) — повтор
        try:
            _encode(plat, j, seed, dest)
            if ok_video(dest):
                return dest.name
        except Exception as e:  # noqa: BLE001
            err = str(e)[-200:]
        time.sleep(2 + 2 * a)
    dest.unlink(missing_ok=True)
    return "ошибка " + dest.name


def ok_video(p: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout
    return r.strip().strip(",") == str(sum(round(d * FPS) for d in DUR))


def videos(tt: int, yt: int, seed: int = 17631, jobs: int = 14, plat: str | None = None, reverse: bool = False) -> None:
    from concurrent.futures import ProcessPoolExecutor
    cs = combos(tt + yt, seed)
    rows = [("TT", i) for i in range(tt)] + [("YT", i) for i in range(yt)]
    outs = {p: ROOT / "output" / f"gains_{ID}_{p}_{n}" for p, n in (("TT", tt), ("YT", yt))}
    for d in outs.values():
        d.mkdir(parents=True, exist_ok=True)
    todo = []
    for j, (p, i) in enumerate(rows):
        if plat and p != plat:                                   # ПК — TT, ноутбук — YT (общая папка)
            continue
        dest = outs[p] / f"gains_{p.lower()}_{i + 1:03d}_{ID}.mp4"
        if dest.exists() and ok_video(dest):
            continue
        todo.append((p, j, seed, [str(f) for f in cs[j]], str(dest)))
    if reverse:                                                  # навстречу второй машине
        todo = todo[::-1]
    print("к сборке", len(todo), flush=True)
    with ProcessPoolExecutor(jobs) as ex:
        for n, _ in enumerate(ex.map(_job, todo, chunksize=4), 1):
            if n % 100 == 0:
                print(f"  {n}/{len(todo)}", flush=True)
    for p, d in outs.items():
        print(p, d, len(list(d.glob("*.mp4"))), flush=True)


def _encode(plat: str, j: int, seed: int, dest: Path) -> None:
    keep = WORK / "v" / dest.stem
    rng = random.Random(seed * 7 + j)
    dur = sum(DUR)
    if plat == "TT":
        track, t0 = TT_TRACKS[j % len(TT_TRACKS)]
        t0 += rng.uniform(0, 3)
    else:
        track, t0 = YT_TRACKS[j % len(YT_TRACKS)], rng.uniform(5, 40)
    audio(track, t0, dur, keep / "a.wav")
    ins, fc = [], []
    for k, d in enumerate(DUR):
        ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(keep / f"s{k + 1}.png")]
        fc.append(f"[{k}:v]trim=end_frame={round(d * FPS)},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[p{k}]")
    nf = sum(round(d * FPS) for d in DUR)
    fc.append("".join(f"[p{k}]" for k in range(6)) + f"concat=n=6:v=1:a=0,settb=1/{FPS},setpts=N,fps={FPS}[v]")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(keep / "a.wav"), "-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", "6:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--carousels", type=int, default=0)
    ap.add_argument("--videos", type=int, nargs=2, default=None)
    ap.add_argument("--plat", default=None)
    ap.add_argument("--jobs", type=int, default=14)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        t = WORK / "test"
        t.mkdir(parents=True, exist_ok=True)
        cs = combos(2, 99)
        row = []
        for n, fr in enumerate(cs, 1):
            for k, im in enumerate(slides(fr, random.Random(n), 1080, 1440, 300), 1):
                p = t / f"c{n}_s{k}.jpg"
                im.convert("RGB").save(p, quality=90)
                row.append(p)
        S = Image.new("RGB", (270 * 6, 360 * 2), "white")
        for i, p in enumerate(row):
            S.paste(Image.open(p).resize((270, 360)), (270 * (i % 6), 360 * (i // 6)))
        S.save(WORK / "_test_car.jpg", quality=88)
        video(cs[0], "TT", 1, 5, t / "test_tt.mp4")
        video(cs[1], "YT", 2, 5, t / "test_yt.mp4")
        print("тест →", t)
    if a.carousels:
        carousels(a.carousels)
    if a.videos:
        videos(*a.videos, jobs=a.jobs, plat=a.plat, reverse=a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
