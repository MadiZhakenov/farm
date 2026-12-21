#!/usr/bin/env python3
"""POST-2169 OneState · мем High / Low cortisol (США, 6 с, промокод ONESTATE13) — 10.12.

Мем: @gakidx «High cortisol RE ❌ → TRUE low cortisol RE ✅» (звук мема — оригинальный, кусок 3,3–9,3 с: смена
на 2,4 с попадает в начало музыки). У нас: 0–2,4 с «High cortisol OneState ❌» — трэш из игры (старая графика
до 1.3 в тумане или стресс: перестрелка банд); 2,4–6 с «TRUE low cortisol OneState ✅» — красивый движ 1.3
(дрон над хайвеем, суперкары, город). Кортизол-метр как в меме (стрелка в красном → в зелёном), вспышка на смене.
Раскладка 1:1 (видео-квадрат по центру, сверху/снизу чёрное, подпись на чёрном), баннер ONESTATE13 с 2,4 с до
конца, последние 2 с — закрывающая надпись (одна из трёх по брифу).

  python build_2169_cortisol.py --test        # 4 ролика → output/_work/2169/test
  python build_2169_cortisol.py --batch 250   # → output/2169_onestate_ONESTATE13_TT_250
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID, CODE = "2169", "ONESTATE13"
W, H, FPS, DUR, SW = 1080, 1920, 30, 6.0, 2.4        # SW — смена high → low
SQ_Y = 370                                            # квадрат 1080×1080: y 370–1450
D = ROOT / "downloads" / ID
WORK = ROOT / "output" / "_work" / ID
PROXY, LAY = WORK / "proxy", WORK / "layers"
MEME = D / "meme" / "meme.mp4"
BANNER = D / "banner" / "OneState_PromoBanner_V2_Loop_NoAmount_EN_03_ONESTATE13.mov"
G13 = ROOT / "downloads" / "1806" / "g13"
GR, RN = G13 / "Graphics, Before _ After the Update", G13 / "The State Renovation Has Begun"
SRC = D / "src"
TT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
EMO = ROOT / "assets" / "emoji_apple_160"

# куски: имя → (файл, t0, t1, сдвиг кропа по x: 0 — центр, -1…1 — к краю)
TRASH = {
    "g1_old": (GR / "1_16x9.mp4", 0.0, 1.16, 0.0), "g2_old": (GR / "2_16x9.mp4", 0.0, 1.08, 0.0),
    "g3_old": (GR / "3_16x9.mp4", 0.08, 2.0, 0.0), "g4_old": (GR / "4_16x9.mp4", 0.12, 1.68, 0.0),
    "g5_old": (GR / "5_16x9.mp4", 0.0, 1.68, 0.0), "g6_old": (GR / "6_16x9.mp4", 0.0, 1.08, 0.0),
    "fight": (SRC / "Police_job_fight_with_Gang.mp4", 1.7, 4.3, 0.0),
    "arrest": (SRC / "Polic_job.mp4", 8.0, 12.6, 0.0), "pdrive": (SRC / "Polic_job.mp4", 18.9, 23.0, 0.0),
}
LOW = {
    "drone": (RN / "Movie_998.mp4", 0.5, 12.9, 0.0), "car1690": (RN / "Movie_1690_f.mp4", 0.3, 32.5, 0.0),
    "beach": (RN / "Movie_3115_f.mp4", 0.2, 4.95, 0.0), "city901": (RN / "Movie_901_f.mp4", 0.2, 14.4, 0.0),
    "cars": (SRC / "Cars.mp4", 0.2, 34.2, 0.0), "street886": (RN / "Movie_886.mp4", 0.1, 6.0, 0.0),
}
CLOSE = ["OneState — free on iOS and Android", "Code ONESTATE13", "your turn 👀"]

TESTS = [  # (трэш-куски [(имя, длительность)], движ (имя, старт), закрывающая)
    ([("g2_old", 1.08), ("g6_old", 1.32)], ("drone", 1.0), 0),
    ([("g3_old", 1.92), ("g1_old", 0.48)], ("car1690", 9.0), 1),
    ([("fight", 2.4)], ("cars", 13.0), 2),
    ([("g1_old", 1.16), ("g3_old", 1.24)], ("beach", 0.6), 0),
]


def proxy(name: str, spec: tuple) -> Path:
    """Кусок исходника → квадрат 1080×1080, 30 к/с, h264 (один раз; распаковка на видеокарте)."""
    src, t0, t1, off = spec
    dest = PROXY / f"{name}.mp4"
    if dest.exists():
        return dest
    PROXY.mkdir(parents=True, exist_ok=True)
    _, sw, sh = G.probe(src)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split("/")
    rate = float(r[0]) / float(r[1])
    # 25 к/с → 30: смешиванием соседних кадров, а не повтором каждого 5-го (повтор = рывок)
    conv = f"fps={FPS}" if rate % FPS == 0 else f"framerate=fps={FPS}"
    side = min(sw, sh)
    x = round((sw - side) / 2 * (1 + off) / 2) * 2
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-hwaccel", "cuda",
                    "-i", str(src), "-vf", f"crop={side}:{side}:{x}:{(sh - side) // 2},scale=1080:1080:flags=lanczos,"
                    f"{conv}", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "15",
                    "-bf", "0", "-an", "-map_metadata", "-1", str(dest)], check=True)
    return dest


# ---------------- слои ----------------
def font(px: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(TT / ("TikTokSans16pt-Bold.ttf" if bold else "TikTokSans16pt-SemiBold.ttf")), px)


def emoji(code: str, px: int) -> Image.Image:
    return Image.open(EMO / f"{code}.png").convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)


def title(text: str, emo: str) -> Image.Image:
    """Подпись мема на чёрном над квадратом: белый жирный + эмодзи справа, по центру."""
    px = 58
    while font(px).getlength(text) + 14 + px * 1.1 > 780:
        px -= 1
    f = font(px)
    e = emoji(emo, round(px * 1.1))
    tw = f.getlength(text) + 14 + e.width
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x0, cy = (W - tw) / 2, 300
    d.text((x0, cy), text, font=f, fill="white", anchor="lm")
    lay.alpha_composite(e, (round(x0 + f.getlength(text) + 14), cy - e.height // 2 + 2))
    return lay


def gauge(level: float) -> Image.Image:
    """Карточка «CORTISOL LEVEL» как в меме: белая, полукруг зелёный → красный, стрелка; level 0 (low) … 1 (high)."""
    import math
    S = 3                                                  # рисуем ×3 и уменьшаем — гладко
    cw, ch = 300 * S, 214 * S
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, cw - 1, ch - 1), 10 * S, fill=(255, 255, 255, 255))
    d.text((cw / 2, 26 * S), "CORTISOL LEVEL", font=font(19 * S, False), fill=(40, 40, 40), anchor="mm")
    cx, cy, r, rw = cw / 2, 176 * S, 112 * S, 50 * S
    cols = [(60, 170, 60), (140, 200, 50), (250, 200, 40), (245, 130, 40), (220, 40, 40)]
    for i, c in enumerate(cols):
        a0, a1 = 180 + i * 36, 180 + (i + 1) * 36
        d.pieslice((cx - r, cy - r, cx + r, cy + r), a0, a1, fill=c + (255,))
    d.pieslice((cx - r + rw, cy - r + rw, cx + r - rw, cy + r - rw), 180, 360, fill=(255, 255, 255, 255))
    for lab, ang in (("LOW", 160), ("NORMAL", 90), ("HIGH", 20)):
        rr = r + (24 if lab != "NORMAL" else 16) * S
        d.text((cx + rr * math.cos(math.radians(ang)), cy - rr * math.sin(math.radians(ang)) + 4 * S), lab,
               font=font(13 * S, False), fill=(40, 40, 40), anchor="mm")
    ang = math.radians(180 - 180 * (0.08 + 0.84 * level))
    tip = (cx + (r - 14 * S) * math.cos(ang), cy - (r - 14 * S) * math.sin(ang))
    d.line((cx, cy, *tip), fill=(30, 30, 30), width=7 * S)
    d.ellipse((cx - 13 * S, cy - 13 * S, cx + 13 * S, cy + 13 * S), fill=(30, 30, 30))
    d.ellipse((cx - 5 * S, cy - 5 * S, cx + 5 * S, cy + 5 * S), fill=(200, 200, 200))
    return card.resize((cw // S, ch // S), Image.Resampling.LANCZOS)


def closing(i: int) -> Image.Image:
    """Закрывающая надпись последние 2 с, над баннером, белая с тенью. «OneState — free on iOS and Android» —
    заголовок «OneState» + строка «free on iOS and Android» мельче (тире не висит в конце строки)."""
    text = CLOSE[i]
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    if " — " in text:
        head, sub = text.split(" — ")
        fh, fs = font(70), font(46, False)
        d.text((W / 2, 1196), head, font=fh, fill="white", anchor="mm")
        d.text((W / 2, 1262), sub, font=fs, fill="white", anchor="mm")
    else:
        f = font(58)
        eye = text.endswith("👀")
        t = text.replace(" 👀", "") if eye else text
        e = emoji("1f440", 64) if eye else None
        tw = f.getlength(t) + (12 + e.width if e else 0)
        x0, cy = (W - tw) / 2, 1250
        d.text((x0, cy), t, font=f, fill="white", anchor="lm")
        if e:
            lay.alpha_composite(e, (round(x0 + f.getlength(t) + 12), cy - e.height // 2))
    return add_shadow(lay, blur=9, opacity=0.85, offset=(0, 3), grow=4, pad=0)


def layers() -> None:
    LAY.mkdir(parents=True, exist_ok=True)
    for key, text, emo, lvl in (("hi", "High cortisol OneState", "274c", 0.97), ("lo", "TRUE low cortisol OneState", "2705", 0.04)):
        lay = title(text, emo)
        g = gauge(lvl)
        lay.alpha_composite(g, (W - 150 - g.width, SQ_Y + 30))
        lay.save(LAY / f"{key}.png")
        for box in (lay.getbbox(),):
            if bad := check_box(W, H, box):
                raise SystemExit(f"{key}: вне безопасной зоны {box} {bad}")
    for i in range(len(CLOSE)):
        c = closing(i)
        if bad := check_box(W, H, c.getbbox()):
            raise SystemExit(f"closing {i}: вне безопасной зоны {bad}")
        c.save(LAY / f"close{i}.png")
    bc = LAY / "banner.mov"                                # баннер: только плашка, 800 px, x 140–940
    if not bc.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(BANNER), "-vf",
                        "crop=966:238:57:841,scale=800:-2:flags=lanczos,format=argb", "-c:v", "qtrle", str(bc)], check=True)


# ---------------- ролик ----------------
def render(trash: list, low: tuple, ci: int, dest: Path) -> Path:
    ins, parts = [], []
    for k, it in enumerate(trash):
        name, st, dur = it if len(it) == 3 else (it[0], 0.0, it[1])
        ins += ["-ss", f"{st:.3f}", "-t", f"{dur:.3f}", "-i", str(proxy(name, TRASH[name]))]
        parts.append(f"[{k}:v]setpts=PTS-STARTPTS,trim=duration={dur:.3f}[p{k}]")
    n = len(trash)
    lname, lt = low
    ins += ["-ss", f"{lt:.3f}", "-t", f"{DUR - SW:.3f}", "-i", str(proxy(lname, LOW[lname]))]
    parts.append(f"[{n}:v]setpts=PTS-STARTPTS,trim=duration={DUR - SW:.3f},fade=t=in:st=0:d=0.25:color=white[pl]")
    ins += ["-i", str(LAY / "hi.png"), "-i", str(LAY / "lo.png"), "-i", str(LAY / f"close{ci}.png"),
            "-i", str(LAY / "banner.mov"), "-ss", "3.3", "-t", f"{DUR:.3f}", "-i", str(MEME)]
    i_hi, i_lo, i_cl, i_bn, i_au = n + 1, n + 2, n + 3, n + 4, n + 5
    cat = "".join(f"[p{k}]" for k in range(n)) + "[pl]"
    fc = ";".join(parts) + (
        f";{cat}concat=n={n + 1}:v=1:a=0,fps={FPS}[sq];color=black:s={W}x{H}:r={FPS}:d={DUR}[bg];"
        f"[bg][sq]overlay=0:{SQ_Y}:shortest=1[v0];"
        f"[v0][{i_hi}:v]overlay=0:0:enable='lt(t,{SW})'[v1];"
        f"[v1][{i_lo}:v]overlay=0:0:enable='gte(t,{SW})'[v2];"
        f"[{i_bn}:v]setpts=PTS-STARTPTS+{SW}/TB[bn];[v2][bn]overlay=140:1330:eof_action=pass[v3];"
        f"[v3][{i_cl}:v]overlay=0:0:enable='gte(t,{DUR - 2})',format=yuv420p[v];"
        f"[{i_au}:a]asetpts=PTS-STARTPTS,afade=t=out:st={DUR - 0.25}:d=0.25,loudnorm=I=-14:TP=-1.5:LRA=11,"
        f"aresample=48000[a]")
    dest.parent.mkdir(parents=True, exist_ok=True)
    import time
    for attempt in range(4):                                 # сбой видеокарты/кодировщика → пауза и повтор
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar",
                            "48000", *G.CLEAN, str(dest)], capture_output=True, text=True)
        if r.returncode == 0 and valid(dest):
            return dest
        dest.unlink(missing_ok=True)
        time.sleep(2 + 3 * attempt)
    raise RuntimeError(f"{dest.name}: не собрался: {r.stderr[-300:]}")


def valid(f: Path) -> bool:
    """Файл целый: 180 кадров видео и звук."""
    if not f.exists() or f.stat().st_size < 200_000:
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.split()
    v = [int(x.split(",")[1]) for x in r if x.startswith("video,")]
    return bool(v) and v[0] == round(DUR * FPS) and any(x.startswith("audio,") for x in r)


def dups(path: Path) -> set[int]:
    """Кадры заготовки, точно повторяющие предыдущий (повторы в самой записи игры) — окна с ними не берём."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=96:96,format=gray", "-f", "rawvideo",
                          "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 96).astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    return {i + 1 for i, v in enumerate(d) if v < 0.08}


def nfr(path: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return int(r.stdout.strip())


OLD = ["g1_old", "g2_old", "g3_old", "g6_old"]
STRESS = ["fight", "arrest", "pdrive"]
MOVE = {"drone": 3, "car1690": 2, "beach": 1, "city901": 2, "cars": 3, "street886": 1}   # вес


def plan(total: int, seed: int) -> list[tuple]:
    """Каждый ролик: трэш (через раз старая графика / стресс), движ 1.3 (клип и окно без повторов), закрывашка."""
    info = {}
    for n in OLD + STRESS + list(MOVE):
        pth = proxy(n, TRASH.get(n) or LOW[n])
        info[n] = (nfr(pth), dups(pth))

    def window(n: int, frames: int, rng: random.Random) -> int | None:
        tot, dd = info[n]
        ok = [s for s in range(0, tot - frames + 1) if not any(s < k < s + frames for k in dd)]
        return max(0, min(rng.choice(ok), tot - frames - 3)) if ok else None   # не упираться в последний кадр

    out, used = [], set()
    T, L = round(SW * FPS), round((DUR - SW) * FPS)
    moves = [m for m, w in MOVE.items() for _ in range(w)]
    for i in range(total):
        rng = random.Random(seed * 1000 + i)
        for _ in range(200):
            if i % 2 == 0:                                   # старая графика: 2 куска (или g3 целиком + кусок)
                a, b = rng.sample(OLD, 2)
                fa = min(info[a][0], rng.randint(24, 46))
                fb = T - fa
                if fb > info[b][0] or fb < 18:
                    continue
                trash = [(a, window(a, fa, rng), fa), (b, window(b, fb, rng), fb)]
            else:                                            # стресс: 1 кусок или 2 по ~1,2 с
                if rng.random() < 0.5:
                    a = rng.choice(STRESS)
                    trash = [(a, window(a, T, rng), T)]
                else:
                    a, b = rng.sample(STRESS, 2)
                    fa = rng.randint(30, 42)
                    trash = [(a, window(a, fa, rng), fa), (b, window(b, T - fa, rng), T - fa)]
            m = rng.choice(moves)
            ms = window(m, L, rng)
            if ms is None or any(t[1] is None for t in trash):
                continue
            key = (tuple((t[0], t[1] // 6) for t in trash), m, ms // 6)
            if key in used:
                continue
            used.add(key)
            out.append(([(t[0], t[1] / FPS, t[2] / FPS) for t in trash], (m, ms / FPS), i % len(CLOSE)))
            break
        else:
            raise RuntimeError(f"не нашлось варианта для {i}")
    return out


def progress(stage: str, done: int, total: int) -> None:
    import json, os
    q = ROOT / "output" / "_work" / "_qa_progress"
    q.mkdir(parents=True, exist_ok=True)
    (q / f"{os.getpid()}.json").write_text(json.dumps({"stage": f"2169 {stage}", "done": done, "total": total},
                                                       ensure_ascii=False), encoding="utf-8")


def batch(total: int, jobs: int) -> Path:
    out = ROOT / "output" / f"{ID}_onestate_{CODE}_{total}"
    out.mkdir(parents=True, exist_ok=True)
    progress("план", 0, total)
    pl = plan(total, 2169)
    done, bad = [0], []

    def one(i: int) -> None:
        dest = out / f"{ID}_onestate_{CODE}_{i + 1:03d}.mp4"
        for attempt in range(3):
            if not valid(dest):
                render(*pl[i], dest)
            b = G.bad_frames(dest)
            if not b:
                break
            dest.unlink()
            bad.append((i, b))
        done[0] += 1
        progress("сборка", done[0], total)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, range(total)))
    print("готово", len(list(out.glob("*.mp4"))), "из", total, "| пересборок из-за битых кадров:", len(bad), bad[:5],
          flush=True)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    layers()
    names = {n for t, _, _ in TESTS for n, _ in t} | {l[0] for _, l, _ in TESTS}
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda n: proxy(n, TRASH.get(n) or LOW[n]), sorted(names)))
    if a.test:
        out = WORK / "test"
        with ThreadPoolExecutor(4) as ex:
            fs = list(ex.map(lambda it: render(it[1][0], it[1][1], it[1][2], out / f"{ID}_test{it[0] + 1}.mp4"),
                             enumerate(TESTS)))
        for f in fs:
            print(f.name, "битых кадров:", G.bad_frames(f), flush=True)
    if a.batch:
        batch(a.batch, a.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
