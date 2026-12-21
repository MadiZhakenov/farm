"""2453 June's Journey · текстволлы «бабушка» — дубль залетевшей 2186 (те же 8 текстов дословно), 300 TT + 300 YT + 20 IG, 7 с:
бабушка → телефон с игрой → бабушка; белый текст с чёрной обводкой; свой план (seed 2453); проверка каждого готового.
  python build_2453_jj_granny.py --test            → output/_work/2453/test_v1 (8 роликов, по одному на текст) + лист
  python build_2453_jj_granny.py --batch --jobs 7  → output/2453_junes_journey_{TT_300,YT_300,IG_20} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
import build_1837_jj_mom as M  # noqa: E402  (музыка без Content ID)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

WORK = ROOT / "output" / "_work" / "2453"
LAY = WORK / "layers"
SRC = ROOT / "downloads" / "1815" / "pool"
W, H, FPS, DUR = 1080, 1920, 30, 7.0
NF = int(DUR * FPS)
SEGS = ((2.5, 2.0, 2.5), (2.0, 2.5, 2.5))                # бабушка → игра → бабушка
COUNTS = {"TT": 300, "YT": 300, "IG": 20}     # POST-2453 18.12: дубль залетевшей 2186 — 300 TT + 300 YT + 20 IG (юзер)
FOLDER = {p: f"2453_junes_journey_{p}_{c}" for p, c in COUNTS.items()}   # одна папка на площадку (с 15.12)

T = [  # ТЗ 2453 = ТЗ 2186 дословно (вступление + 7 пронумерованных; номера убраны)
    'my sister is texting me “mom said you canceled.” i’m literally on mom’s couch. there are two mugs and june’s journey is already open. i ask her what she canceled. “lunch with everyone,” she says, handing me my tea. “you looked tired. i thought you might want to come over and just sit.” would you be annoyed or relieved?',
    'my mom just texted “don’t come over after nine anymore.” i’m staring at it trying to figure out what i did when the typing bubble pops up again. “come at eight. you always leave before we find the last thing in june’s journey.” be honest, would you have read that as “don’t come over” too? 😭',
    'we’re halfway through june’s journey and my mom just set my old blue suitcase between us. the one she wouldn’t let me take to college. she goes “check the front pocket.” there’s a passport application with my name on it and an envelope marked “paris.” she’s already pulling up hotel photos on her phone. what would you say if your mom pulled this out?',
    'my mom just posted a picture of me fighting for my life over a missing teapot in june’s journey. in the FAMILY CHAT. i’m typing “delete that” when i see what she wrote. “first sunday she’s stayed till dinner in months.” my sister’s typing too. “save me a seat next week.” okay fine the photo can stay 😭 would you let her leave the photo up?',
    'my grandma is on my couch playing june’s journey with me. she said she came over for the glasses she left here. tell me why she just pulled another pair out of her purse to see the screen. i point at the ones by the door and she goes “well, you sounded tired on the phone.” would you have figured out why she came over?',
    'my childhood drawer is empty and my mom’s waving me over to finish june’s journey. i ask where my stuff is. she nudges a box out from under the coffee table. on top is my spelling test with 3/10 at the top. i turn it over. in my handwriting: “mom only look at the ones i got right.” what’s the most random thing your mom kept?',
    'we’re playing june’s journey and my mom just goes “you know i used to hide the remote, right?” i’m looking at her because this woman used to get ON THE FLOOR and help us look. she pats her apron pocket. “you’d give up after ten minutes and come sit with me.” sneaky or sweet?',
    'my mom just said “you can go now” and we haven’t even finished june’s journey. i reach for my keys and ask if she’s mad. “no, you always have stuff to do.” i tell her i only say that because i think she wants me to leave. she slides the phone back between us. “okay. find the duck.” how many sundays would it take you two to figure that out?',
]
# стена — на стороне без телефона; по высоте — в безопасной рамке 9:16 (y 200–1540)
REGION = {"top": (215, 1090), "bottom": (800, 1530)}
STYLES = ("stroke",)                     # юзер 09.12: «текст лишь белый с чёрной обводкой… без тени даж»
WIDTHS = {"stroke": (760, 730), "shadow": (770, 740), "box": (720, 690), "plates": (720, 690)}   # тень ±10 px — в рамке 140–940
STY = {"stroke": dict(lh=1.2, gap=0.32, padx=0.0, pady=0.12),    # белый + чёрная обводка, без тени
       "shadow": dict(lh=1.2, gap=0.32, padx=0.0, pady=0.35),    # белый + мягкая тень (как 1837); pady — тень
       "box": dict(lh=1.2, gap=0.32, padx=0.75, pady=0.6),       # белый на общей мягкой тёмной плашке
       "plates": dict(lh=1.3, gap=0.24, padx=0.42, pady=0.0)}    # тёмный на белых плашках по строкам (TikTok)
GRADES = {"neutral": "eq=brightness=-0.07",
          "warm": "eq=brightness=-0.06:saturation=1.04,colorbalance=rs=0.035:gs=0.008:bs=-0.04:rm=0.025:bm=-0.025",
          "muted": "eq=brightness=-0.06:contrast=0.96:saturation=0.86"}

# окна Kristie: сцена, клип, начало, конец, центр телефона (доля высоты) — листы с сеткой 09.12 (output/_work/2128/g_*.jpg)
SIDE = {"A": "bottom", "B": "bottom", "C": "top", "D": "top", "E": "top", "E2": "top", "F": "top", "G": "top"}
SCENE_W = {"A": 3.0, "B": 2.0, "C": 2.5, "D": 2.0, "E": 1.5, "E2": 1.0, "F": 1.0, "G": 1.0}
GRAN = [("A", "8157", 0.0, 9.8, .38), ("A", "8159", 0.0, 10.8, .35), ("A", "8160", 0.0, 15.0, .35),
        ("A", "8162", 0.0, 13.5, .40), ("A", "8163", 0.0, 23.8, .38), ("A", "8165", 0.0, 18.2, .38),
        ("A", "8166", 0.0, 9.5, .45), ("A", "8167", 0.0, 26.2, .40), ("A", "8168", 0.0, 10.5, .40),
        ("A", "8161", 0.0, 2.75, .30), ("A", "8164", 0.0, 2.75, .28),                    # джинсовая рубашка, кресло
        ("B", "8192", 0.0, 5.5, .43), ("B", "8193", 4.4, 8.9, .42), ("B", "8194", 0.0, 2.9, .42),
        ("B", "8195", 0.0, 3.4, .52),                  # белая рубашка, кресло: первый кадр — играет, без поворота
        ("C", "8329", 4.0, 22.0, .58), ("C", "8329", 35.0, 45.0, .60), ("C", "8332", 0.0, 12.0, .66),
        ("C", "8337", 7.0, 17.8, .62), ("C", "8338", 0.0, 16.0, .62), ("C", "8338", 20.5, 30.0, .62),  # стол на улице
        ("D", "8342", 0.0, 10.2, .66), ("D", "8343", 0.0, 8.2, .65), ("D", "8344", 2.0, 10.2, .62),
        ("D", "8345", 0.0, 19.8, .62),                                                    # серый плед
        ("E", "8356", 0.0, 27.0, .64), ("E", "8358", 0.0, 16.0, .65),                     # синяя кофта, бельё
("E", "8357", 0.0, 9.0, .60),
        ("E2", "8350", 0.0, 28.5, .62), ("F", "8355", 0.0, 33.0, .65), ("G", "8352", 0.0, 35.0, .66)]
# второй кадр в сцене B кончается на повороте к камере с улыбкой: клип → секунда, когда она ещё смотрит в камеру
SMILE = {"8193": 4.1, "8194": 5.7, "8195": 7.3}
# кадр игры — снятый телефон с June's Journey у Kristie: клип, окно, центр телефона, полувысота, сцена (None — к любой)
GAME = [("8175", 0.0, 6.0, .78, .15, None), ("8176", 0.0, 2.7, .70, .19, None), ("8179", 0.0, 2.6, .80, .12, None),
        ("8191", 0.5, 4.0, .73, .11, None), ("8180", 0.0, 2.9, .50, .07, None),      # лежит: свеча, базилик, очки
        # (8191 после 4 с камера поднимается: телефон в середине кадра — под текст, не берём)
        ("8346", 0.0, 8.4, .50, .20, None), ("8347", 0.0, 10.4, .46, .16, None),      # в руках
        ("8348", 0.0, 23.2, .45, .16, None), ("8351", 0.0, 21.8, .40, .14, None),     # на пледе
        ("8161", 2.9, 4.9, .36, .08, "A"), ("8164", 2.9, 4.93, .33, .08, "A"),        # из-за плеча, джинсовые рукава
        ("8337", 29.3, 34.0, .53, .10, "C")]                                          # стол на улице сверху
GZ = (1.15, 1.28)          # зум кадра игры; с наездом ×1.05 ≤ 1.35 (правило зума)
PUSH = 0.05


def clip(n: str) -> Path:
    return SRC / f"broll_IMG_{n}_Kristie_Prince_Hale.mp4"


@functools.lru_cache(maxsize=None)
def dur(p: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


AFX = f"atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.4,afade=t=out:st={DUR - 0.8}:d=0.8"


@functools.lru_cache(maxsize=None)
def loud(mus: str, mss: float) -> str:
    """Громкость в два прохода: однопроходный loudnorm на 7 с даёт −11…−16 LUFS (тест 09.12: −11.2 > −12)."""
    import json
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{mss:.1f}", "-i", mus, "-af",
                        f"{AFX},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def blocks(k: int) -> list[str]:
    """Логичные переносы: каждое предложение — с новой строки; реплику в кавычках целиком («“okay. find the duck.”»)."""
    s = T[k]
    parts, start = [], 0
    for m in re.finditer(r"(?:(?<=[.?!😭])|(?<=[.?!]”))\s+(?=[a-z“A-Z])", s):
        if s.count("“", 0, m.start()) > s.count("”", 0, m.start()):
            continue                                     # внутри реплики — не рвём
        parts.append(s[start:m.start()])
        start = m.end()
    parts.append(s[start:])
    out = []
    for p in parts:                                      # реплика-обрывок вроде «i hadn’t.» — к предыдущей строке
        if out and len(p.split()) <= 2:
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def _greedy(text: str, px: int, width: int) -> tuple:
    font = R._load_font(px)
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and A._line_width_mixed(c, font, px, 0) > width:
            out.append(cur)
            cur = w
        else:
            cur = c
    return tuple(out + [cur])


@functools.lru_cache(maxsize=None)
def wrap(text: str, px: int, width: int) -> tuple:
    """Ровные строки без «висящего» слова: самая узкая ширина с тем же числом строк."""
    base = _greedy(text, px, width)
    lo, hi = width // 2, width
    while hi - lo > 8:
        mid = (lo + hi) // 2
        if len(_greedy(text, px, mid)) == len(base):
            hi = mid
        else:
            lo = mid
    return _greedy(text, px, hi)


@functools.lru_cache(maxsize=None)
def layout(k: int, side: str, width: int, style: str = "shadow") -> tuple:
    st = STY[style]
    y0, y1 = REGION[side]
    for px in range(60, 33, -2):
        lh, gap, pady = int(px * st["lh"]), int(px * st["gap"]), int(px * st["pady"])
        bl = [wrap(b, px, width) for b in blocks(k)]
        h = sum(len(b) * lh for b in bl) + gap * (len(bl) - 1)
        if h + 2 * pady <= y1 - y0:
            break
    y = (y1 - pady - h) if side == "bottom" else (y0 + pady)   # снизу — прижата к низу рамки: телефону больше места
    rows = []
    for b in bl:
        for ln in b:
            rows.append((y, ln))
            y += lh
        y += gap
    top, bot = rows[0][0] - pady, rows[-1][0] + lh + pady
    return px, lh, tuple(rows), (top, bot)


def wall_frac(k: int, side: str, width: int, style: str) -> tuple[float, float]:
    _, _, _, (top, bot) = layout(k, side, width, style)
    return top / H, bot / H


def wall_png(k: int, side: str, width: int, style: str = "shadow") -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"t{k}_{side}_{width}_{style}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    px, lh, rows, (top, bot) = layout(k, side, width, style)
    st = STY[style]
    font = R._load_font(px)
    asc, desc = font.getmetrics()
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    widths = [A._line_width_mixed(ln, font, px, 0) for _, ln in rows]
    if style == "stroke":
        sw = max(3, round(px * 0.085))
        e_px = A._emoji_px(px)
        for (y, ln), lw in zip(rows, widths):
            cx, base = (W - lw) / 2, y + (lh - asc - desc) / 2 + asc
            for kind, chunk in A._tokenize_runs(ln):
                if not chunk:
                    continue
                if kind == "emoji":
                    em = A._apple_emoji_rgba(chunk, e_px)
                    if em is not None:
                        txt.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
                else:
                    d.text((cx, base), chunk, font=font, anchor="ls", fill=(255, 255, 255, 255),
                           stroke_width=sw, stroke_fill=(0, 0, 0, 255))
                cx += A._chunk_width(chunk, kind, font, px, 0)
        img = txt
    elif style == "plates":
        under = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        du = ImageDraw.Draw(under)
        padx, rad = int(px * st["padx"]), int(px * 0.32)
        for (y, _), lw in zip(rows, widths):
            x0 = int((W - lw) / 2)
            du.rounded_rectangle([x0 - padx, y - 1, x0 + lw + padx, y + lh + 1], radius=rad, fill=(255, 255, 255, 240))
        for (y, ln), lw in zip(rows, widths):
            d.text((int((W - lw) / 2), y + (lh - asc - desc) / 2 + asc), ln, font=font, anchor="ls",
                   fill=(22, 22, 22, 255))
        img = Image.alpha_composite(under, txt)
    else:
        for (y, ln), lw in zip(rows, widths):
            A._draw_line_mixed(txt, d, int((W - lw) / 2), y, ln, font, px, 0)
        if style == "box":
            under = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bw = int(max(widths)) + 2 * int(px * st["padx"])
            x0 = (W - bw) // 2
            ImageDraw.Draw(under).rounded_rectangle([x0, top, x0 + bw, bot], radius=int(px * 0.9), fill=(0, 0, 0, 108))
            under = under.filter(ImageFilter.GaussianBlur(2))
            img = Image.alpha_composite(under, add_shadow(txt, blur=5, opacity=0.45, offset=(0, 2), grow=2, pad=0))
        else:
            img = add_shadow(txt, blur=7, opacity=0.8, offset=(0, 3), grow=3, pad=0)
    if bad := check_overlay(img):
        raise SystemExit(f"2453 текст {k} ({side}, {style}) вне безопасной зоны: {bad}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


def order_rows() -> list[tuple[str, int]]:
    rows = [(p, n) for p, c in COUNTS.items() for n in range(c)]
    return sorted(rows, key=lambda r: ((r[1] + 0.5) / COUNTS[r[0]], r[0]))


def place(py: float, half: float, side: str, wall: tuple, zlo: float, zhi: float, rng) -> tuple:
    """Зум кадра и сдвиг кропа по высоте, чтобы телефон (центр ± half) ушёл со стены текста.
    → (z, yoff, ok, где центр телефона в кадре); ok=False — не вышло (крупный телефон в руках): берём zhi."""
    top, bot = wall
    zs = [rng.uniform(zlo, min(zhi, zlo + 0.05))] + [zlo + 0.05 + (zhi - zlo - 0.05) * i / 5 for i in range(1, 6)]
    res = None
    for z in zs:
        pc = py * z - (z - 1) / 2                         # центр телефона при кропе по центру
        lo, hi = 1 - z * (1 - py), py * z                 # куда его можно увести сдвигом кропа 0..H(z-1)
        if side == "bottom":
            want = top - half * z - 0.02
            pos = min(pc, want)
            ok = pos >= lo
        else:
            want = bot + half * z + 0.02
            pos = max(pc, want)
            ok = pos <= hi
        pos = min(max(pos, lo), hi)
        yoff = min(max(int(round((py * z - pos) * H)), 0), int(H * (z - 1))) // 2 * 2
        res = (round(z, 3), yoff, ok, round(pos, 3))
        if ok:
            return res
    return res


def plan(seed: int = 2453) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    rows = []

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.5)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(T)
        style = STYLES[(j // len(T)) % len(STYLES)]
        width = rng.choice(WIDTHS[style])
        seg = SEGS[rng.random() < 0.5]
        # сцена: по очереди, но только та, где кадр игры встаёт мимо стены текста (экран игры текстом не закрываем)
        for sc in sorted(SCENE_W, key=lambda c: use.get("sc" + c, 0) / SCENE_W[c] + rng.random() * 0.8):
            side = SIDE[sc]
            wall = wall_frac(k, side, width, style)
            gc = [g for g in GAME if g[5] in (None, sc) and g[2] - g[1] >= seg[1] - 0.05]
            fits = {g[0]: place(g[3], g[4], side, wall, GZ[0], GZ[1], rng) for g in gc}
            good = [g for g in gc if fits[g[0]][2]]
            if good:
                break
        assert good, f"нет кадра игры мимо текста {k}"
        use["sc" + sc] = use.get("sc" + sc, 0) + 1
        wins = [w for w in GRAN if w[0] == sc]
        other = len({w[1] for w in wins}) > 1 and (sc == "B" or rng.random() < 0.65)
        if other:                                          # второй кадр — та же сцена с другого ракурса
            w1 = least([w for w in wins if w[3] - w[2] >= seg[0] + 0.2], lambda w: w[1])
            c3 = [w for w in wins if w[1] != w1[1] and w[3] - w[2] >= seg[2] + 0.2]
            if sc == "B":                                  # белая рубашка: кончаем поворотом к камере с улыбкой
                c3 = [w for w in c3 if w[1] in SMILE]
            w3 = least(c3, lambda w: w[1] + "_3")
            t1 = round(rng.uniform(w1[2], w1[3] - seg[0] - 0.2), 2)
            if w3[1] in SMILE:
                t3 = round(SMILE[w3[1]] - seg[2] - rng.uniform(0.0, 0.3), 2)
            else:
                t3 = round(rng.uniform(w3[2], w3[3] - seg[2] - 0.2), 2)
        else:                                              # тот же клип идёт дальше: время в нём прошло
            w1 = least([w for w in wins if w[3] - w[2] >= DUR + 0.3], lambda w: w[1])
            w3 = w1
            t1 = round(rng.uniform(w1[2], w1[3] - DUR - 0.2), 2)
            t3 = round(t1 + seg[0] + seg[1], 2)
        z1, y1, _, _ = place(w1[4], 0.05, side, wall, 1.0, 1.25, rng)
        z3, y3 = (z1, y1) if w3 is w1 else place(w3[4], 0.05, side, wall, 1.0, 1.25, rng)[:2]
        if sc in ("A", "C") and rng.random() < 0.5:        # свой кадр игры той же сцены (рукава той же одежды)
            good = [g for g in good if g[5] == sc] or good
        gm = least(good or gc, lambda g: "g" + g[0])
        gz, gy, _, gpos = fits[gm[0]]
        game = dict(clip=clip(gm[0]).name, t=round(rng.uniform(gm[1], max(gm[1], gm[2] - seg[1] - 0.05)), 2),
                    z=gz, yoff=gy, pos=gpos, push=rng.random() < 0.6)
        assert max(z1, z3) <= 1.35 and gz * (1 + PUSH) <= 1.35, "зум > 1.35"
        rows.append(dict(plat=plat, n=n, k=k, style=style, width=width, side=side, scene=sc, seg=seg,
                         g1=dict(clip=clip(w1[1]).name, t=t1, z=z1, yoff=y1),
                         g3=dict(clip=clip(w3[1]).name, t=t3, z=z3, yoff=y3), game=game,
                         grade=rng.choice(list(GRADES)), track=j % len(M.TRACKS),
                         mss=round(rng.uniform(3.0, 40.0), 1), mirror=rng.random() < 0.3))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"2453_junes_journey_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


GPU_DEC = os.environ.get("FARM_2453_GPU") == "1"   # 18.12: под нагрузкой cuvid давал зелёный мусор (1812) → по умолчанию процессор;
# было:   # 09.12: процессор 100 %, видеокарта 20 % → распаковка+кроп+масштаб в cuvid


def checks(path: Path) -> tuple[list[int], int]:
    """Одна распаковка готового (54×96): брак кадров + «кислотно-зелёные» точки в худшем кадре (мусор декодера)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-vf", "scale=54:96", "-fps_mode",
                          "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    a = fr.astype(np.int16)
    g = (a[..., 1] > a[..., 0] + 50) & (a[..., 1] > a[..., 2] + 50)
    c = g.reshape(len(a), -1).sum(1)
    # мусор декодера — вспышка на 1–3 кадра; зелёный предмет в кадре (растение в сцене E2) держится — это не брак
    # склейка на кадр с растением — зелёное держится с одной стороны; мусор — выше ОБЕИХ сторон
    def side(x):
        return float(np.median(x)) if len(x) else 0.0
    med = np.array([max(side(c[max(0, i - 6):max(0, i - 2)]), side(c[i + 3:i + 7])) for i in range(len(c))])
    return G.bad_frames_arr(fr), int((c - med).max())


def render(v: dict, dest: Path) -> None:
    a, g, b = (int(round(x * FPS)) for x in v["seg"])
    grade = GRADES[v["grade"]]
    flip = ",hflip" if v["mirror"] else ""             # зеркалим только бабушку; игру — никогда (надписи в игре)

    def chain(i: int, sg: dict, nfr: int, mirror: str, push: float | None = None) -> str:
        zw, zh = int(W * sg["z"]) // 2 * 2, int(H * sg["z"]) // 2 * 2
        if GPU_DEC:                                        # кроп+масштаб уже сделал распаковщик видеокарты (gin)
            c = f"[{i}:v]fps={FPS},setsar=1{mirror}"
        else:
            c = (f"[{i}:v]fps={FPS},scale={zw}:{zh}:force_original_aspect_ratio=increase,"
                 f"crop={W}:{H}:(iw-{W})/2:{sg['yoff']},setsar=1{mirror}")
        if push is not None:                               # лёгкий наезд к телефону: точка телефона стоит на месте
            c += (f",scale={int(W * 1.25)}:{int(H * 1.25)},zoompan=z='1+{PUSH}*on/{nfr}':d=1:"
                  f"x='iw/2-(iw/zoom/2)':y='{push:.3f}*ih*(1-1/zoom)':s={W}x{H}:fps={FPS}")
        return (c + f",{grade},tpad=stop_mode=clone:stop_duration=0.5,format=yuv420p,trim=end_frame={nfr},"
                f"setpts=PTS-STARTPTS[s{i}];")

    gm = v["game"]

    def gin(sg: dict, t: float, d: float) -> list:
        """Вход куска: распаковка на видеокарте сразу с кропом окна зума и масштабом в 1080×1920 (кадры — в обычную память)."""
        src = SRC / sg["clip"]
        if not GPU_DEC:
            return ["-ss", f"{t:.2f}", "-t", f"{d:.2f}", "-i", str(src)]
        z = sg["z"]
        cw, ch = W / z, H / z
        crop = (int(round((W * z - W) / 2 / z)), int(round(sg["yoff"] / z)), int(round(cw)), int(round(ch)))
        return ["-ss", f"{t:.2f}", "-t", f"{d:.2f}", *G.gpu_input(src, crop=crop, resize=(W, H))]

    ins = (gin(v["g1"], v["g1"]["t"], v["seg"][0] + 0.4) + gin(gm, gm["t"], v["seg"][1] + 0.4)
           + gin(v["g3"], v["g3"]["t"], v["seg"][2] + 0.4))
    fc = (chain(0, v["g1"], a, flip) + chain(1, gm, g, "", gm["pos"] if gm["push"] else None)
          + chain(2, v["g3"], b, flip) + "[s0][s1][s2]concat=n=3:v=1:a=0[bg];")
    png, x, y = wall_png(v["k"], v["side"], v["width"], v["style"])
    ins += ["-i", str(png)]
    fc += f"[bg][3:v]overlay={x}:{y}[v];"
    mus = M.TRACKS[v["track"]]
    mss = min(v["mss"], max(0.0, dur(mus) - DUR - 1))
    ins += ["-ss", f"{mss:.1f}", "-i", mus]
    fc += f"[4:a]{AFX},{loud(mus, round(mss, 1))},aresample=44100[a]"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(3):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "128k", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True)
        err = r.stderr[-300:]
        if r.returncode == 0 and nframes(tmp) == NF:
            bad, gp = checks(tmp)
            if not bad and gp <= 400:          # мусор декодера — тысячи точек; зелень сцены — до ~100
                tmp.replace(dest)
                return
            err = f"плохие кадры {bad[:5]} / зелёные точки {gp}"
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick, used_sc, used_g = [], {}, set()
    for k in range(len(T)):                                # все 8 текстов; сцены и кадры игры — разные
        cand = [v for v in rows if v["k"] == k]
        v = min(cand, key=lambda v: (used_sc.get(v["scene"], 0), v["game"]["clip"] in used_g, v["n"]))
        pick.append(v)
        used_sc[v["scene"]] = used_sc.get(v["scene"], 0) + 1
        used_g.add(v["game"]["clip"])
    out = WORK / "test_v1"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"2453_t{i + 1}_{v['plat'].lower()}_{v['scene']}_{v['grade']}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in (1.0, v["seg"][0] + 1.0, 6.2):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 6) * 240}_{(i // 6) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["g1"]["clip"][10:14], v["g1"]["t"], "→", v["game"]["clip"][10:14], v["game"]["z"],
              "push" if v["game"]["push"] else "", "→", v["g3"]["clip"][10:14], v["g3"]["t"], v["seg"], v["mirror"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2453_jj_granny.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2453 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
