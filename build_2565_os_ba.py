#!/usr/bin/env python3
"""POST-2565 OneState США · «до 1.3 / после 1.3» + мемность, промокод ONESTATE11 — 23.12 (ночь).

ТЗ: та же точка в OneState до 1.3 и после 1.3 (один ракурс, одно время суток), меняется только графика. Готовые
ассеты клиента «Graphics, Before / After the Update» (6 точек × 9:16 и 16:9, внутри уже переход-шторка и плашка
UPDATE 1.3) + баннер ONESTATE11. 200 роликов ≤ 10 с; «их рефы скучные — добавить мемности; можно смешать low/high
cortisol». Ассеты без звука.

Две концепции (вперемешку):
  A «раскрытие» (≈60 %) — две точки подряд, у каждой ~1 с «до» → шторка → «после»; мем-хук сверху (белый, чёрная
    обводка), на шторке whoosh + удар, музыка noCID; баннер с 1 с до конца; последние 2 с — закрывашка.
  B «cortisol» (≈40 %) — мем @gakidx как в 2169: «High cortisol … ❌» + кортизол-метр в красном на «до»,
    смена ровно на шторке → «TRUE low cortisol … ✅» + метр в зелёном на «после»; звук мема (смена = начало музыки).
Раскладки: full9 (ассет 9:16 целиком), crop16 (окно 9:16 из 16:9 в трёх положениях), sq16 (квадрат 1:1 из 16:9,
сверху подпись на чёрном — как мем).

  python build_2565_os_ba.py --test          # 6 тестов → output/_work/2565/test
  python build_2565_os_ba.py --batch 200     # → output/2565_onestate_ONESTATE11_200
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID, CODE = "2565", "ONESTATE11"
W, H, FPS = 1080, 1920, 30
SQ_Y = 370
D = ROOT / "downloads" / ID
WORK = ROOT / "output" / "_work" / ID
PROXY, LAY = WORK / "proxy", WORK / "layers"
BA = D / "ba"
BANNER = D / "banner_ONESTATE11.mov"
MEME = ROOT / "downloads" / "2169" / "meme" / "meme.mp4"      # @gakidx High/Low cortisol, смена в 5,7 с
MEME_SW = 5.7
TTF = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
EMO = ROOT / "assets" / "emoji_apple_160"
MUSIC = sorted((ROOT / "downloads" / "yt_music_fix_1119" / "noCID").glob("*.mp3"))
MUSIC = [m for m in MUSIC if m.stem.split("_")[0] in ("phonk", "trap", "drill", "funk", "house", "hiphop", "hiphop90s",
                                                         "trailer")]
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
WHOOSH = [SFX / "whoosh" / "effect_382717.mp3", SFX / "whoosh" / "simple_382724.mp3"]
BOOM = [SFX / "boom" / "free_487662.mp3", SFX / "boom" / "impact05_352465.mp3", SFX / "boom" / "impact03_294435.mp3"]

# начало шторки (с) и длина ассета — по насыщенности + проверено глазами (w9.jpg / w16.jpg)
WIPE = {"9": {1: 1.32, 2: 1.20, 3: 2.04, 4: 1.64, 5: 1.48, 6: 1.92},
        "16": {1: 1.20, 2: 1.20, 3: 1.96, 4: 1.80, 5: 1.96, 6: 1.20}}
WIPE_LEN = 0.45
OFFS = (-0.6, 0.0, 0.6)                                   # положение окна в кадре 16:9: левое / среднее / правое
# x окна в 2560×1440: плашка «UPDATE 1.3» стоит на x 1896–2284, y 1223–1277 — окно берёт её целиком или не берёт
XPOS = {"crop16": {-0.6: 350, 0.0: 875, 0.6: 1490}, "sq16": {-0.6: 0, 0.0: 220, 0.6: 440}}

HOOKS = [("same spot. same angle.", "only the graphics changed", "1f62d"),
         ("OneState before 1.3", "vs after 1.3", "1f480"),
         ("they really called this", "a small update", "1f62d"),
         ("POV: you haven't opened", "OneState since 1.2", None),
         ("bro the 1.3 update", "is actually insane", "1f525"),
         ("OneState devs really", "said let them cook", "1f525"),
         ("is this even", "the same game??", "1f62d"),
         ("the 1.3 glow up", "is unreal", "1f525"),
         ("nobody talks about how", "different 1.3 looks", "1f440"),
         ("old OneState", "vs new OneState", "1f480")]
CORT = [("High cortisol OneState", "TRUE low cortisol OneState"),
        ("OneState before 1.3", "OneState after 1.3"),
        ("High cortisol graphics", "TRUE low cortisol graphics")]
CLOSE = ["OneState — free on iOS and Android", f"Code {CODE}", "your turn 👀"]


# ---------------- заготовки ----------------
def nfr(path: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return int(r.stdout.strip())


def proxy(kind: str, i: int, off: float | None = None) -> Path:
    """Ассет → 30 к/с (25 → 30 смешиванием соседних кадров, не повтором). kind: full9 | crop16 | sq16."""
    name = f"{kind}_{i}" + ("" if off is None else f"_{off:+.1f}")
    dest = PROXY / f"{name}.mp4"
    if dest.exists() and dest.stat().st_size > 50_000:
        return dest
    PROXY.mkdir(parents=True, exist_ok=True)
    if kind == "full9":
        src, vf = BA / f"{i}_9x16.mp4", "scale=1080:1920:flags=lanczos"
    elif kind == "crop16":
        x = XPOS["crop16"][off]
        src, vf = BA / f"{i}_16x9.mp4", f"crop=810:1440:{x}:0,scale=1080:1920:flags=lanczos"
    else:
        x = XPOS["sq16"][off]
        src, vf = BA / f"{i}_16x9.mp4", f"crop=1440:1440:{x}:0,scale=1080:1080:flags=lanczos"
    tmp = dest.with_suffix(".tmp.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"{vf},framerate=fps={FPS},format=yuv420p",
                    "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "16", "-g", "15", "-bf", "0", "-an",
                    "-map_metadata", "-1", str(tmp)], check=True)
    tmp.replace(dest)
    return dest


def all_proxies() -> None:
    jobs = [("full9", i, None) for i in range(1, 7)] + [(k, i, o) for k in ("crop16", "sq16") for i in range(1, 7)
                                                         for o in OFFS]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: proxy(*j), jobs))


def src_of(kind: str) -> str:
    return "9" if kind == "full9" else "16"


# ---------------- слои ----------------
def font(px: int, w: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(TTF / f"TikTokSans16pt-{w}.ttf"), px)


def emoji(code: str, px: int) -> Image.Image:
    return Image.open(EMO / f"{code}.png").convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)


def text_block(lines: list[str], emo: str | None, cy: int, px: int = 62, maxw: int = 720) -> Image.Image:
    """Строки по центру, белые с чёрной обводкой + мягкая тень; эмодзи после последней строки."""
    f = font(px)
    ew = round(px * 1.05) + 12 if emo else 0
    while max(f.getlength(t) + (ew if k == len(lines) - 1 else 0) for k, t in enumerate(lines)) > maxw:
        px -= 2
        f = font(px)
        ew = round(px * 1.05) + 12 if emo else 0
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    lh = round(px * 1.22)
    y0 = cy - lh * (len(lines) - 1) / 2
    sw = max(4, round(px * 0.09))
    for k, t in enumerate(lines):
        last = k == len(lines) - 1
        tw = f.getlength(t) + (ew if last else 0)
        x0 = (W - tw) / 2
        d.text((x0, y0 + k * lh), t, font=f, fill="white", anchor="lm", stroke_width=sw, stroke_fill="black")
        if last and emo:
            e = emoji(emo, round(px * 1.05))
            lay.alpha_composite(e, (round(x0 + f.getlength(t) + 12), round(y0 + k * lh - e.height / 2)))
    return add_shadow(lay, blur=10, opacity=0.6, offset=(0, 4), grow=3, pad=0)


def gauge(level: float) -> Image.Image:
    """Карточка «CORTISOL LEVEL» как в меме (из 2169): level 0 — low, 1 — high."""
    import math
    S = 3
    cw, ch = 300 * S, 214 * S
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, cw - 1, ch - 1), 10 * S, fill=(255, 255, 255, 255))
    d.text((cw / 2, 26 * S), "CORTISOL LEVEL", font=font(19 * S, "SemiBold"), fill=(40, 40, 40), anchor="mm")
    cx, cy, r, rw = cw / 2, 176 * S, 112 * S, 50 * S
    cols = [(60, 170, 60), (140, 200, 50), (250, 200, 40), (245, 130, 40), (220, 40, 40)]
    for i, c in enumerate(cols):
        d.pieslice((cx - r, cy - r, cx + r, cy + r), 180 + i * 36, 180 + (i + 1) * 36, fill=c + (255,))
    d.pieslice((cx - r + rw, cy - r + rw, cx + r - rw, cy + r - rw), 180, 360, fill=(255, 255, 255, 255))
    for lab, ang in (("LOW", 160), ("NORMAL", 90), ("HIGH", 20)):
        rr = r + (24 if lab != "NORMAL" else 16) * S
        d.text((cx + rr * math.cos(math.radians(ang)), cy - rr * math.sin(math.radians(ang)) + 4 * S), lab,
               font=font(13 * S, "SemiBold"), fill=(40, 40, 40), anchor="mm")
    ang = math.radians(180 - 180 * (0.08 + 0.84 * level))
    tip = (cx + (r - 14 * S) * math.cos(ang), cy - (r - 14 * S) * math.sin(ang))
    d.line((cx, cy, *tip), fill=(30, 30, 30), width=7 * S)
    d.ellipse((cx - 13 * S, cy - 13 * S, cx + 13 * S, cy + 13 * S), fill=(30, 30, 30))
    d.ellipse((cx - 5 * S, cy - 5 * S, cx + 5 * S, cy + 5 * S), fill=(200, 200, 200))
    return card.resize((cw // S, ch // S), Image.Resampling.LANCZOS)


def closing(i: int) -> Image.Image:
    text = CLOSE[i]
    if " — " in text:
        head, sub = text.split(" — ")
        lay = text_block([head], None, 1190, 74)
        lay.alpha_composite(text_block([sub], None, 1262, 46))
        return lay
    if text.endswith("👀"):
        return text_block([text.replace(" 👀", "")], "1f440", 1240, 60)
    return text_block([text], None, 1240, 60)


def save_checked(img: Image.Image, path: Path) -> None:
    """Слой сохраняем обрезанным по рамке (+ координаты в .json): наложение маленькой картинки в разы дешевле
    наложения полного кадра 1080×1920 с прозрачностью."""
    bb = img.getbbox()
    if bad := check_box(W, H, bb):
        raise SystemExit(f"{path.name}: вне безопасной зоны {bb} {bad}")
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(path)
    path.with_suffix(".json").write_text(json.dumps([x0, y0]), encoding="utf-8")


def pos(path: Path) -> str:
    x, y = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    return f"{x}:{y}"


def layers() -> None:
    LAY.mkdir(parents=True, exist_ok=True)
    for k, (a, b, e) in enumerate(HOOKS):
        for lay_kind, cy in (("over", 340), ("sq", 292)):
            p = LAY / f"hook{k}_{lay_kind}.png"
            if not p.with_suffix(".json").exists():
                save_checked(text_block([a, b], e, cy, 64 if lay_kind == "over" else 60), p)
    for k, (hi, lo) in enumerate(CORT):
        for lay_kind, cy, gy in (("over", 300, 420), ("sq", 300, SQ_Y + 30)):
            for key, text, emo, lvl in (("hi", hi, "274c", 0.97), ("lo", lo, "2705", 0.04)):
                p = LAY / f"cort{k}_{key}_{lay_kind}.png"
                if p.with_suffix(".json").exists():
                    continue
                lay = text_block([text], emo, cy, 58, 720)
                g = gauge(lvl)
                lay.alpha_composite(g, (W - 150 - g.width, gy))
                save_checked(lay, p)
    for i in range(len(CLOSE)):
        p = LAY / f"close{i}.png"
        if not p.with_suffix(".json").exists():
            save_checked(closing(i), p)
    bc = LAY / "banner.mov"                                   # только плашка, 800 px, x 140–940
    if not bc.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(BANNER), "-vf",
                        "crop=966:238:57:841,scale=800:-2:flags=lanczos,fps=30,format=argb", "-c:v", "qtrle",
                        str(bc)], check=True)


# ---------------- план ----------------
def seg_len(kind: str, i: int, off) -> float:
    return nfr(proxy(kind, i, off)) / FPS


def plan(total: int, seed: int) -> list[dict]:
    rng0 = random.Random(seed)
    lens = {}
    for kind in ("full9", "crop16", "sq16"):
        for i in range(1, 7):
            for o in ([None] if kind == "full9" else OFFS):
                lens[(kind, i, o)] = seg_len(kind, i, o)
    out, used = [], set()
    nA = round(total * 0.6)
    kinds_A = ["full9"] * 2 + ["crop16", "sq16"]
    kinds_B = ["full9", "sq16"]
    for n in range(total):
        rng = random.Random(seed * 1000 + n)
        for _ in range(500):
            if n < nA or (n >= nA and False):
                kind = kinds_A[n % len(kinds_A)] if rng.random() < 0.7 else rng.choice(kinds_A)
                a, b = rng.sample(range(1, 7), 2)
                oa = None if kind == "full9" else rng.choice(OFFS)
                ob = None if kind == "full9" else rng.choice(OFFS)
                wa, wb = WIPE[src_of(kind)][a], WIPE[src_of(kind)][b]
                pa, pb = rng.uniform(0.75, 1.15), rng.uniform(0.75, 1.15)
                sa, sb = max(0.0, wa - pa), max(0.0, wb - pb)
                ea = lens[(kind, a, oa)] - 0.12
                eb = lens[(kind, b, ob)] - 0.12
                da = round((ea - sa) * FPS) / FPS
                db = round((eb - sb) * FPS) / FPS
                if da < 2.6:
                    continue
                db = min(db, round((9.9 - da) * FPS) / FPS)
                if db < 2.4 or sb + db < wb + WIPE_LEN + 0.6:
                    continue
                hook = rng.randrange(len(HOOKS))
                key = ("A", kind, a, b, hook)
                if key in used:
                    continue
                used.add(key)
                out.append({"c": "A", "kind": kind, "segs": [(a, oa, sa, da), (b, ob, sb, db)],
                            "wipes": [wa - sa, da + wb - sb], "hook": hook, "close": n % len(CLOSE),
                            "music": str(rng.choice(MUSIC)), "moff": rng.uniform(12, 50),
                            "whoosh": str(rng.choice(WHOOSH)), "boom": str(rng.choice(BOOM))})
                break
            else:
                kind = kinds_B[n % 2] if rng.random() < 0.7 else rng.choice(kinds_B)
                x, y, z = rng.sample(range(1, 7), 3)
                ox, oy, oz = (None, None, None) if kind == "full9" else (rng.choice(OFFS), rng.choice(OFFS),
                                                                          rng.choice(OFFS))
                W_ = WIPE[src_of(kind)]
                wy = W_[y]
                pre = rng.uniform(0.55, 1.1) if wy < 1.7 else 0.0
                # «до» точки X (кусок до её шторки), затем Y с начала (её шторка = смена), затем «после» Z
                sx = max(0.0, W_[x] - 0.12 - pre)
                dx = round(pre * FPS) / FPS
                if dx and sx + dx > W_[x] - 0.1:
                    continue
                sw = dx + wy + WIPE_LEN / 2
                dy = round((lens[(kind, y, oy)] - 0.12) * FPS) / FPS
                dur = round(min(7.2, max(6.0, sw + 3.6)) * FPS) / FPS
                dz = round((dur - dx - dy) * FPS) / FPS
                sz = W_[z] + WIPE_LEN + 0.35
                if dz > 0 and sz + dz > lens[(kind, z, oz)] - 0.12:
                    continue
                if MEME_SW - sw < 0:
                    continue
                segs = ([(x, ox, sx, dx)] if dx else []) + [(y, oy, 0.0, min(dy, dur - dx))] + \
                       ([(z, oz, sz, dz)] if dz > 0.05 else [])
                ct = rng.randrange(len(CORT))
                key = ("B", kind, x if dx else 0, y, z, ct)
                if key in used:
                    continue
                used.add(key)
                out.append({"c": "B", "kind": kind, "segs": segs, "sw": sw, "dur": dur, "cort": ct,
                            "close": n % len(CLOSE), "aoff": MEME_SW - sw})
                break
        else:
            raise RuntimeError(f"нет варианта для {n}")
    rng0.shuffle(out)
    for p in out:                                   # у 16:9 клипа 3 первый кадр чёрный → начинаем со 2-го
        p["segs"] = [type(sg)((sg[0], sg[1], 1 / FPS, *sg[3:])) if p["kind"] in ("crop16", "sq16") and sg[0] == 3
                     and sg[2] < 1 / 60 else sg for sg in p["segs"]]
    return out


# ---------------- сборка ----------------
def render(p: dict, dest: Path) -> Path:
    kind = p["kind"]
    ins, parts = [], []
    for k, (i, o, s, d) in enumerate(p["segs"]):
        s0, nf = round(s * FPS), round(d * FPS)               # режем по номеру кадра, не по времени (-ss = сдвиг на 1)
        ins += ["-i", str(proxy(kind, i, o))]
        parts.append(f"[{k}:v]trim=start_frame={s0}:end_frame={s0 + nf},setpts=PTS-STARTPTS[p{k}]")
    n = len(p["segs"])
    dur = sum(round(s[3] * FPS) for s in p["segs"]) / FPS
    lt = "sq" if kind == "sq16" else "over"
    idx = n
    fc = ";".join(parts) + ";" + "".join(f"[p{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0,fps={FPS}[sq];"
    if kind == "sq16":
        fc += f"color=black:s={W}x{H}:r={FPS}:d={dur:.3f}[bg];[bg][sq]overlay=0:{SQ_Y}:shortest=1[v0];"
    else:
        fc += "[sq]null[v0];"
    if p["c"] == "A":
        hp = LAY / f"hook{p['hook']}_{lt}.png"
        ins += ["-i", str(hp)]
        fc += f"[v0][{idx}:v]overlay={pos(hp)}[v1];"
        idx += 1
        bstart = 1.0
    else:
        hi, lo = LAY / f"cort{p['cort']}_hi_{lt}.png", LAY / f"cort{p['cort']}_lo_{lt}.png"
        ins += ["-i", str(hi), "-i", str(lo)]
        fc += (f"[v0][{idx}:v]overlay={pos(hi)}:enable='lt(t,{p['sw']:.3f})'[vh];"
               f"[vh][{idx + 1}:v]overlay={pos(lo)}:enable='gte(t,{p['sw']:.3f})'[v1];")
        idx += 2
        bstart = p["sw"]
    cp = LAY / f"close{p['close']}.png"
    ins += ["-stream_loop", "-1", "-i", str(LAY / "banner.mov"), "-i", str(cp)]
    by = 1300
    fc += (f"[{idx}:v]trim=duration={dur - bstart:.3f},setpts=PTS-STARTPTS+{bstart:.3f}/TB[bn];"
           f"[v1][bn]overlay=140:{by}:eof_action=pass[v2];"
           f"[v2][{idx + 1}:v]overlay={pos(cp)}:enable='gte(t,{dur - 2:.3f})',format=yuv420p[v]")
    idx += 2
    if p["c"] == "A":
        moff = max(0.0, min(p["moff"], mdur(p["music"]) - dur - 1.0))     # трек короче смещения → без звука
        ins += ["-ss", f"{moff:.2f}", "-t", f"{dur + 0.5:.3f}", "-i", p["music"]]
        am = idx
        sfx = []
        for w in p["wipes"]:
            ins += ["-i", p["whoosh"], "-i", p["boom"]]
            sfx.append((idx + 1, max(0.0, w - 0.25)))
            sfx.append((idx + 2, w + WIPE_LEN * 0.6))
            idx += 2
        afc = f"[{am}:a]volume=0.55,afade=t=in:d=0.3,afade=t=out:st={dur - 0.4:.3f}:d=0.4[m];"
        tags = ["[m]"]
        for k, (j, t0) in enumerate(sfx):
            vol = 0.9 if k % 2 == 0 else 1.0
            afc += f"[{j}:a]volume={vol},adelay={round(t0 * 1000)}:all=1[s{k}];"
            tags.append(f"[s{k}]")
        afc += (f"{''.join(tags)}amix=inputs={len(tags)}:normalize=0:duration=first,atrim=duration={dur:.3f},"
                f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    else:
        ins += ["-ss", f"{p['aoff'] + 0.0:.3f}", "-t", f"{dur:.3f}", "-i", str(MEME)]
        afc = (f"[{idx}:a]asetpts=PTS-STARTPTS,afade=t=out:st={dur - 0.3:.3f}:d=0.3,loudnorm=I=-14:TP=-1.5:LRA=11,"
               f"aresample=48000[a]")
    fc += ";" + afc
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = None
    for attempt in range(4):
        with gpu_slot():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                                "-t", f"{dur:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar",
                                "48000", *G.CLEAN, str(dest)], capture_output=True, text=True)
        if r.returncode == 0 and valid(dest, dur):
            return dest
        dest.unlink(missing_ok=True)
        time.sleep(2 + 3 * attempt)
    raise RuntimeError(f"{dest.name}: не собрался: {r.stderr[-400:] if r else ''}")


_MD: dict = {}


def mdur(f: str) -> float:
    if f not in _MD:
        _MD[f] = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                                      capture_output=True, text=True).stdout.strip() or 0)
    return _MD[f]


def valid(f: Path, dur: float) -> bool:
    if not f.exists() or f.stat().st_size < 200_000:
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.split()
    v = [int(x.split(",")[1]) for x in r if x.startswith("video,")]
    return bool(v) and abs(v[0] - round(dur * FPS)) <= 1 and any(x.startswith("audio,") for x in r)


# ---------------- проверка ----------------
_PX: dict = {}


def small(path: Path, sq: bool = False) -> np.ndarray:
    """Кадры 108×192 серым; sq — из ролика берём только квадрат y 370–1450 (как заготовка sq16)."""
    vf = (f"crop=1080:1080:0:{SQ_Y}," if sq else "") + "scale=108:192,format=gray"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 192, 108).astype(np.int16)


def frame_check(p: dict, f: Path) -> list[str]:
    """Каждый кадр ролика = кадр заготовки по плану (полоса без подписей/метра/баннера); соседний кадр заготовки
    не подходит лучше (сдвиг) и содержимое совпадает. Плюс G.bad_frames."""
    kind = p["kind"]
    sq = kind == "sq16"
    out = small(f, sq)
    r0, r1 = (60, 135) if sq else (72, 112)                 # sq: y квадрата 337–760; иначе y кадра 720–1120
    exp = []
    for (i, o, s, d) in p["segs"]:
        key = (kind, i, o)
        if key not in _PX:
            _PX[key] = small(proxy(kind, i, o))
        exp += [(key, round(s * FPS) + k) for k in range(round(d * FPS))]
    if abs(len(exp) - len(out)) > 1:
        return [f"кадров {len(out)} ≠ план {len(exp)}"]
    errs = []
    for t in range(min(len(out), len(exp))):
        key, e = exp[t]
        a = _PX[key]
        o = out[t, r0:r1, 14:94]

        def ex(k):
            return a[min(max(k, 0), len(a) - 1), r0:r1, 14:94]
        d0 = np.abs(o - ex(e)).mean()
        dn = min(np.abs(o - ex(e + k)).mean() for k in (-2, -1, 1, 2))
        if d0 > 9 or (d0 > 2.5 and dn + 0.6 < d0):
            errs.append(f"кадр {t}: d0={d0:.1f} соседний {dn:.1f}")
    b = G.bad_frames(f)
    if b:
        errs.append(f"bad_frames {b[:6]}")
    return errs


def lufs(f: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    for line in reversed(r.splitlines()):
        if line.strip().startswith("I:"):
            return float(line.split()[1])
    return 0.0


def progress(stage: str, done: int, total: int) -> None:
    q = ROOT / "output" / "_work" / "_qa_progress"
    q.mkdir(parents=True, exist_ok=True)
    (q / f"{os.getpid()}.json").write_text(json.dumps({"stage": f"2565 {stage}", "done": done, "total": total},
                                                       ensure_ascii=False), encoding="utf-8")


def build_list(items: list[tuple[dict, Path]], jobs: int, label: str) -> list:
    done, fails = [0], []

    def one(it):
        try:
            one_(it)
        except Exception as e:                       # один ролик не валит всю партию
            fails.append((it[1].name, [str(e)[:200]]))
            print("ПРОВАЛ", it[1].name, str(e)[:300], flush=True)
            done[0] += 1

    def one_(it):
        p, dest = it
        for attempt in range(3):
            if not valid(dest, sum(round(s[3] * FPS) for s in p["segs"]) / FPS):
                render(p, dest)
            errs = frame_check(p, dest)
            lu = lufs(dest)
            if not (-17 <= lu <= -12):
                errs.append(f"громкость {lu}")
            if not errs:
                break
            fails.append((dest.name, errs[:3]))
            print("ПРОВАЛ", dest.name, errs[:4], flush=True)
            for _ in range(10):
                try:
                    dest.unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(1)
        done[0] += 1
        progress(label, done[0], len(items))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, items))
    return fails


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=5)
    a = ap.parse_args()
    progress("подготовка", 0, 1)
    all_proxies()
    layers()
    if a.test:
        pl = plan(60, 2565)
        pick, seen = [], set()
        for p in pl:                                         # по одному на каждую концепцию × раскладку
            k = (p["c"], p["kind"])
            if k not in seen:
                seen.add(k)
                pick.append(p)
        out = WORK / "test_build"
        items = [(p, out / f"{ID}_test{k + 1}_{p['c']}_{p['kind']}.mp4") for k, p in enumerate(pick)]
        fails = build_list(items, 5, "тесты")
        print("тесты:", len(items), "ошибок:", fails, flush=True)
    if a.batch:
        out = ROOT / "output" / f"{ID}_onestate_{CODE}_{a.batch}"
        pl = plan(a.batch, 2565)
        (WORK / "plan.json").write_text(json.dumps(pl, ensure_ascii=False, indent=0), encoding="utf-8")
        items = [(p, out / f"{ID}_onestate_{CODE}_{k + 1:03d}.mp4") for k, p in enumerate(pl)]
        t0 = time.time()
        fails = build_list(items, a.jobs, "сборка")
        print(f"готово {len(list(out.glob('*.mp4')))} из {a.batch} за {time.time() - t0:.0f} с; пересборок {len(fails)}",
              fails[:8], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
