#!/usr/bin/env python3
"""1762 Kolibri (Idle Bank Tycoon) — «дублируем уникальные несхожие» ролик YouTube L_MsIZUayMc (23.11).

Исходник — наш же ролик Колибри 3 (build_kolibri3.py): хук «I CAN'T EVEN AFFORD A PARKING SPOT IRL BUT I'M OUT
HERE OWNING ENTIRE CITIES 😭» на белой TikTok-плашке, полоса игры ×4 с растущим зелёным счётчиком, финал «новый
банк» (NEW BANK UNLOCKED!), снизу стример с зелёного фона (Speed «думает» под звук «hello chat gpt, how to be rich» →
реакция на скачке: xQc sheesh / Speed LET'S GO / Speed+Kai / шок + мем). Тот же текст и та же история, но каждый
ролик — другой: другие куски игры (начало, разгон, суммы), своё кадрирование финала, своя высота/место полосы и
плашки, свой стример на скачке, отражение стримера, своя громкость/место фоновой игры, своя длина.

Уникальность — по готовому файлу (как check_uniq_allframes: полоса 450–930, dHash 16×16 + зеркало, порог 40 бит):
ролик принимается, если с каждым принятым (и с 300 прошлыми роликами Колибри 3 + сам реф) у него ≤ 2 общих кадров.
Замок общего банка acc/.bank.lock (O_EXCL) — ПК и ноутбук вместе. Каждый ролик: bad_frames + покадровая сверка полосы
игры с исходником (тот же фильтр на маленьком размере). Похож/брак → новый план (другое зерно) и пересборка.

  python build_1762_kolibri.py --test 6
  python build_1762_kolibri.py --tt 500 --yt 500 --jobs 3
  python farm_jobs.py run --hosts ttshop --copies 2 build_1762_kolibri.py --tt 500 --yt 500 --jobs 1
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import numpy as np

os.environ.setdefault("UF_HWDEC", "0")                   # ночью видеопамять занята другими партиями — распаковка процессором
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.gpu_ffmpeg as GF  # noqa: E402,F401  (на ноутбуке ставит перевод h264_nvenc → Quick Sync)
import build_kolibri3 as K3  # noqa: E402
from build_kolibri3 import K, DB, G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core.safe_zones import check_box  # noqa: E402
from core.uniq_fast import real_hash  # noqa: E402

ID, NAME = "1762", "kolibri"
W, H, FPS = 1080, 1920, 30
TEXT = K3.TEXTS[7]                                        # «I CAN'T EVEN AFFORD / A PARKING SPOT IRL / …» — как в рефе
FINAL = "new_bank"
WORK = ROOT / "output" / "_work" / "1762"
ACC = WORK / "acc"
OLD = WORK / "old_k3.npz"
STRIP = (450, 930)
THR = 40
ZMAX = 1.35                                               # предел зума любого куска (правило юзера, 1761/1762)
PAIR_MAX = int(os.environ.get("K1762_PAIR_MAX", "3"))     # 3 кадра ≈ 1 % ролика (стандарт юзера «0–1 %»)
SPEED = K3.SPEED
# сценарии стримера: (разгон, скачок, звук разгона, звук скачка) — реф: Speed думает → xQc sheesh; веса — доля в партии
SCRIPTS = [(("speed_think", "xqc_sheesh", "gpt", "own"), 3.0), (("speed_think", "speed_letsgo", "gpt", "own"), 2.0),
           (("speed_think", "speed_kai", "gpt", "own"), 2.0), (("speed_think", "speed_shock", "gpt", "meme"), 2.0),
           (("speed_think", "shocked_guy", "gpt", "meme"), 1.0)]


def out_dir(tag: str) -> Path:
    return ROOT / "output" / f"{ID}_{NAME}_{tag.upper()}_500"


def out_name(tag: str, n: int) -> str:
    return f"{ID}_{NAME}_{tag}_{n:03d}_{ID}.mp4"


# ------------------------------------------------------------------ план
_LIB: dict = {}


def _lib():
    if not _LIB:
        lib = json.loads((K.D / "lib7.json").read_text(encoding="utf-8"))
        ok = G.load_ok()
        gpool = json.loads((ROOT / "downloads" / "calibri2" / "game_pool.json").read_text(encoding="utf-8"))
        pool = {f: sorted([dict(q, kind="money") for q in lib["money"][f]] + [dict(q, kind="world") for q in lib["world"][f]]
                          + [dict(t=g["start"], cx=.5, cy=.5, score=0, kind="pool") for g in gpool if g["file"] == f],
                          key=lambda q: q["t"]) for f in (K.B03, K.B06, K.B11)}
        hooks = [h for h in lib["money"][K.B03] if 40 <= h["t"] <= 300 and h.get("score", 0) >= 3]
        # куски исходников, что уже стоят в 300 прошлых роликах Колибри 3 (планы output/_work/kolibri3) — не берём
        old: dict = {}
        k3 = ROOT / "output" / "_work" / "kolibri3"
        for f in ("plan_tt.json", "plan_yt.json", "plan_tt_v1.json", "plan_yt_v1.json", "plan_tt_v2.json", "plan_yt_v2.json"):
            if (k3 / f).exists():
                for row in json.loads((k3 / f).read_text(encoding="utf-8")):
                    for pc in row["pieces"]:
                        if not pc.get("final"):
                            old.setdefault(pc["file"], []).append((pc["start"] - 0.3, pc["start"] + pc["src"] + 0.3))
        _LIB.update(ok=ok, pool=pool, hooks=hooks, old=old)
    return _LIB


_USED: dict = {"t": 0.0, "d": {}}


def used_crops() -> dict:
    """Кадрирования принятых роликов (WORK/plans, обе машины): файл → [(t0, t1, z, cx, cy, cx1, cy1)], кэш 60 с."""
    if time.time() - _USED["t"] > 60:
        d: dict = {}
        for f in (WORK / "plans").glob("1762_kolibri_*_1762.json"):
            if f.stem.split("_")[3].startswith("9"):
                continue                                  # тестовые 9xx
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for pc in r["pieces"]:
                d.setdefault(pc["file"], []).append((pc["start"], pc["start"] + pc["src"], pc["z"], pc["cx"], pc["cy"],
                                                     pc.get("cx1", pc["cx"]), pc.get("cy1", pc["cy"])))
        k3 = ROOT / "output" / "_work" / "kolibri3"                # и 300 прошлых роликов Колибри 3 (неподвижные кадрирования)
        for fn in ("plan_tt.json", "plan_yt.json"):
            if (k3 / fn).exists():
                for r in json.loads((k3 / fn).read_text(encoding="utf-8")):
                    for pc in r["pieces"]:
                        d.setdefault(pc["file"], []).append((pc["start"], pc["start"] + pc["src"], pc["z"], pc["cx"], pc["cy"],
                                                             pc["cx"], pc["cy"]))
        _USED.update(t=time.time(), d=d)
    return _USED["d"]


def crop_dist(a: tuple, b: tuple) -> float:
    """Насколько различимы два кадрирования одних кадров (в «шагах» отпечатка): сдвиг центра в пикселях полосы
    (клетка отпечатка ~64×30) и зум (0,06 ≈ шаг). Путь камеры — минимум по началу/середине/концу."""
    za, ca0, ya0, ca1, ya1 = a
    zb, cb0, yb0, cb1, yb1 = b
    zm = (za + zb) / 2
    ds = []
    for t in (0.0, 0.5, 1.0):
        xa, xb = ca0 + (ca1 - ca0) * t, cb0 + (cb1 - cb0) * t
        ya, yb = ya0 + (ya1 - ya0) * t, yb0 + (yb1 - yb0) * t
        ds.append(math.hypot(abs(xa - xb) * W * zm / 55, abs(ya - yb) * H * zm / 45, abs(math.log(za / zb)) / 0.06))
    return min(ds)


def pick_crop(rng, f: str, t0: float, t1: float, gen, k: int = 14) -> tuple:
    """k вариантов кадрирования → тот, что дальше всех от уже принятых на тех же кадрах исходника."""
    used = [u for u in used_crops().get(f, ()) if u[0] < t1 and t0 < u[1]]
    best, bd = None, -1.0
    for _ in range(k if used else 1):
        c = gen()
        dmin = min((crop_dist(c, u[2:]) for u in used), default=99.0)
        if dmin > bd:
            best, bd = c, dmin
    return best


def plan(tag: str, n: int, att: int) -> dict:
    """План ролика n (зерно зависит от попытки: похож/брак → другой план)."""
    L = _lib()
    ok, pool = L["ok"], L["pool"]
    rng = random.Random(f"1762-{tag}-{n}-{att}")
    # чистые куски игры у прошлых 300 роликов почти все заняты (свободно 5–100 стартов) — те же кадры берём, но
    # кадрирование сдвинуто от их (≥ 0,035 ширины: сдвиг 0,02 ширины = 100+ бит; зум ±0,05 — < 45 бит)
    clean = lambda f, s, ln: G.is_clean(ok, f, s - 0.05, s + ln + 0.1)                     # noqa: E731
    fin = K3.FINALS[FINAL]
    # финал: те же два куска (окно наград → карта, замок ломается), но своё кадрирование и чуть свой вход
    d0 = rng.uniform(0.0, 0.25)
# ЗУМ ≤ 1,35 ВЕЗДЕ (юзер на 1761, тот же клиент: «1.75 слишком сильный же зум», видео ≤ 1,3, 1,4 — исключение);
    # разнообразие — положением окна по x/y, временем, стримером, раскладкой, плашкой, надписями, монетами
    # окно наград (тёмная плашка, неподвижная) у всех роликов одинаковое — даёт 36 общих кадров; берём его не всегда
    with_dialog = False                                       # замер ёмкости 23.11: окно наград даёт 17–36 общих кадров даже с проездом
    fps_pieces = []
    for j, (f, s, e, sp, _z, cx, cy) in enumerate(fin["pieces"]):
        if j == 0 and not with_dialog:
            continue
        # карта: первые ~0,4 с неподвижны (у всех роликов одинаковые кадры) — входим ближе к замку (852,0–852,25)
        s2 = (852.0 + d0) if j == 1 else s + rng.uniform(0.0, 0.15)
        e2 = e - (rng.uniform(0.2, 0.85) if j == 1 else 0.0)          # карта: конец раньше (после скачка ≥ 1,45 с; 24.11 —
                                                                      # финал в 3/4 отказов, меньше его кадров — реже совпадения)
        # финал у всех роликов из одних кадров → камера по нему ПЛЫВЁТ своим путём, подальше от путей принятых роликов
        def gen_fin(cy=cy):
            z = rng.uniform(1.06, ZMAX)
            xr = .45 * (1 - 1 / z)
            cx0, cx1 = rng.uniform(.5 - xr, .5 + xr), rng.uniform(.5 - xr, .5 + xr)
            if abs(cx1 - cx0) < .6 * xr:
                cx1 = .5 + xr if cx0 < .5 else .5 - xr
            return (z, cx0, cy + rng.uniform(-.1, .1), cx1, cy + rng.uniform(-.1, .1))
        z, cx0, cy0, cx1, cy1 = pick_crop(rng, f, s2, e2, gen_fin, k=48)
        fps_pieces.append(dict(file=f, start=round(s2, 3), src=round(e2 - s2, 3), dur=round((e2 - s2) / sp * FPS) / FPS, speed=sp,
                               z=round(z, 3), cx=round(cx0, 3), cx1=round(cx1, 3),
                               cy=round(cy0, 3), cy1=round(cy1, 3), final=1))
    hk, hs = fin["hit"]
    hk = hk if with_dialog else hk - 1
    hit_off = sum(p["dur"] for p in fps_pieces[:hk]) + (hs - fps_pieces[hk]["start"]) / fps_pieces[hk]["speed"]
    fin_len = sum(p["dur"] for p in fps_pieces)
    script = rng.choices([s for s, _ in SCRIPTS], weights=[w for _, w in SCRIPTS])[0]
    for _ in range(400):
        total = round((rng.uniform(10.0, 10.8) if tag == "tt" else rng.uniform(12.0, 12.6)) * FPS) / FPS
        build = total - fin_len
        hook_len = round(rng.uniform(0.8, 1.2) * FPS) / FPS
        if rng.random() < 0.5:                                # место с деньгами из lib7 (11 мест)…
            hook = rng.choice(L["hooks"])
            hook_st = hook["t"] + rng.uniform(-0.3, 0.9)
        else:                                                 # …или любое чистое окно начала банка 3 (суммы ещё маленькие)
            ivs = [(a, min(b, 300.0)) for a, b in ok.get(K.B03, []) if min(b, 300.0) - a > hook_len * SPEED + 0.5]
            if not ivs:
                continue
            a, b = rng.choice(ivs)
            hook_st = rng.uniform(a, b - hook_len * SPEED - 0.2)
            hook = dict(t=hook_st, cx=.5, cy=.5)
        if not clean(K.B03, hook_st, hook_len * SPEED):
            continue
        durs: list[float] = []
        while build - hook_len - sum(durs) >= 0.5:
            durs.append(round(min(rng.uniform(.45, .9), build - hook_len - sum(durs)) * FPS) / FPS)
        if build - hook_len - sum(durs) > 1e-6:
            durs[-1] = round((durs[-1] + build - hook_len - sum(durs)) * FPS) / FPS
        prog = K3.PROGRESSION[FINAL]
        per = [len(durs) // len(prog) + (1 if j < len(durs) % len(prog) else 0) for j in range(len(prog))]
        seq, dj, okp = [], 0, True
        for (f, lo, hi), k in zip(prog, per):
            lo2 = max(lo, hook_st + 8) if f == K.B03 else lo
            cand = [q for q in pool[f] if lo2 <= q["t"] <= hi]
            ivs = [(max(a, lo2), min(b, hi)) for a, b in ok.get(f, []) if min(b, hi) - max(a, lo2) > 2.5]
            for _r in range(len(cand) * 2):                    # случайные окна внутри чистых интервалов
                if ivs:
                    a, b = rng.choice(ivs)
                    cand.append(dict(t=rng.uniform(a, b - 2.2), cx=.5, cy=.5, score=0, kind="world"))
            rng.shuffle(cand)
            pick = []
            for q in cand:
                if len(pick) == k:
                    break
                src = max(durs[dj:dj + k]) * SPEED
                st = None
                for _t in range(6):
                    off = rng.uniform(-0.4, 1.6)
                    if clean(f, q["t"] + off, src):
                        st = q["t"] + off
                        break
                if st is None or any(abs(st - p[1]) < 2.5 for p in pick):
                    continue
                pick.append((q, st))
            if len(pick) < k:
                okp = False
                break
            pick.sort(key=lambda z: z[1])
            for q, st in pick:
                seq.append((f, q, st, durs[dj]))
                dj += 1
        if okp:
            break
    else:
        raise RuntimeError(f"{tag} {n}: не собрать чистую игру")
    def drift(pc: dict) -> dict:                            # лёгкий проезд камеры в каждом куске (у прошлых — неподвижно)
        pc["cx1"] = round(min(max(pc["cx"] + rng.uniform(-.07, .07), .2), .8), 3)
        pc["cy1"] = round(min(max(pc["cy"] + rng.uniform(-.05, .05), .2), .8), 3)
        return pc
    sgn = lambda: rng.choice((-1, 1))                                                       # noqa: E731
    def with_drift(z, cx, cy):
        return (z, cx, cy, min(max(cx + rng.uniform(-.07, .07), .2), .8), min(max(cy + rng.uniform(-.05, .05), .2), .8))

    def gen_hook():
        return with_drift(rng.uniform(1.1, ZMAX), min(max(hook["cx"], .3), .7) + sgn() * rng.uniform(.02, .1),
                          min(max(hook["cy"] + rng.uniform(-.06, .06), .3), .7))

    def gen_mid(q):
        if q["kind"] == "money" and rng.random() < 0.55:          # наезд на сумму (у прошлых — 1,3–1,5 точно на сумму)
            return with_drift(rng.uniform(1.15, ZMAX), min(max(q["cx"], .3), .7) + sgn() * rng.uniform(.02, .09),
                              min(max(q["cy"], .3), .7) + rng.uniform(-.05, .05))
        z = rng.uniform(1.08, ZMAX)                               # общий план (у прошлых — 1,0–1,12 по центру)
        xr = .45 * (1 - 1 / z)
        return with_drift(z, .5 + sgn() * rng.uniform(min(.04, xr * .8), xr),
                          min(max(q.get("cy", .5) + rng.uniform(-.08, .08), .35), .65))

    def piece(f, st, d, c):
        z, cx, cy, cx1, cy1 = c
        return dict(file=f, start=round(st, 3), src=round(d * SPEED, 3), dur=d, speed=SPEED, z=round(z, 3),
                    cx=round(cx, 3), cy=round(cy, 3), cx1=round(cx1, 3), cy1=round(cy1, 3))
    pieces = [piece(K.B03, hook_st, hook_len, pick_crop(rng, K.B03, hook_st, hook_st + hook_len * SPEED, gen_hook))]
    for j, (f, q, st, d) in enumerate(seq):
        pieces.append(piece(f, st, d, pick_crop(rng, f, st, st + d * SPEED, lambda q=q: gen_mid(q))))
    pieces += fps_pieces
    t_hit = round((sum(p["dur"] for p in pieces) - fin_len + hit_off) * FPS) / FPS
    c0 = rng.uniform(1200, 9800)
    span = {K.B03: (6.2, 8.15), K.B06: (13.3, 15.2), K.B11: (21.0, 26.3)}
    knots = [(0.0, math.log10(c0)), (pieces[0]["dur"], rng.uniform(5.8, 6.4))]
    t = pieces[0]["dur"]
    blocks: dict = {}
    for pc in pieces[1:len(pieces) - len(fps_pieces)]:
        blocks.setdefault(pc["file"], [t, t])
        t += pc["dur"]
        blocks[pc["file"]][1] = t
    for f, (ta, tb) in blocks.items():
        lo_, hi_ = span[f]
        knots += [(ta + 0.25, max(knots[-1][1], lo_)), (tb, max(lo_ + 0.3, hi_ - rng.uniform(0, .3)))]
    knots += [(t_hit, knots[-1][1] + 0.3)]
    # раскладка ролика: полоса, плашка, стример
    # замер 23.11: полоса низко (by 640–690) — 0 похожих кадров, высоко (470–520) — 4 на ролик; стримеру внизу ≥ 650 px
    by = rng.randint(585, 700)
    bh = rng.choice([b_ for b_ in (540, 560, 580, 600, 620, 640) if by + b_ <= 1270])
    fit_px = [px for px, hh_ in PLATE_H.items() if hh_ <= by - 228] or [44]
    lay = dict(by=by, bh=bh, plate_px=rng.choice(fit_px[-4:]), plate_f=round(rng.uniform(0.0, 1.0), 3),
               plate_style=rng.choices([0, 1, 2], weights=[4, 3, 3])[0],
               r_mirror=int(rng.random() < 0.5), r_scale=round(rng.uniform(0.9, min(1.08, (H - by - bh) / 670)), 3),
               r_dx=rng.randint(-60, 60),
               bg_mirror=int(rng.random() < 0.5), bg_bri=round(rng.uniform(-0.08, 0.0), 3),
               cnt_px=rng.choice([72, 78, 84, 90, 96]), cnt_dx=rng.randint(-130, 130), lab_px=rng.choice([80, 88, 96, 104]), lab_dy=rng.randint(-60, 60),
               lab_col=rng.randrange(len(LAB_COLORS)), lab_rot=round(rng.uniform(-4, 4), 1), lab_dx=rng.randint(-120, 120),
               coins=[dict(e=rng.choice(COIN_EMOJI), x=rng.randint(40, 1000), y=rng.randint(-40, 280), px=rng.randint(80, 140),
                           d=round(rng.uniform(0.0, 0.6), 2), v=rng.randint(30, 150), vx=rng.randint(-70, 70))
                      for _ in range(rng.randint(9, 15))])
    total_s = round(sum(p["dur"] for p in pieces), 3)
    if max(p["z"] for p in pieces) > ZMAX + 1e-6:             # жёсткая проверка правила зума
        raise RuntimeError(f"зум {max(p['z'] for p in pieces)} > {ZMAX}")
    return dict(tag=tag, n=n, att=att, final=FINAL, pieces=pieces, total=total_s, t_hit=t_hit,
                t_fin=round(total_s - fin_len, 3), script=list(script),
                meme=rng.choice(K3.MEME_ORDER), c0=round(c0, 2), cfin=None, knots=[(round(a, 3), round(b, 4)) for a, b in knots],
                gpt_end_pick=rng.random(), bed=(rng.choice([K.B03, K.B06, K.B11]), round(rng.uniform(150, 500), 1)),
                bed_db=round(rng.uniform(-33, -29), 1), lay=lay)


# ------------------------------------------------------------------ плашка хука: три стиля TikTok
def plate_img(text: str, px: int, style: int):
    """0 — белая плашка + чёрный текст (как реф); 1 — тёмная плашка + белый текст; 2 — без плашки, белый текст с
    обводкой и тенью. Геометрия и перенос — как DB.plate (слитые строки, эмодзи Apple)."""
    from PIL import Image, ImageDraw, ImageFilter
    if style == 0:
        return DB.plate(text, px)
    P = DB.P
    A = P.C.B.A
    toks_l = [list(A._tokenize_runs(A.sanitize_overlay_text(P.C.B.R._normalize_text(ln)))) for ln in text.split(chr(10))]
    for q in range(px, 36, -2):
        font, ep = P.C.B.R._load_font(q), int(q * 0.94)
        ws = [sum(ep + q * 0.06 if k == "emoji" else font.getlength(c) for k, c in toks) for toks in toks_l]
        if max(ws) <= 780:
            break
    pad, h, r = int(0.42 * q), P.C.B.R.line_advance_for(q), int(0.26 * q)
    ascent, descent = font.getmetrics()
    pw = int(max(ws)) + 2 * pad
    img = Image.new("RGBA", (pw, h * len(ws)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if style == 1:
        for k, w in enumerate(ws):
            x0 = (pw - w - 2 * pad) / 2
            y1 = (k + 1) * h - 1 + (r if k < len(ws) - 1 else 0)
            d.rounded_rectangle((x0, k * h, x0 + w + 2 * pad - 1, y1), radius=r, fill=(18, 18, 18, 225))
    sw = max(2, int(q * 0.06)) if style == 2 else 0
    txt = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dt = ImageDraw.Draw(txt)
    emo = []
    for k, (toks, w) in enumerate(zip(toks_l, ws)):
        x, base = (pw - w) / 2, k * h + (h - ascent - descent) / 2 + ascent
        for kind, c in toks:
            if kind == "emoji":
                e = A._apple_emoji_rgba(c, ep)
                if e is not None:
                    emo.append((e, (int(x + q * 0.03), int(base - q * 0.36 - ep / 2))))
                x += ep + q * 0.06
            else:
                dt.text((x, base), c, font=font, fill=(255, 255, 255, 255), anchor="ls",
                        stroke_width=sw, stroke_fill=(0, 0, 0, 255))
                x += font.getlength(c)
    if style == 2:                                          # мягкая тень под белым текстом
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh.putalpha(txt.getchannel("A").point(lambda v: int(v * 0.45)).filter(ImageFilter.GaussianBlur(5)))
        img.alpha_composite(sh, (0, 3))
    img.alpha_composite(txt)
    for e, xy in emo:
        img.alpha_composite(e, xy)
    return img, q


# ------------------------------------------------------------------ рендер (как Колибри 3 + раскладка ролика)
_GAIN: dict = {}


def gain(path: Path, ss: float, t: float, target: float) -> float:
    """K3.gain_to с кэшем (звуки разгона/скачка/мемы — одни и те же; фон игры — с шагом 5 с)."""
    key = (str(path), round(ss / 5) * 5 if "IBT_" in str(path) else round(ss, 2), round(t, 1), target)
    if key not in _GAIN:
        _GAIN[key] = K3.gain_to(path, key[1] if "IBT_" in str(path) else ss, t, target)
    return _GAIN[key]


def band_crop(p: dict, bh: int) -> str:
    z, cx, cy = p["z"], p["cx"], p["cy"]
    cw, chh = W / z, bh / z
    if "cx1" in p:                                          # проезд камеры: центр кадрирования плывёт за время куска
        T = max(p["dur"], 1 / FPS)
        xe = f"clip(({cx}+({p['cx1']}-{cx})*t/{T:.4f})*{W}-{cw / 2:.1f},0,{W - cw:.1f})"
        ye = f"clip(({cy}+({p['cy1']}-{cy})*t/{T:.4f})*{H}-{chh / 2:.1f},0,{H - chh:.1f})"
        return f"crop={cw:.0f}:{chh:.0f}:'{xe}':'{ye}'"
    x = min(max(cx * W - cw / 2, 0), W - cw)
    y = min(max(cy * H - chh / 2, 0), H - chh)
    return f"crop={cw:.0f}:{chh:.0f}:{x:.0f}:{y:.0f}"


COIN_EMOJI = ["💰", "💸", "💵", "🪙", "🤑", "✨"]
PLATE_H = {44: 212, 46: 220, 48: 228, 50: 240, 52: 248, 54: 260, 56: 268}    # высота плашки хука по кеглю (замер)
LAB_COLORS = [((255, 214, 64, 255), (255, 255, 255, 255)), ((255, 255, 255, 255), (255, 214, 64, 255)),
              ((120, 240, 110, 255), (255, 255, 255, 255))]


def counter_frames(r: dict, total_f: int, dest, boxes: list):
    from PIL import Image
    lay = r["lay"]
    hit_f = round(r["t_hit"] * FPS)
    c1, c2 = LAB_COLORS[lay.get("lab_col", 0)]
    a = K3.text_img("NEW BANK", lay["lab_px"], c1, (40, 24, 0, 255), 7)
    b = K3.text_img("UNLOCKED!", lay["lab_px"], c2, (30, 30, 30, 255), 7)
    label = Image.new("RGBA", (max(a.width, b.width), a.height + b.height - 18), (0, 0, 0, 0))
    label.alpha_composite(a, ((label.width - a.width) // 2, 0))
    label.alpha_composite(b, ((label.width - b.width) // 2, a.height - 18))
    if lay.get("lab_rot"):
        label = label.rotate(lay["lab_rot"], resample=Image.BICUBIC, expand=True)
    cy0 = lay["by"] + 2                                     # верх слоя счётчика = чуть ниже верха полосы
    import assemble_ugc_reels as A
    coin_im = {(c["e"], c["px"]): A._apple_emoji_rgba(c["e"], c["px"]) for c in lay.get("coins", [])}
    for i in range(total_f):
        im = Image.new("RGBA", (W, 420), (0, 0, 0, 0))
        tt = i / FPS
        kn = r["knots"]
        if i < hit_f:
            v = 10 ** float(np.interp(min(tt, r["t_hit"]), [x for x, _ in kn], [y for _, y in kn]))
        else:
            v = 10 ** kn[-1][1] * (1 + 0.04 * (tt - kn[-1][0]))
        skip = i >= hit_f                                   # счётчик растёт и на карте нового банка, на скачке — NEW BANK UNLOCKED!
        px = lay["cnt_px"]
        t = K3.text_img(K3.fmt_money(v), px, (88, 236, 92, 255), (8, 48, 12, 255), 6)
        if t.width > 790:
            f2 = px * 790 / t.width
            t = K3.text_img(K3.fmt_money(v), int(f2), (88, 236, 92, 255), (8, 48, 12, 255), max(5, int(6 * f2 / 84)))
        x, y = min(max((W - t.width) // 2 + lay.get("cnt_dx", 0), 146), 934 - t.width), 8     # в рамке 140–940
        if not skip:
            im.alpha_composite(t, (x, y))
            boxes.append((x, cy0 + y, x + t.width, cy0 + y + t.height))
        if i >= hit_f:
            dt = (i - hit_f) / FPS
            ls = min(1.0, 0.55 + dt * 4) if dt < 0.25 else 1.0 + 0.06 * math.exp(-(dt - 0.25) * 6)
            lab = label.resize((max(1, int(label.width * ls)), max(1, int(label.height * ls))))
            lx = min(max((W - lab.width) // 2 + lay.get("lab_dx", 0), 146), 934 - lab.width)
            ly = 200 + lay["lab_dy"] - lab.height // 2
            for c in lay.get("coins", []):                  # монеты разлетаются на скачке — у каждого ролика свои
                ct = dt - c["d"]
                ce = coin_im.get((c["e"], c["px"]))
                if ct < 0 or ce is None:
                    continue
                cx_, cy_ = int(c["x"] + c["vx"] * ct - c["px"] / 2), int(c["y"] + c["v"] * ct + 110 * ct * ct)
                if -c["px"] < cy_ < 420 and -c["px"] < cx_ < W:
                    im.alpha_composite(ce, (max(0, cx_), max(0, cy_)), (max(0, -cx_), max(0, -cy_)))
            im.alpha_composite(lab, (lx, ly))
            boxes.append((lx, cy0 + ly, lx + lab.width, cy0 + ly + lab.height))
        dest.write(im.tobytes())
    return cy0


def render(r: dict, dest: Path, work: Path) -> None:
    rj = json.loads((K3.D3 / "react.json").read_text(encoding="utf-8"))
    lay = r["lay"]
    by, bh = lay["by"], lay["bh"]
    ins, fc = [], []
    k = 0
    bands, bgs = [], []
    for p in r["pieces"]:
        nfr = max(2, round(p["dur"] * FPS))
        srcp = K3.PROXY / p["file"] if not p.get("final") and (K3.PROXY / p["file"]).exists() else K.SRC / p["file"]
        ins += ["-ss", f"{p['start']:.3f}", "-t", f"{p['src'] + .3:.3f}", "-i", str(srcp)]
        fc.append(f"[{k}:v]setpts=PTS/{p['speed']},fps={FPS},trim=end_frame={nfr},setpts=PTS-STARTPTS,split[s{k}a][s{k}b]")
        fc.append(f"[s{k}a]{band_crop(p, bh)},scale={W}:{bh}:flags=bicubic,setsar=1[bd{k}]")
        fc.append(f"[s{k}b]crop=1080:1080:0:{int(min(max(p['cy'] * H - 540, 0), H - 1080))},scale=96:96:flags=area,boxblur=3:2"
                  f"{',hflip' if lay['bg_mirror'] else ''},eq=brightness={lay['bg_bri']}:saturation=0.9,scale={W}:{H}:flags=bilinear,setsar=1[bg{k}]")
        bands.append(f"[bd{k}]")
        bgs.append(f"[bg{k}]")
        k += 1
    n = len(bands)
    total = sum(max(2, round(p["dur"] * FPS)) for p in r["pieces"]) / FPS
    lo, hl, hh = band_lo(bh)
    fc.append("".join(bands) + f"concat=n={n}:v=1:a=0,split[band][bref0]")
    fc.append(f"[bref0]crop={W}:{hl}:0:{lo},scale={FC_W}:{hh}:flags=area,format=gray[bref]")   # эталон сверки (до кодирования)
    fc.append("".join(bgs) + f"concat=n={n}:v=1:a=0[bgall]")
    fc.append(f"[bgall][band]overlay=0:{by}[v0]")
    # стример: разгон до скачка, потом скачок; размер/сдвиг/отражение — свои у ролика
    rlab = []
    build_n, pay_n = r["script"][0], r["script"][1]
    parts = [(build_n, r["t_hit"]), (pay_n, total - r["t_hit"])]
    ry = by + bh
    for nm, a_len in parts:
        rc = rj[nm]
        win = rc["b"] - rc["a"]
        sp = max(0.8, min(1.25, win / a_len)) if a_len > win else 1.0
        src_len = min(win, a_len * sp)
        sw, sh, x, y = K3.react_geom(rc)
        s = lay["r_scale"]
        sw2, sh2 = int(round(sw * s / 2) * 2), int(round(sh * s / 2) * 2)
        bx0, by0_, bx1, by1 = rc["box"]
        cxp = (bx0 + bx1) / 2 * sw2                           # центр человека в клипе (после масштаба)
        if lay["r_mirror"]:
            cxp = sw2 - cxp                                   # отражение: человек переезжает на другую сторону клипа
        x2 = int(round(540 + lay["r_dx"] - cxp))
        y2 = int(H - by1 * sh2) if by1 > 0.97 else int(H - 40 - by1 * sh2)   # низ человека — у нижнего края, как в Колибри 3
        ins += ["-ss", f"{rc['a']:.3f}", "-t", f"{src_len + .3:.3f}", "-i", str(K3.RX / f"{rc['clip']}.mp4")]
        fc.append(f"[{k}:v]setpts=PTS/{sp:.4f},fps={FPS},trim=end_frame={round(a_len * FPS)},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=1,"
                  f"trim=end_frame={round(a_len * FPS)},scale={sw2}:{sh2},chromakey={rc['key']}:0.16:0.06,despill=type=green:mix=0.6:expand=0.1,"
                  f"{K3.REACT_EQ.get(nm, '')}{'hflip,' if lay['r_mirror'] else ''}"
                  f"format=yuva420p,{K3.fit_crop(sw2, sh2, x2, y2 - ry, H - ry)},setsar=1[r{k}]")
        rlab.append(f"[r{k}]")
        k += 1
    fc.append("".join(rlab) + f"concat=n={len(rlab)}:v=1:a=0[rx]")
    fc.append(f"[v0][rx]overlay=0:{ry}[v1]")
    pl, q = plate_img(TEXT, lay["plate_px"], lay.get("plate_style", 0))
    py = int(206 + lay["plate_f"] * max(0, by - 22 - pl.height - 206))          # от верха безопасной рамки до полосы
    px_ = (W - pl.width) // 2
    plate_png = work / f"{dest.stem}_plate.png"
    pl.save(plate_png)
    boxes = [DB.plate_box(pl, px_, py, q)]
    ins += ["-loop", "1", "-t", f"{total:.3f}", "-i", str(plate_png)]
    fc.append(f"[v1][{k}:v]overlay={px_}:{py}[v2]")
    k += 1
    cy0 = by + 2
    ins += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x420", "-framerate", str(FPS), "-i", "pipe:0"]
    fc.append(f"[v2][{k}:v]overlay=0:{cy0}:eof_action=pass,format=yuv420p[v]")
    k += 1
    for bx in boxes:
        if bad := check_box(W, H, bx):
            raise RuntimeError(f"плашка вне безопасной зоны {bx} — {bad}")
    # звук: «hello chat gpt…» до скачка → свой крик стримера / мем + фон игры
    th = r["t_hit"]
    a_parts = []
    path, ends = K3.GPT
    cand = [x for x in ends if x <= th - 0.15] or [ends[0]]
    e = cand[-1] if r["gpt_end_pick"] < 0.7 or len(cand) < 2 else cand[-2]
    g = gain(path, 0, e, -17)
    ins += ["-t", f"{e + .2:.3f}", "-i", str(path)]
    fc.append(f"[{k}:a]atrim=0:{e + .12:.3f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,volume={g}dB,"
              f"afade=t=out:st={e:.3f}:d=0.12,apad=whole_dur={th:.3f},atrim=0:{th:.3f}[ab]")
    a_parts.append("[ab]")
    k += 1
    pay = total - th
    if r["script"][3] == "own":
        rc = rj[pay_n]
        g = gain(K3.RX / f"{rc['clip']}.mp4", rc["a"], min(pay, rc["b"] - rc["a"]), -16)
        ins += ["-ss", f"{rc['a']:.3f}", "-t", f"{pay + .3:.3f}", "-i", str(K3.RX / f"{rc['clip']}.mp4")]
    else:
        mp, ms, me = K3.MEMES[r["meme"]]
        g = gain(mp, ms, me - ms, -16)
        ins += ["-ss", f"{ms:.3f}", "-t", f"{me - ms:.3f}", "-i", str(mp)]
    fc.append(f"[{k}:a]asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,volume={g}dB,apad=whole_dur={pay:.3f},atrim=0:{pay:.3f},"
              f"afade=t=out:st={pay - .25:.3f}:d=0.25[ap]")
    a_parts.append("[ap]")
    k += 1
    fc.append("".join(a_parts) + "concat=n=2:v=0:a=1[voice]")
    bf, bt = r["bed"]
    gb = gain(K.SRC / bf, bt, total, r["bed_db"])
    ins += ["-ss", f"{bt:.3f}", "-t", f"{total + .3:.3f}", "-i", str(K.SRC / bf)]
    fc.append(f"[{k}:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,volume={gb}dB[bed]")
    k += 1
    fc.append("[voice][bed]amix=inputs=2:duration=first:normalize=0,volume=-2.5dB,alimiter=limit=0.79:level=disabled[a]")   # ~−14 LUFS, пик ≤ −2 дБ
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                             "-t", f"{total:.3f}", *VENC, "-c:a", "aac", "-b:a", "160k", *GF.CLEAN, str(dest),
                             "-map", "[bref]", "-t", f"{total:.3f}", "-f", "rawvideo", str(dest.with_suffix(".bref"))],
                            stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    cboxes: list = []
    err = b""
    try:
        counter_frames(r, round(total * FPS), proc.stdin, cboxes)
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    err = proc.stderr.read() if proc.stderr else b""
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg {proc.returncode}: {err.decode(errors='replace')[-300:]}")
    plate_png.unlink(missing_ok=True)
    for bx in cboxes:
        if bad := check_box(W, H, bx):
            raise RuntimeError(f"счётчик вне безопасной зоны {bx} — {bad}")


# ------------------------------------------------------------------ проверки
FC_W = 135                                              # сверка полосы — нижняя половина полосы, 135 px в ширину


def band_lo(bh: int) -> tuple[int, int, int]:
    """Нижняя половина полосы (без счётчика и надписи NEW BANK): (верх внутри полосы, высота, высота в 1/8)."""
    lo = (bh // 2) // 2 * 2
    hl = bh - lo
    return lo, hl, int(round(hl / 8 / 2) * 2)


def check_file(path: Path, r: dict) -> tuple[list[str], np.ndarray | None, np.ndarray | None]:
    """ОДНА распаковка готового на все проверки: bad_frames (54×96), покадровая сверка полосы с эталоном из того же
    графа (до кодирования: сдвиг/подмена кадра → ближе к соседнему), отпечатки полосы 450–930 (как check_uniq_allframes)."""
    bh, by = r["lay"]["bh"], r["lay"]["by"]
    lo, hl, hh = band_lo(bh)
    base = path.with_suffix("")
    outs = [base.with_suffix(".s1"), base.with_suffix(".s2"), base.with_suffix(".s3")]
    fc = (f"[0:v]split=3[a][b][c];[a]scale=54:96,format=rgb24[o1];"
          f"[b]crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=17:16:flags=area,format=gray[o2];"
          f"[c]crop={W}:{hl}:0:{by + lo},scale={FC_W}:{hh}:flags=area,format=gray[o3]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-filter_complex", fc,
                    "-map", "[o1]", "-f", "rawvideo", str(outs[0]), "-map", "[o2]", "-f", "rawvideo", str(outs[1]),
                    "-map", "[o3]", "-f", "rawvideo", str(outs[2])], capture_output=True)
    fl: list[str] = []
    try:
        rgb = np.fromfile(outs[0], np.uint8).reshape(-1, 96, 54, 3)
        st = np.fromfile(outs[1], np.uint8).reshape(-1, 16, 17).astype(np.int16)
        got = np.fromfile(outs[2], np.uint8).reshape(-1, hh, FC_W).astype(np.int16)
        exp = np.fromfile(path.with_suffix(".bref"), np.uint8).reshape(-1, hh, FC_W).astype(np.int16)
    except (OSError, ValueError) as e:
        return [f"распаковка: {e}"], None, None
    finally:
        for f in outs + [path.with_suffix(".bref")]:
            f.unlink(missing_ok=True)
    nf = round(r["total"] * FPS)
    if abs(len(rgb) - nf) > 1:
        fl.append(f"кадров {len(rgb)} ≠ {nf}")
    if bad := GF.bad_frames_arr(rgb):
        fl.append(f"bad_frames {bad[:6]}")
    m = min(len(got), len(exp))
    if abs(len(exp) - nf) > 1:
        fl.append(f"эталон полосы {len(exp)} ≠ {nf}")
    bad_n = []
    for i in range(m):
        d0 = np.abs(got[i] - exp[i]).mean()
        dn = min(np.abs(got[i] - exp[j]).mean() for j in (i - 2, i - 1, i + 1, i + 2) if 0 <= j < m)
        if d0 > 4.0 and dn < d0 * 0.7:
            bad_n.append(i)
    if bad_n:
        fl.append(f"сверка: кадры не по плану {bad_n[:8]} (всего {len(bad_n)})")
    h = (st[:, :, 1:] > st[:, :, :-1]).reshape(len(st), -1).astype(np.uint8)
    mm = (st[:, :, ::-1][:, :, 1:] > st[:, :, ::-1][:, :, :-1]).reshape(len(st), -1).astype(np.uint8)
    return fl, h, mm


# ------------------------------------------------------------------ банк уникальности (общий для машин)
class Bank:
    """Отпечатки всех принятых роликов (+ 300 прошлых Колибри 3 и реф) на процессоре: блоки 0/1 uint8 + номер ролика."""

    def __init__(self):
        self.chunks: list[dict] = []                      # готовые куски ≤ 32768 строк
        self.pend: list[tuple[int, np.ndarray, np.ndarray]] = []
        self.names: list[str] = []
        self.loaded: set[str] = set()

    def add(self, name: str, h: np.ndarray, m: np.ndarray) -> None:
        self.names.append(name)
        self.pend.append((len(self.names) - 1, np.asarray(h, np.uint8), np.asarray(m, np.uint8)))
        if sum(len(x[1]) for x in self.pend) >= 32768:
            self._seal()

    def _seal(self) -> None:
        if not self.pend:
            return
        A = np.concatenate([x[1] for x in self.pend])
        M = np.concatenate([x[2] for x in self.pend])
        vid = np.concatenate([np.full(len(x[1]), x[0], np.int32) for x in self.pend])
        self.chunks.append(dict(A=A, M=M, vid=vid, sa=A.sum(1, dtype=np.float32), sm=M.sum(1, dtype=np.float32)))
        self.pend = []

    def load_old(self) -> None:
        if OLD.exists() and "old" not in self.loaded:
            z = np.load(OLD)
            for k in z.files:
                a = z[k]
                self.add("old:" + k, a[:, 0], a[:, 1])
            self.loaded.add("old")

    def sync(self) -> None:
        for f in sorted(ACC.glob("*.npy")):
            if f.name in self.loaded:
                continue
            try:
                a = np.unpackbits(np.load(f), axis=1)[:, :512].reshape(-1, 2, 256)
            except (OSError, ValueError):
                continue
            self.add(f.stem, a[:, 0], a[:, 1])
            self.loaded.add(f.name)

    def near_frames(self, h: np.ndarray) -> list[int]:
        """Кадры кандидата, у которых есть близкий кадр в банке (для разбора, где именно похож)."""
        h = np.asarray(h, np.float32)
        sh = h.sum(1)[:, None]
        out: set = set()
        chunks = list(self.chunks)
        if self.pend:
            A = np.concatenate([x[1] for x in self.pend]); M = np.concatenate([x[2] for x in self.pend])
            chunks.append(dict(A=A, M=M, sa=A.sum(1, dtype=np.float32), sm=M.sum(1, dtype=np.float32)))
        for c in chunks:
            near = ((sh + c["sa"][None] - 2 * h @ c["A"].astype(np.float32).T) < THR) |                    ((sh + c["sm"][None] - 2 * h @ c["M"].astype(np.float32).T) < THR)
            out |= set(np.nonzero(near.any(1))[0].tolist())
        return sorted(out)

    def pair_max(self, h: np.ndarray, m: np.ndarray) -> tuple[int, str]:
        """Наибольшее число общих кадров с одним роликом банка: max(кадров кандидата, узнанных в нём; его кадров,
        узнанных в кандидате) — прямые и зеркальные, расстояние < THR бит (как check_uniq_allframes)."""
        h = np.asarray(h, np.float32)
        sh = h.sum(1)[:, None]
        side_c: dict[int, set] = {}
        side_b: dict[int, int] = {}
        chunks = list(self.chunks)
        if self.pend:
            A = np.concatenate([x[1] for x in self.pend])
            M = np.concatenate([x[2] for x in self.pend])
            vid = np.concatenate([np.full(len(x[1]), x[0], np.int32) for x in self.pend])
            chunks.append(dict(A=A, M=M, vid=vid, sa=A.sum(1, dtype=np.float32), sm=M.sum(1, dtype=np.float32)))
        for c in chunks:
            Af, Mf = c["A"].astype(np.float32), c["M"].astype(np.float32)
            near = ((sh + c["sa"][None] - 2 * h @ Af.T) < THR) | ((sh + c["sm"][None] - 2 * h @ Mf.T) < THR)
            if not near.any():
                continue
            ci, bi = np.nonzero(near)
            vv = c["vid"][bi]
            for cc, v in zip(ci, vv):
                side_c.setdefault(int(v), set()).add(int(cc))
            ub = np.unique(bi)
            for v, k in zip(*np.unique(c["vid"][ub], return_counts=True)):
                side_b[int(v)] = side_b.get(int(v), 0) + int(k)
        if not side_c:
            return 0, ""
        best = max(side_c, key=lambda v: max(len(side_c[v]), side_b.get(v, 0)))
        return max(len(side_c[best]), side_b.get(best, 0)), self.names[best]


@contextmanager
def acc_lock(timeout: float = 90.0):
    lk = ACC / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{NODE.HOST} {os.getpid()} {time.time():.0f}".encode())
            os.close(fd)
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lk.stat().st_mtime > 40:
                    lk.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.time() - t0 > timeout:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        lk.unlink(missing_ok=True)


# ------------------------------------------------------------------ партия
# 23.11 ночь: сторож видеопамяти координатора убивает самый новый ffmpeg с NVENC (> 7250 МБ) — на ПК 27 % наших сборок
# гибли так (ffmpeg 15). K1762_X264=1 — кодирование процессором (libx264), сторож его не трогает; ноутбук — Quick Sync.
VENC = (["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-bsf:v",
         "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]
        if os.environ.get("K1762_X264") == "1" else GF.NVENC)
_GATE = threading.Lock()
_LAST_START = [0.0]
VRAM_GATE_MB = int(os.environ.get("GPU_VRAM_MAX_MB", "5800"))


def vram_gate() -> None:
    """23.11 (координатор: PC 7.8/8 ГБ): новая сборка стартует только при видеопамяти < 5800 МБ и не чаще раза в 1,5 с."""
    from core.gpu_slots import vram_used_mb
    with _GATE:
        while time.time() - _LAST_START[0] < 1.5:
            time.sleep(0.2)
        while os.environ.get("K1762_X264") != "1" and vram_used_mb() >= VRAM_GATE_MB:   # x264 видеокарту не берёт
            time.sleep(2.0)
        _LAST_START[0] = time.time()


def log(s: str) -> None:
    print(time.strftime("%H:%M:%S ") + s, flush=True)


def run(jobs: list[tuple[str, int]], workers: int, test: bool) -> int:
    ACC.mkdir(parents=True, exist_ok=True)
    work = NODE.local_dir(WORK / "jobs")
    work.mkdir(parents=True, exist_ok=True)
    plans = WORK / "plans"
    plans.mkdir(parents=True, exist_ok=True)
    bank = Bank()
    bank.load_old()
    bank.sync()
    log(f"банк: роликов {len(bank.names)}, кадров {sum(len(c['A']) for c in bank.chunks) + sum(len(x[1]) for x in bank.pend)}")
    cl = None if test else NODE.Claims(WORK / "claims")
    prog = NODE.Progress("build_1762_kolibri.py")
    blk = threading.Lock()
    st = {"ok": 0, "sim": 0, "bad": 0, "err": 0}
    t0 = time.time()
    total_jobs = len(jobs)

    def one(job):
        tag, n = job
        key = f"{tag}_{n:03d}"
        dest = (WORK / "test" / out_name(tag, n)) if test else out_dir(tag) / out_name(tag, n)
        if not test and (dest.exists() or not cl.take(key)):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for att in range(12):
            try:
                r = plan(tag, n, att)
            except Exception as e:  # noqa: BLE001
                log(f"  {key}: план — {e}")
                continue
            tmp = work / f"{dest.stem}.a{att}.mp4"
            vram_gate()
            try:
                render(r, tmp, work)
                fl, h, m = check_file(tmp, r)
            except Exception as e:  # noqa: BLE001
                st["err"] += 1
                log(f"  {key} попытка {att}: ошибка {str(e)[-240:]}")
                tmp.unlink(missing_ok=True)                   # оборванная сборка (сторож видеопамяти убил NVENC и т. п.)
                tmp.with_suffix(".bref").unlink(missing_ok=True)
                continue
            if fl:
                st["bad"] += 1
                log(f"  {key} попытка {att}: брак {fl}")
                tmp.unlink(missing_ok=True)
                continue
            with blk, acc_lock():
                bank.sync()
                pm, who = bank.pair_max(h, m)
                if pm > PAIR_MAX:
                    st["sim"] += 1
                    nf = bank.near_frames(h)
                    hk_n, tf = round(r["pieces"][0]["dur"] * FPS), round(r["t_fin"] * FPS)
                    where = f"хук {sum(1 for x in nf if x < hk_n)}/середина {sum(1 for x in nf if hk_n <= x < tf)}/финал {sum(1 for x in nf if x >= tf)}"
                    log(f"  {key} попытка {att}: похож на {who} ({pm} кадров; {where}) — другой план")
                    tmp.unlink(missing_ok=True)
                    continue
                packed = np.packbits(np.concatenate([h, m], 1).astype(np.uint8), axis=1)
                np.save(ACC / f"{dest.stem}.npy", packed)
                bank.add(dest.stem, h, m)
                bank.loaded.add(f"{dest.stem}.npy")
            os.replace(tmp, dest) if not str(dest).startswith("\\\\") else (dest.write_bytes(tmp.read_bytes()), tmp.unlink())
            (plans / f"{dest.stem}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            if cl:
                cl.done(key)
            st["ok"] += 1
            rate = st["ok"] / max(1e-6, (time.time() - t0) / 60)
            log(f"{dest.name}: {r['script'][1]}, {r['total']:.2f} с, общих ≤ {pm} | готово {st['ok']} ({rate:.1f}/мин, {NODE.HOST}) | {st}")
            prog(f"1762 Kolibri: ролики ({NODE.HOST})", st["ok"], total_jobs)
            return
        if cl:
            cl.drop(key)
        log(f"  {key}: 12 попыток не прошли")

    with ThreadPoolExecutor(workers) as ex:
        for f in [ex.submit(one, j) for j in jobs]:
            try:
                f.result()
            except Exception:  # noqa: BLE001
                log(traceback.format_exc()[-600:])
    log(f"ГОТОВО ({NODE.HOST}): {st}, {time.time() - t0:.0f} с")
    prog.close()
    return 0


# ------------------------------------------------------------------ ёмкость: отпечатки полосы 450–930 без сборки ролика
def strip_pred(r: dict, work: Path) -> tuple[np.ndarray, np.ndarray]:
    """Тот же граф, что render, но только полоса 450–930 (игра, фон, плашка, счётчик/надпись; стример и звук ниже
    полосы — не нужны) → dHash 16×16 каждого кадра + зеркальный. Для замера ёмкости до партии."""
    lay = r["lay"]
    by, bh = lay["by"], lay["bh"]
    s0, s1 = STRIP
    ins, fc = [], []
    k = 0
    bands, bgs = [], []
    for p in r["pieces"]:
        nfr = max(2, round(p["dur"] * FPS))
        srcp = K3.PROXY / p["file"] if not p.get("final") and (K3.PROXY / p["file"]).exists() else K.SRC / p["file"]
        ins += ["-ss", f"{p['start']:.3f}", "-t", f"{p['src'] + .3:.3f}", "-i", str(srcp)]
        fc.append(f"[{k}:v]setpts=PTS/{p['speed']},fps={FPS},trim=end_frame={nfr},setpts=PTS-STARTPTS,split[s{k}a][s{k}b]")
        fc.append(f"[s{k}a]{band_crop(p, bh)},scale={W}:{bh}:flags=bicubic,setsar=1[bd{k}]")
        fc.append(f"[s{k}b]crop=1080:1080:0:{int(min(max(p['cy'] * H - 540, 0), H - 1080))},scale=96:96:flags=area,boxblur=3:2"
                  f"{',hflip' if lay['bg_mirror'] else ''},eq=brightness={lay['bg_bri']}:saturation=0.9,scale={W}:{H}:flags=bilinear,"
                  f"crop={W}:{s1 - s0}:0:{s0},setsar=1[bg{k}]")
        bands.append(f"[bd{k}]")
        bgs.append(f"[bg{k}]")
        k += 1
    n = len(bands)
    total = sum(max(2, round(p["dur"] * FPS)) for p in r["pieces"]) / FPS
    fc.append("".join(bands) + f"concat=n={n}:v=1:a=0[band]")
    fc.append("".join(bgs) + f"concat=n={n}:v=1:a=0[bgall]")
    fc.append(f"[bgall][band]overlay=0:{by - s0}[v0]")
    pl, q = plate_img(TEXT, lay["plate_px"], lay.get("plate_style", 0))
    py = int(206 + lay["plate_f"] * max(0, by - 22 - pl.height - 206))
    plate_png = work / f"cap_{r['tag']}_{r['n']}_{r['att']}_plate.png"
    pl.save(plate_png)
    ins += ["-loop", "1", "-t", f"{total:.3f}", "-i", str(plate_png)]
    fc.append(f"[v0][{k}:v]overlay={(W - pl.width) // 2}:{py - s0}[v1]")
    k += 1
    ins += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x420", "-framerate", str(FPS), "-i", "pipe:0"]
    fc.append(f"[v1][{k}:v]overlay=0:{by + 2 - s0}:eof_action=pass,scale=17:16:flags=area,format=gray[o]")
    out = work / f"cap_{r['tag']}_{r['n']}_{r['att']}.raw"
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[o]",
                             "-frames:v", str(round(total * FPS)), "-f", "rawvideo", str(out)],
                            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        counter_frames(r, round(total * FPS), proc.stdin, [])
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    proc.wait()
    plate_png.unlink(missing_ok=True)
    st = np.fromfile(out, np.uint8).reshape(-1, 16, 17).astype(np.int16)
    out.unlink(missing_ok=True)
    h = (st[:, :, 1:] > st[:, :, :-1]).reshape(len(st), -1).astype(np.uint8)
    m = (st[:, :, ::-1][:, :, 1:] > st[:, :, ::-1][:, :, :-1]).reshape(len(st), -1).astype(np.uint8)
    return h, m


def capacity(n: int, workers: int) -> None:
    """n планов (TT/YT вперемешку): прогноз отпечатков → жадная приёмка как в партии (≤ 2 общих кадров с каждым
    принятым и с прошлыми Колибри 3). Печатает долю принятых по ходу — ёмкость ≥ 2× нужного до запуска."""
    work = WORK / "cap"
    work.mkdir(parents=True, exist_ok=True)
    plans = [plan("tt" if i % 2 else "yt", 5000 + i, 0) for i in range(n)]
    bank = Bank()
    bank.load_old()
    acc = rej = 0
    t0 = time.time()
    cache = work / "pred"
    cache.mkdir(exist_ok=True)

    def pred(r):
        f = cache / f"{r['tag']}_{r['n']}_{r['att']}.npz"
        if f.exists():
            z = np.load(f)
            return z["h"], z["m"]
        h, m = strip_pred(r, work)
        np.savez(f, h=h, m=m)
        return h, m
    with ThreadPoolExecutor(workers) as ex:
        for i, ((h, m), r) in enumerate(zip(ex.map(pred, plans), plans), 1):
            pm, who = bank.pair_max(h, m)
            if pm > PAIR_MAX:
                rej += 1
                # где общие кадры: до финала / в финале (кадр начала финала = t_fin)
                tf = round(r["t_fin"] * FPS)
                nf = bank.near_frames(h)
                hook_n = round(r["pieces"][0]["dur"] * FPS)
                where = f"хук {sum(1 for x in nf if x < hook_n)}, середина {sum(1 for x in nf if hook_n <= x < tf)}, финал {sum(1 for x in nf if x >= tf)}"
                log(f"  похож: {r['tag']} {r['n']} на {who} ({pm} кадров; {where}); z финала "
                    f"{[p['z'] for p in r['pieces'] if p.get('final')]}, хук z {r['pieces'][0]['z']}")
            else:
                acc += 1
                bank.add(f"cap{i}", h, m)
            if i % 20 == 0 or i == n:
                log(f"ёмкость: {i} планов, принято {acc}, похожих {rej} ({rej / i * 100:.0f} %), {time.time() - t0:.0f} с")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--capacity", type=int, default=0)
    a = ap.parse_args()
    if a.capacity:
        capacity(a.capacity, a.jobs)
        return 0
    if a.test:
        global ACC
        ACC = WORK / "acc_test"                           # тесты — в свой банк, не в банк партии
        jobs = [("tt" if i % 2 else "yt", 900 + i) for i in range(a.test)]
        return run(jobs, a.jobs, True)
    jobs = [("tt", i) for i in range(1, a.tt + 1)] + [("yt", i) for i in range(1, a.yt + 1)]
    jobs.sort(key=lambda j: (j[1], j[0]))                  # TT и YT вперемешку — обе папки растут вместе
    if a.reverse:
        jobs.reverse()
    return run(jobs, a.jobs, False)


if __name__ == "__main__":
    raise SystemExit(main())
