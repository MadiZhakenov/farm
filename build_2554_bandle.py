#!/usr/bin/env python3
"""POST-2554 Bandle 2 [B] «Me vs my partner · who knows music better» — 500 TT + 500 YT + 20 IG. Повтор ТЗ 2126/2396.

Основа — build_2396_bandle.py, новое исполнение (22.12):
  • холодное начало (половина роликов пары): 1,1 с реакции проигравшего из финала под хуком → смаз → всё с начала;
  • без белых плашек (юзер 18.12): хук — белый с обводкой (line) или белый с мягкой тенью (shadow), счёт «me 1 : him 0» —
    белый с обводкой, без плашки.
Ниже — описание 2396.

Формула 2126 (вступление с хуком → 3 раунда: слушают → угадал: ответ «You got it!» + оригинал песни, счёт → реакция
проигравшего на весь экран), но вариации (юзер 16.12: «исполнение варьируем»):
  набор  couple — пара Marinna (pt B, голоса, раунды-дубли 2126), хуки boyfriend / girlfriend / send this;
         mom    — Алекс и мама (Video 2 - Duo, немые раунды, его фраза «me versus my mom, who actually knows music»),
                  хуки «me vs my mom: who knows 80s songs?» (только песни 80-х) / «my mom destroyed me at this» (3:0) / send this;
  раскладка split — пара сверху, ряды игры снизу (как 2126);
            pip   — пара на весь экран, игра — карточка-телефон внизу по центру;
  хук     box (TikTok classic, чёрный на белом) / line (белый с чёрной обводкой);
  счёт    «me 1 : him 0» (как в ТЗ), от лица говорящего.
Хук «roommate vs roommate» не берём: нет таких исходников. «Faceless» (два телефона) — тоже нет исходников.
Звук: TT — барабаны игры, на ответе — оригинал песни (под финалом тише); YT — только партии игры (как 2126).
  python build_2396_bandle.py --test            → output/_work/2396/test (6 вариантов)
  python build_2396_bandle.py --batch --jobs 3  → output/2396_bandle_{TT,YT}_700
"""
from __future__ import annotations

import argparse
import math
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import tcp_io  # noqa: E402
TCP = os.environ.get("B2554_TCP", "0") == "1"   # A/B 22.12 под нагрузкой — выигрыша нет, по умолчанию труба
import build_2126_bandle as B  # noqa: E402

CPUDEC = os.environ.get("S2396_CPUDEC") == "1"
SHAREDEV = os.environ.get("S2396_SHAREDEV", "1") == "1"      # одно устройство cuda на все входы: ~0,25 ГБ вместо ~2,6 ГБ на сборку
SHARE_PRE = ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"]          # распаковка на процессоре: не занимает видеопамять (17.12)
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS, HALF = B.W, B.H, B.FPS, B.HALF
ID = 2554
WORK = ROOT / "output" / "_work" / "2554"
B.LAY = WORK / "layers"                      # свой кэш слоёв (ключи хуков 2126 — по номеру)
MOMPX = ROOT / "downloads" / "2190_bandle_src" / "proxy"
COUNTS = {"TT": 500, "YT": 500, "IG": 20}   # ТЗ «500+500 + 20»; IG — звук как TT
FOLDER = {"TT": f"{ID}_bandle_TT_500", "YT": f"{ID}_bandle_YT_500", "IG": f"{ID}_bandle_IG_20"}

HOOKS = [   # ТЗ дословно (roommate — без исходников)
    "me vs my boyfriend: who knows music better?",
    "me vs my girlfriend: who knows music better?",
    "me vs my mom: who knows 80s songs?",
    "my mom destroyed me at this",
    "send this to the friend who thinks they know every song",
]
HOOK_LINES = [
    ["me vs my boyfriend:", "who knows music better?"],
    ["me vs my girlfriend:", "who knows music better?"],
    ["me vs my mom:", "who knows 80s songs?"],
    ["my mom destroyed me", "at this"],
    ["send this to the friend", "who thinks they know", "every song"],
]
assert [" ".join(x) for x in HOOK_LINES] == HOOKS
B.HOOKS, B.HOOK_LINES = HOOKS, HOOK_LINES
SET_HOOKS = {"couple": [0, 1, 4], "mom": [2, 3, 4]}

# ---------------- Алекс и мама (немые раунды; кадры 4 к/с) ----------------
MOM_INTRO = [  # его фраза в камеру (whisper по коротким окнам + громкость голоса)
    ("B01", 0.35, 3.3, [("me versus my mom", 0.6, 1.35), ("who actually knows music?", 1.35, 2.5)]),
    ("B01", 4.2, 7.2, [("me versus my mom", 4.5, 5.1), ("who actually knows music?", 5.1, 6.0)]),
    ("B01", 11.25, 14.3, [("me versus my mom", 11.6, 12.4), ("who actually knows music?", 12.4, 13.5)]),
]
# (клип, окно «слушают», окно «угадал», субтитры, кто: M — мама, A — Алекс); окно «угадал» — за ~0,1 с до реакции
MOM_TAKES_M = [
    ("B06", (0.0, 1.9), (1.9, 4.6), [], "M"),        # он тычет в неё, она ахает
    ("B06", (7.3, 9.9), (9.9, 12.6), [], "M"),       # снова она — он показывает на неё и хохочет
]
MOM_TAKE_A = ("B04", (7.3, 9.65), (9.65, 12.4), [], "A")   # он хохочет и тычет в телефон, мама недовольна
MOM_FINAL = (("B03", (6.2, 7.8), (7.8, 9.9), [], "M"), [(9.9, 12.9, [])])   # мама празднует → он закрывает лицо


def fpath(st: str, clip: str) -> Path:
    return MOMPX / f"{clip}.mp4" if st == "mom" else B.PX / "marinna" / B.CLIP.format(clip)


# ---------------- слои ----------------
@B.locked
def hook_line_layer(k: int, y_top: int) -> tuple[Path, int, int]:
    """Хук «line»: белый текст с чёрной обводкой и мягкой тенью."""
    key = "hl_" + B._key(HOOKS[k], y_top, "v1")
    if (B.LAY / f"{key}.png").exists():
        return B.save_layer(None, key)  # type: ignore[arg-type]
    lines = HOOK_LINES[k]
    px = next(p for p in range(66, 40, -1) if max(B.tw(ln, p) for ln in lines) <= B.TEXT_X1 - B.TEXT_X0 - 20)
    f = B.font(px)
    lh = round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(sh)
    sw = max(3, round(px * 0.075))
    for i, ln in enumerate(lines):
        x = (W - B.tw(ln, px)) / 2
        base = y_top + i * lh + f.getmetrics()[0]
        ds.text((x + 2, base + 4), ln, font=f, anchor="ls", fill=(0, 0, 0, 140), stroke_width=sw + 2, stroke_fill=(0, 0, 0, 140))
        d.text((x, base), ln, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    sh.alpha_composite(img)
    return B.save_layer(sh, key)


@B.locked
def hook_shadow_layer(k: int, y_top: int) -> tuple[Path, int, int]:
    """Хук «shadow»: белый текст без обводки, мягкая тень (без плашек)."""
    key = "hs_" + B._key(HOOKS[k], y_top, "v1")
    if (B.LAY / f"{key}.png").exists():
        return B.save_layer(None, key)  # type: ignore[arg-type]
    lines = HOOK_LINES[k]
    px = next(p for p in range(68, 40, -1) if max(B.tw(ln, p) for ln in lines) <= B.TEXT_X1 - B.TEXT_X0 - 20)
    f = B.font(px)
    lh = round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(sh)
    for i, ln in enumerate(lines):
        x = (W - B.tw(ln, px)) / 2
        base = y_top + i * lh + f.getmetrics()[0]
        ds.text((x + 2, base + 4), ln, font=f, anchor="ls", fill=(0, 0, 0, 215), stroke_width=4, stroke_fill=(0, 0, 0, 215))
        d.text((x, base), ln, font=f, anchor="ls", fill=(255, 255, 255, 255))
    sh = sh.filter(ImageFilter.GaussianBlur(7))
    sh.alpha_composite(img)
    return B.save_layer(sh, key)


@B.locked
def score_line_layer(text: str, cy: int, px: int = 54) -> tuple[Path, int, int]:
    """Счёт без белой плашки: белый текст с чёрной обводкой и мягкой тенью."""
    key = "cl_" + B._key(text, cy, px, "v1")
    if (B.LAY / f"{key}.png").exists():
        return B.save_layer(None, key)  # type: ignore[arg-type]
    f = B.font(px)
    sw = max(3, round(px * 0.085))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((W / 2 + 2, cy + 4), text, font=f, anchor="mm", fill=(0, 0, 0, 150), stroke_width=sw + 2,
                            stroke_fill=(0, 0, 0, 150))
    ImageDraw.Draw(img).text((W / 2, cy), text, font=f, anchor="mm", fill=(255, 255, 255, 255), stroke_width=sw,
                             stroke_fill=(0, 0, 0, 255))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    sh.alpha_composite(img)
    return B.save_layer(sh, key)


B.score_layer = score_line_layer             # белые плашки счёта больше не используем (юзер 18.12)

CARD_W, CARD_H, CARD_X, CARD_Y, CARD_R = 640, 568, 220, 952, 36


def card_assets() -> tuple[Path, Path]:
    """Маска карточки-телефона (скругление) и белая рамка с тенью поверх."""
    m, fr = WORK / "card_mask.png", WORK / "card_frame.png"
    if not (m.exists() and fr.exists()):
        WORK.mkdir(parents=True, exist_ok=True)
        mk = Image.new("L", (CARD_W, CARD_H), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, CARD_W - 1, CARD_H - 1), radius=CARD_R, fill=255)
        mk.save(m)
        pad = 30
        img = Image.new("RGBA", (CARD_W + 2 * pad, CARD_H + 2 * pad), (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 6, pad + CARD_W, pad + CARD_H + 6), radius=CARD_R + 4,
                                             outline=(0, 0, 0, 120), width=14)
        sh = sh.filter(ImageFilter.GaussianBlur(9))
        ImageDraw.Draw(sh).rounded_rectangle((pad - 3, pad - 3, pad + CARD_W + 2, pad + CARD_H + 2), radius=CARD_R + 3,
                                             outline=(255, 255, 255, 255), width=7)
        sh.save(fr)
    return m, fr


# ---------------- план ----------------
def plan(seed: int = ID) -> list[dict]:
    rng = random.Random(seed)
    ww = B.wins()
    w80 = [w for w in ww if w["clip"].startswith("80s")]
    rows = []
    q: dict[str, list] = {"all": [], "80s": []}
    for plat in ("TT", "YT", "IG"):                  # IG последним: план TT/YT не меняется
        combos = []
        while len(combos) < COUNTS[plat]:
            c = [(st, k, lay, hs) for st in ("couple", "mom") for k in SET_HOOKS[st] for lay in ("split", "pip")
                 for hs in ("shadow", "line")]
            rng.shuffle(c)
            combos += c
        for n in range(COUNTS[plat]):
            st, k, lay, hs = combos[n]
            his = st == "couple" and k == 1
            if st == "couple":
                intro = rng.choice(B.INTRO_SILENT if his else B.INTRO)
                final, ends = rng.choice(B.FINALS)
                es, ee, esubs = rng.choice(ends)
                takes = [rng.choice([tk for tk in B.TAKES_B if tk[0] != final[0]]), rng.choice(B.TAKES_G)]
                rng.shuffle(takes)
                takes.append(final)                                     # он 2 : она 1
                other = "her" if his else rng.choice(["him", "bf"])
                words = len(HOOKS[k].split())
                I = round(min(5.0, max(3.6, 0.7 + words / 4.2)) * FPS) / FPS
            else:
                intro = rng.choice(MOM_INTRO)
                I = round((intro[2] - intro[1]) * FPS) / FPS
                final, ends = MOM_FINAL
                es, ee, esubs = ends[0]
                takes = list(MOM_TAKES_M) if k == 3 else [rng.choice(MOM_TAKES_M), MOM_TAKE_A]
                rng.shuffle(takes)
                takes.append(final)                                     # мама 3 : 0 или 2 : 1
                other = "mom"
            pool_key = "80s" if k == 2 else "all"
            src_all = w80 if k == 2 else ww
            rnds, used = [], set()
            for ti, tk in enumerate(takes):
                clip, (la, lb), (wa, wb), wsubs, who = tk
                pre = 0.0
                if ti == 0:
                    last_sub = intro[3][-1][2] - intro[1] if intro[3] else 0.0
                    pre = round(max(0.0, I - last_sub - 0.1) * FPS) / FPS
                    pre = pre if pre >= 0.3 else 0.0
                L = round(min(lb - la, rng.choice([2.4, 2.6, 2.8, 3.0])) * FPS) / FPS
                R = round((wb - wa) * FPS) / FPS
                last = ti == len(takes) - 1
                tail = (R + ((ee - es) if last else 0.25)) if plat == "YT" else 0.0
                src = q[pool_key]
                if not src:
                    src.extend(src_all)
                    rng.shuffle(src)
                pool = [j for j, g in enumerate(src) if g["run"] >= pre + L + tail + 0.3 and g["clean"] >= pre + L + 0.1
                        and (g["clip"], g["t0"]) not in used]
                if pool:
                    g = src.pop(pool[-1])
                else:
                    g = max((g for g in src_all if (g["clip"], g["t0"]) not in used and g["clean"] >= pre + L + 0.1),
                            key=lambda g: (g["run"] >= pre + L + tail + 0.3, rng.random()))
                used.add((g["clip"], g["t0"]))
                goff = round(rng.uniform(0.0, max(0.0, min(0.6, g["clean"] - pre - L - 0.1, g["run"] - pre - L - tail - 0.3))), 2)
                rnds.append(dict(who=who, clip=clip, ls=round(lb - L, 3), L=L, ws=wa, R=R, wsubs=wsubs,
                                 gclip=g["clip"], gt=round(g["t0"] + goff + pre, 2), pre=pre, gwin=g["t_win"], title=g["title"]))
            E = round((ee - es) * FPS) / FPS
            mom = st == "mom"
            co = (not mom) and n % 2 == 0                               # холодное начало — половина роликов пары
            C = 1.1
            cs = round(es + max(0.0, (E - C) * rng.uniform(0.35, 0.65)), 3)
            rows.append(dict(plat=plat, n=n, k=k, st=st, lay=lay, hs=hs, his=his, other=other, I=I, iclip=intro[0],
                             co=co, C=C, cs=cs,
                             is_=intro[1], isubs=intro[3], rounds=rnds,
                             iz=rng.choice([1.04, 1.08, 1.12]) if not mom else rng.choice([1.0, 1.05]), ix=rng.random(),
                             tz=rng.choice([1.0, 1.08]) if not mom else rng.choice([1.0, 1.06]),
                             pz=rng.choice([1.0, 1.06]) if not mom else rng.choice([1.26, 1.3]),
                             tx=rng.random(), tyf=rng.random(), zg=rng.choice([1.0, 1.05]),
                             eclip=final[0], es=es, E=E, esubs=esubs,
                             ez=rng.choice([1.0, 1.06]) if not mom else rng.choice([1.2, 1.28]), ex=rng.random(),
                             mir=(rng.random() < 0.5) and not mom,          # у мамы надпись на футболке — без зеркала
                             bri=round(rng.uniform(-0.02, 0.025), 3), sat=round(rng.uniform(0.96, 1.08), 3),
                             ty=rng.choice([226, 250]), btw_r=rng.choice([1, 2])))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_bandle_{v['plat'].lower()}_{v['n'] + 1:04d}.mp4"


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    ins: list[str] = []
    vf: list[str] = []
    segs: list[str] = []
    apieces: list[tuple] = []            # (вход, начало, длительность, позиция, дБ, затухание в конце)
    ovs: list[tuple] = []                # (png, x, y, t0, t1)
    cuts: list[float] = []
    n_in = [0]
    mom = v["st"] == "mom"
    pip = v["lay"] == "pip"
    hf = ",hflip" if v["mir"] else ""
    eq = f"eq=brightness={v['bri']}:saturation={v['sat']}"

    def add_in(args: list[str], pre: str = "") -> int:
        if CPUDEC and pre:                                   # распаковка на процессоре: кроп/масштаб — фильтром
            args = ["-threads", "2", *args]
            pre_f[n_in[0]] = pre
        ins.extend(args)
        n_in[0] += 1
        return n_in[0] - 1

    pre_f: dict[int, str] = {}

    def dec(crop: tuple[int, int, int, int], full: tuple[int, int], size: tuple[int, int]) -> list[str]:
        if CPUDEC:
            return []
        (cw, ch, x0, y0), (fw0, fh0) = crop, full
        return ["-c:v", "h264_cuvid", "-surfaces", "5", "-crop", f"{y0}x{fh0 - y0 - ch}x{x0}x{fw0 - x0 - cw}",
                "-resize", f"{size[0]}x{size[1]}"]

    def pre_of(crop: tuple[int, int, int, int], size: tuple[int, int]) -> str:
        cw, ch, x0, y0 = crop
        return f"crop={cw}:{ch}:{x0}:{y0},scale={size[0]}:{size[1]}:flags=bilinear,"

    def face_in(clip: str, ss: float, dur: float, z: float, fx: float, fy: float, oh: int) -> int:
        """oh=1920 — весь экран (пара сверху; у мамы — окно снизу, лица выше карточки), oh=960 — окно 9:8."""
        fw = G._even(W / z)
        fh = G._even(fw * oh / W)
        x0 = G._even((W - fw) * fx)
        if oh == H:
            y0 = G._even((H - fh) * (1.0 if mom else 0.0))
        else:
            ylo, yhi = ((400, 520) if z == 1.0 else (430, 560)) if mom else ((140, 260) if z == 1.0 else (200, 330))
            y0 = G._even(min(H - fh, ylo + (yhi - ylo) * fy))
        cr = (fw, fh, x0, y0)
        return add_in([*dec(cr, (W, H), (W, oh)), "-ss", f"{ss:.3f}", "-t", f"{dur + 0.4:.2f}", "-i",
                       str(fpath(v["st"], clip))], pre_of(cr, (W, oh)))

    def game_in(clip: str, ss: float, dur: float, zg: float) -> int:
        cw, ch = G._even(B.GW / zg), G._even(HALF / zg)
        x0, y0 = G._even((B.GW - cw) / 2), G._even(B.G_Y0 + (HALF - ch) * 0.35)
        ow, oh = (CARD_W, CARD_H) if pip else (W, HALF)
        cr = (cw, ch, x0, y0)
        return add_in([*dec(cr, (B.GW, B.GH), (ow, oh)), "-ss", f"{ss:.3f}", "-t", f"{dur + 0.4:.2f}", "-i",
                       str(B.PX / "game" / f"{clip}.mp4")], pre_of(cr, (ow, oh)))

    def vprep(i: int, n: int, face: bool, blur: bool = False) -> str:
        lab = f"p{len(vf)}"
        extra = (hf + "," + eq) if face else (",gblur=sigma=18" if blur else "")
        vf.append(f"[{i}:v]{pre_f.get(i, '')}settb=1/{FPS},setpts=N,setsar=1{extra},format=yuv420p,"
                  f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={n},setpts=PTS-STARTPTS[{lab}]")
        return lab

    if pip:
        mpng, fpng = card_assets()
    n_mask = [0]

    def round_seg(face_lab: str, game_lab: str, out: str, n: int) -> None:
        if not pip:
            vf.append(f"[{face_lab}][{game_lab}]vstack=2[{out}]")
            return
        mk = f"mk{n_mask[0]}"
        n_mask[0] += 1
        mask_i = add_in(["-i", str(mpng)])                                     # маска — свой вход на каждый кусок
        vf.append(f"[{mask_i}:v]format=gray,loop=loop=-1:size=1:start=0,trim=end_frame={n},settb=1/{FPS},setpts=N[{mk}]")
        vf.append(f"[{game_lab}]format=yuva420p[{mk}g];[{mk}g][{mk}]alphamerge[{mk}c]")
        vf.append(f"[{face_lab}][{mk}c]overlay={CARD_X}:{CARD_Y}:format=yuv420:shortest=1,format=yuv420p[{out}]")

    me_s, ot_s = 0, 0
    score_y = 900 if pip else HALF
    sub_y = 800 if pip else 846
    win_y = CARD_Y + CARD_H // 2 if pip else 1240

    def score_txt() -> str:
        return f"me {me_s} : {v['other']} {ot_s}"

    # 0) холодное начало (2554): 1,1 с реакции проигравшего из финала под хуком → смаз → всё с начала
    t, nC = 0.0, 0
    if v.get("co"):
        nC = B.fr(v["C"])
        fc = face_in(v["eclip"], v["cs"], v["C"], v["ez"], v["ex"], 0, H)
        segs.append(vprep(fc, nC, True))
        apieces.append((fc, 0.0, nC / FPS, 0.0, B.gain(str(fpath(v["st"], v["eclip"])), v["cs"], v["C"], -14.5), 0.04))
        t = nC / FPS
        cuts.append(t)
    tI = t
    # 1) вступление
    nI = B.fr(v["I"])
    fi = face_in(v["iclip"], v["is_"], v["I"], v["iz"], v["ix"], 0, H)
    segs.append(vprep(fi, nI, True))
    vg = B.gain(str(fpath(v["st"], v["iclip"])), v["is_"], v["I"], -15.0 if v["isubs"] else -24.0)
    apieces.append((fi, 0.0, v["I"], tI, vg, 0.05))
    hk = hook_shadow_layer(v["k"], v["ty"]) if v["hs"] == "shadow" else hook_line_layer(v["k"], v["ty"])
    ovs.append((*hk, 0.0, tI + v["I"]))
    for txt, a, b in v["isubs"]:
        a2, b2 = max(0.0, a - v["is_"]), min(v["I"], b - v["is_"])
        if b2 - a2 > 0.2:
            ovs.append((*B.sub_layer(txt, 1240), tI + a2, tI + b2))
    t = tI + nI / FPS
    t_r0 = t
    # 2) раунды
    for ri, r in enumerate(v["rounds"]):
        cuts.append(t)
        nL, nR = B.fr(r["L"]), B.fr(r["R"])
        oh = H if pip else HALF
        z = v["pz"] if pip else v["tz"]
        fa = face_in(r["clip"], r["ls"], r["L"], z, v["tx"], v["tyf"], oh)
        fw_ = face_in(r["clip"], r["ws"], r["R"], z, v["tx"], v["tyf"], oh)
        ga = game_in(r["gclip"], r["gt"], r["L"], v["zg"])
        gw_ = game_in(r["gclip"], r["gwin"] - 0.05, r["R"], v["zg"])
        round_seg(vprep(fa, nL, True), vprep(ga, nL, False), f"q{ri}l", nL)
        round_seg(vprep(fw_, nR, True), vprep(gw_, nR, False, blur=True), f"q{ri}w", nR)
        vf.append(f"[q{ri}l][q{ri}w]concat=n=2:v=1:a=0[q{ri}]")
        segs.append(f"q{ri}")
        last = ri == len(v["rounds"]) - 1
        yt = v["plat"] == "YT"
        gp = str(B.PX / "game" / f"{r['gclip']}.mp4")
        pre = r.get("pre", 0.0)
        main = pre + nL / FPS + (nR / FPS + (0.0 if last else 0.25) if yt else 0.0)
        tot = main + (v["E"] if (yt and last) else 0.0)
        ain = add_in(["-vn", "-ss", f"{r['gt'] - pre:.3f}", "-t", f"{tot + 0.5:.2f}", "-i", gp])
        gg = B.gain(gp, r["gt"] - pre, pre + r["L"], -14.0)
        apieces.append((ain, 0.0, main, t - pre, gg, 0.0 if (yt and last) else (0.25 if yt else 0.04)))
        if yt and last:
            apieces.append((ain, main, v["E"], t - pre + main, gg - 7.0, 0.9))
        if not mom:                                                            # у мамы раунды немые (подсказки оператора)
            fgain = B.gain(str(fpath(v["st"], r["clip"])), r["ws"], r["R"], -15.0)
            apieces.append((fa, 0.0, nL / FPS, t, fgain, 0.0))
            apieces.append((fw_, 0.0, nR / FPS, t + nL / FPS, fgain + 0.5, 0.05))
        sd = nR / FPS + (v["E"] if last else 0.25)
        if not yt:
            sp, ss_ = B.song_at(r["title"], sd)
            sg = B.gain(sp, ss_, nR / FPS, -16.5)
            if last:
                si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
                apieces.append((si, 0.0, nR / FPS, t + nL / FPS, sg, 0.0))
                ui = add_in(["-vn", "-ss", f"{ss_ + nR / FPS:.3f}", "-t", f"{v['E'] + 0.5:.2f}", "-i", sp])
                apieces.append((ui, 0.0, v["E"], t + (nL + nR) / FPS, sg - (7.0 if not mom else 4.0), 0.9))
            else:
                si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
                apieces.append((si, 0.0, sd, t + nL / FPS, sg, 0.25))
        if ri + 1 == v["btw_r"] and not pip:
            ovs.append((*B.sub_layer(B.BTW, 846, 52), t + 0.3, t + nL / FPS))
        ovs.append((*B.score_layer(score_txt(), score_y), t, t + nL / FPS))
        t += nL / FPS
        me_win = (r["who"] == "B") == v["his"] if not mom else r["who"] == "A"
        if me_win:
            me_s += 1
        else:
            ot_s += 1
        ovs.append((*B.winbox_layer(r["title"], win_y), t, t + nR / FPS))
        ovs.append((*B.score_layer(score_txt(), score_y), t, t + nR / FPS))
        for txt, a, b in r["wsubs"]:
            a2, b2 = max(0.0, a - r["ws"]), min(r["R"], b - r["ws"])
            if b2 - a2 > 0.25:
                ovs.append((*B.sub_layer(txt, sub_y), t + a2, t + b2))
        t += nR / FPS
    if pip:
        ovs.append((fpng, CARD_X - 30, CARD_Y - 30, t_r0, t))
    # 3) финал: реакция проигравшего на весь экран
    nE = B.fr(v["E"])
    fe = face_in(v["eclip"], v["es"], v["E"], v["ez"], v["ex"], 0, H)
    segs.append(vprep(fe, nE, True))
    if not mom:
        apieces.append((fe, 0.0, v["E"], t, B.gain(str(fpath(v["st"], v["eclip"])), v["es"], v["E"], -14.5), 0.25))
    for txt, a, b in v["esubs"]:
        a2, b2 = max(0.0, a - v["es"]), min(v["E"], b - v["es"])
        if b2 - a2 > 0.2:
            ovs.append((*B.sub_layer(txt, 1200), t + a2, t + b2))
    ovs.append((*B.score_layer(score_txt(), 1350), t, t + nE / FPS))
    t += nE / FPS
    NF = nC + nI + sum(B.fr(r["L"]) + B.fr(r["R"]) for r in v["rounds"]) + nE
    DUR = NF / FPS
    k0 = n_in[0]
    for p, *_ in ovs:
        ins.extend(["-i", str(p)])
    blur_en = "+".join(f"between(t,{c - 0.12:.3f},{c + 0.18:.3f})" for c in cuts)
    vf.append("".join(f"[{s}]" for s in segs) + f"concat=n={len(segs)}:v=1:a=0,settb=1/{FPS},setpts=N,"
              f"gblur=sigma=26:steps=2:enable='{blur_en}'[b0]")
    cur = "b0"
    for j, (p, x, y, a, b) in enumerate(ovs):
        vf.append(f"[{cur}][{k0 + j}:v]overlay={x}:{y}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[o{j}]")
        cur = f"o{j}"
    vf.append(f"[{cur}]format=yuv420p[v]")
    am, uses, k_use = [], {}, {}
    for i, *_ in apieces:
        uses[i] = uses.get(i, 0) + 1
    for i, n in uses.items():
        if n > 1:
            vf.append(f"[{i}:a]asplit={n}" + "".join(f"[s{i}_{u}]" for u in range(n)))
    for j, (i, s0, d, pos, gdb, fo) in enumerate(apieces):
        ms = int(round(pos * 1000))
        if uses[i] > 1:
            src = f"[s{i}_{k_use.get(i, 0)}]"
            k_use[i] = k_use.get(i, 0) + 1
        else:
            src = f"[{i}:a]"
        vf.append(f"{src}atrim={s0:.3f}:{s0 + d:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
                  f"volume={gdb:.2f}dB,afade=t=in:d={0.03 if s0 == 0 else 0.005},"
                  f"afade=t=out:st={max(0.0, d - max(fo, 0.005)):.3f}:d={max(fo, 0.005):.3f},adelay={ms}|{ms}[a{j}]")
        am.append(f"[a{j}]")
    vf.append("".join(am) + f"amix=inputs={len(am)}:normalize=0:dropout_transition=0,atrim=0:{DUR:.3f},"
              f"afade=t=out:st={DUR - 0.2:.3f}:d=0.2,alimiter=limit=0.84:level=0,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *(SHARE_PRE if SHAREDEV and not CPUDEC else []), *ins, "-filter_complex", ";".join(vf), "-map", "[v]", "-map", "[aud]",
           "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        rr = subprocess.run(cmd, capture_output=True, text=True)
        err = rr.stderr[-600:]
        if rr.returncode == 0 and B.nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


# ---------------- сборка на видеокарте (17.12: правило «всё на видеокарте» — для всех проектов) ----------------
# Окна исходников распаковывает NVDEC (h264_cuvid с обрезкой/масштабом) → кадры nv12 на видеокарту → склейка, зеркало,
# eq, размытие, карточка, плашки — в torch (YUV 4:4:4, half) → yuv420p сырыми кадрами в NVENC. Звук — тот же граф.
GPU_RENDER = False        # 2554: путь на видеокарте не знает холодного начала и новых слоёв — только граф ffmpeg
DEC_SEM = threading.BoundedSemaphore(int(os.environ.get("S2396_DEC", "4")))     # распаковщиков на процесс одновременно
CH = 12                                                                          # кадров в куске склейки
_LAY: dict = {}
_GK: dict = {}
_LOCK = threading.Lock()


def gpu_ok() -> bool:
    if not GPU_RENDER:
        return False
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:  # noqa: BLE001
        return False


def _gauss(x, sigma: float):
    """Гаусс по последним двум осям (n, h, w): большой sigma — на уменьшенной копии (не отличить, в разы быстрее)."""
    import torch
    import torch.nn.functional as TF
    h, w = x.shape[-2:]
    f = max(1, int(sigma // 6))
    y = TF.avg_pool2d(x[:, None].float(), f, ceil_mode=True) if f > 1 else x[:, None].float()
    s = sigma / f
    r = min(int(math.ceil(3 * s)), y.shape[-1] - 1, y.shape[-2] - 1)
    k = _GK.get((s, r))
    if k is None:
        g = torch.exp(-(torch.arange(-r, r + 1, device=x.device, dtype=torch.float32) ** 2) / (2 * s * s))
        k = _GK.setdefault((s, r), g / g.sum())
    y = TF.conv2d(TF.pad(y, (r, r, 0, 0), mode="reflect"), k.view(1, 1, 1, -1))
    y = TF.conv2d(TF.pad(y, (0, 0, r, r), mode="reflect"), k.view(1, 1, -1, 1))
    if f > 1:
        y = TF.interpolate(y, size=(h, w), mode="bilinear", align_corners=False)
    return y[:, 0].to(x.dtype)


def _up2(c):
    return c.repeat_interleave(2, -2).repeat_interleave(2, -1)


def _layer(path) -> tuple:
    """PNG → (Y, U, V, A) на видеокарте, полное разрешение, BT.601 limited (как overlay ffmpeg)."""
    import torch
    key = str(path)
    with _LOCK:
        if key in _LAY:
            return _LAY[key]
    t = torch.from_numpy(np.asarray(Image.open(path).convert("RGBA"), np.float32).copy()).cuda() / 255
    r, g, b, a = t[..., 0], t[..., 1], t[..., 2], t[..., 3]
    yuv = (16 + 65.481 * r + 128.553 * g + 24.966 * b, 128 - 37.797 * r - 74.203 * g + 112.0 * b,
           128 + 112.0 * r - 93.786 * g - 18.214 * b, a)
    out = tuple(c.half() for c in yuv)
    with _LOCK:
        _LAY[key] = out
    return out


def _mask() -> object:
    import torch
    with _LOCK:
        if "mask" not in _LAY:
            mp, _ = card_assets()
            _LAY["mask"] = torch.from_numpy(np.asarray(Image.open(mp).convert("L"), np.float32).copy()).cuda().half() / 255
        return _LAY["mask"]


def _decode_raw(w: dict, n: int):
    """Окно исходника (NVDEC, обрезка/масштаб в распаковщике) → кадры nv12 в памяти (numpy), до n штук."""
    (cw, ch, x0, y0), (fw0, fh0), (ow, oh) = w["crop"], w["full"], w["size"]
    cmd = ["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-surfaces", "5",
           "-crop", f"{y0}x{fh0 - y0 - ch}x{x0}x{fw0 - x0 - cw}", "-resize", f"{ow}x{oh}",
           "-ss", f"{w['ss']:.3f}", "-t", f"{w['dur'] + 0.4:.2f}", "-i", w["path"],
           "-frames:v", str(n), "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "nv12", "pipe:1"]
    fb = ow * oh * 3 // 2
    for att in range(3):
        with DEC_SEM:
            r = tcp_io.run(cmd) if TCP else subprocess.run(cmd, capture_output=True)   # TCP: core/tcp_io.py
        k = min(n, len(r.stdout) // fb)
        if k > 0:
            break
        time.sleep(1 + att)
    else:
        raise RuntimeError(f"распаковка {Path(w['path']).name}: {r.stderr[-300:]!r}")
    return np.frombuffer(r.stdout, np.uint8, k * fb).reshape(k, fb), (ow, oh), n


def _decode(raw):
    """(кадры nv12, размер, n) → (Y (n,h,w), U, V (n,h/2,w/2)) uint8 на видеокарте; короче n — последним (tpad clone)."""
    import torch
    arr, (ow, oh), n = raw
    k = len(arr)
    a = torch.from_numpy(arr.copy()).cuda()
    Y = a[:, :ow * oh].view(k, oh, ow)
    UV = a[:, ow * oh:].view(k, oh // 2, ow // 2, 2)
    if k < n:
        Y = torch.cat([Y, Y[-1:].expand(n - k, -1, -1)])
        UV = torch.cat([UV, UV[-1:].expand(n - k, -1, -1, -1)])
    return Y, UV[..., 0], UV[..., 1]


def _chunk(raw, c0: int, c1: int):
    """Кадры c0..c1 окна (nv12 в памяти) → Y, U, V uint8 на видеокарте; за концом окна — последний кадр (tpad clone)."""
    import torch
    arr, (ow, oh), n = raw
    idx = np.minimum(np.arange(c0, c1), len(arr) - 1)
    a = torch.from_numpy(arr[idx]).cuda(non_blocking=False)
    k = c1 - c0
    Y = a[:, :ow * oh].view(k, oh, ow)
    UV = a[:, ow * oh:].view(k, oh // 2, ow // 2, 2)
    return Y, UV[..., 0], UV[..., 1]


def _face_planes(v: dict, Y, U, V):
    y, u, c = Y.half(), U.half(), V.half()
    if v["mir"]:
        y, u, c = y.flip(-1), u.flip(-1), c.flip(-1)
    y = (256 * (y / 255 + v["bri"])).clamp(0, 255)
    u = (256 * (v["sat"] * (u / 255 - 0.5) + 0.5)).clamp(0, 255)
    c = (256 * (v["sat"] * (c / 255 - 0.5) + 0.5)).clamp(0, 255)
    return y, u, c


def render_gpu(v: dict, dest: Path) -> None:
    import torch
    import torch.nn.functional as TF
    ins: list[str] = []
    apieces: list[tuple] = []
    ovs: list[tuple] = []
    cuts: list[float] = []
    segs: list[tuple] = []               # ("full", лицо, n) | ("split"/"pip", лицо, игра, n, размыть игру)
    n_in = [0]
    mom = v["st"] == "mom"
    pip = v["lay"] == "pip"

    def add_in(args: list[str]) -> int:
        ins.extend(args)
        n_in[0] += 1
        return n_in[0] - 1

    def face_in(clip: str, ss: float, dur: float, z: float, fx: float, fy: float, oh: int) -> tuple[int, dict]:
        fw = G._even(W / z)
        fh = G._even(fw * oh / W)
        x0 = G._even((W - fw) * fx)
        if oh == H:
            y0 = G._even((H - fh) * (1.0 if mom else 0.0))
        else:
            ylo, yhi = ((400, 520) if z == 1.0 else (430, 560)) if mom else ((140, 260) if z == 1.0 else (200, 330))
            y0 = G._even(min(H - fh, ylo + (yhi - ylo) * fy))
        path = str(fpath(v["st"], clip))
        i = add_in(["-vn", "-ss", f"{ss:.3f}", "-t", f"{dur + 0.4:.2f}", "-i", path])
        return i, dict(path=path, ss=ss, dur=dur, crop=(fw, fh, x0, y0), full=(W, H), size=(W, oh))

    def game_win(clip: str, ss: float, dur: float, zg: float) -> dict:
        cw, ch = G._even(B.GW / zg), G._even(HALF / zg)
        x0, y0 = G._even((B.GW - cw) / 2), G._even(B.G_Y0 + (HALF - ch) * 0.35)
        ow, oh = (CARD_W, CARD_H) if pip else (W, HALF)
        return dict(path=str(B.PX / "game" / f"{clip}.mp4"), ss=ss, dur=dur, crop=(cw, ch, x0, y0),
                    full=(B.GW, B.GH), size=(ow, oh))

    if pip:
        _, fpng = card_assets()
    me_s, ot_s = 0, 0
    score_y = 900 if pip else HALF
    sub_y = 800 if pip else 846
    win_y = CARD_Y + CARD_H // 2 if pip else 1240

    def score_txt() -> str:
        return f"me {me_s} : {v['other']} {ot_s}"

    nI = B.fr(v["I"])
    fi, wi = face_in(v["iclip"], v["is_"], v["I"], v["iz"], v["ix"], 0, H)
    segs.append(("full", wi, nI))
    vg = B.gain(str(fpath(v["st"], v["iclip"])), v["is_"], v["I"], -15.0 if v["isubs"] else -24.0)
    apieces.append((fi, 0.0, v["I"], 0.0, vg, 0.05))
    hk = B.hook_layer(v["k"], v["ty"]) if v["hs"] == "box" else hook_line_layer(v["k"], v["ty"])
    ovs.append((*hk, 0.0, v["I"]))
    for txt, a, b in v["isubs"]:
        a2, b2 = max(0.0, a - v["is_"]), min(v["I"], b - v["is_"])
        if b2 - a2 > 0.2:
            ovs.append((*B.sub_layer(txt, 1240), a2, b2))
    t = nI / FPS
    t_r0 = t
    for ri, r in enumerate(v["rounds"]):
        cuts.append(t)
        nL, nR = B.fr(r["L"]), B.fr(r["R"])
        oh = H if pip else HALF
        z = v["pz"] if pip else v["tz"]
        fa, wfa = face_in(r["clip"], r["ls"], r["L"], z, v["tx"], v["tyf"], oh)
        fw_, wfw = face_in(r["clip"], r["ws"], r["R"], z, v["tx"], v["tyf"], oh)
        segs.append(("pip" if pip else "split", wfa, game_win(r["gclip"], r["gt"], r["L"], v["zg"]), nL, False))
        segs.append(("pip" if pip else "split", wfw, game_win(r["gclip"], r["gwin"] - 0.05, r["R"], v["zg"]), nR, True))
        last = ri == len(v["rounds"]) - 1
        yt = v["plat"] == "YT"
        gp = str(B.PX / "game" / f"{r['gclip']}.mp4")
        pre = r.get("pre", 0.0)
        main = pre + nL / FPS + (nR / FPS + (0.0 if last else 0.25) if yt else 0.0)
        tot = main + (v["E"] if (yt and last) else 0.0)
        ain = add_in(["-vn", "-ss", f"{r['gt'] - pre:.3f}", "-t", f"{tot + 0.5:.2f}", "-i", gp])
        gg = B.gain(gp, r["gt"] - pre, pre + r["L"], -14.0)
        apieces.append((ain, 0.0, main, t - pre, gg, 0.0 if (yt and last) else (0.25 if yt else 0.04)))
        if yt and last:
            apieces.append((ain, main, v["E"], t - pre + main, gg - 7.0, 0.9))
        if not mom:
            fgain = B.gain(str(fpath(v["st"], r["clip"])), r["ws"], r["R"], -15.0)
            apieces.append((fa, 0.0, nL / FPS, t, fgain, 0.0))
            apieces.append((fw_, 0.0, nR / FPS, t + nL / FPS, fgain + 0.5, 0.05))
        sd = nR / FPS + (v["E"] if last else 0.25)
        if not yt:
            sp, ss_ = B.song_at(r["title"], sd)
            sg = B.gain(sp, ss_, nR / FPS, -16.5)
            if last:
                si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
                apieces.append((si, 0.0, nR / FPS, t + nL / FPS, sg, 0.0))
                ui = add_in(["-vn", "-ss", f"{ss_ + nR / FPS:.3f}", "-t", f"{v['E'] + 0.5:.2f}", "-i", sp])
                apieces.append((ui, 0.0, v["E"], t + (nL + nR) / FPS, sg - (7.0 if not mom else 4.0), 0.9))
            else:
                si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
                apieces.append((si, 0.0, sd, t + nL / FPS, sg, 0.25))
        if ri + 1 == v["btw_r"] and not pip:
            ovs.append((*B.sub_layer(B.BTW, 846, 52), t + 0.3, t + nL / FPS))
        ovs.append((*B.score_layer(score_txt(), score_y), t, t + nL / FPS))
        t += nL / FPS
        me_win = (r["who"] == "B") == v["his"] if not mom else r["who"] == "A"
        if me_win:
            me_s += 1
        else:
            ot_s += 1
        ovs.append((*B.winbox_layer(r["title"], win_y), t, t + nR / FPS))
        ovs.append((*B.score_layer(score_txt(), score_y), t, t + nR / FPS))
        for txt, a, b in r["wsubs"]:
            a2, b2 = max(0.0, a - r["ws"]), min(r["R"], b - r["ws"])
            if b2 - a2 > 0.25:
                ovs.append((*B.sub_layer(txt, sub_y), t + a2, t + b2))
        t += nR / FPS
    if pip:
        ovs.append((fpng, CARD_X - 30, CARD_Y - 30, t_r0, t))
    nE = B.fr(v["E"])
    fe, we = face_in(v["eclip"], v["es"], v["E"], v["ez"], v["ex"], 0, H)
    segs.append(("full", we, nE))
    if not mom:
        apieces.append((fe, 0.0, v["E"], t, B.gain(str(fpath(v["st"], v["eclip"])), v["es"], v["E"], -14.5), 0.25))
    for txt, a, b in v["esubs"]:
        a2, b2 = max(0.0, a - v["es"]), min(v["E"], b - v["es"])
        if b2 - a2 > 0.2:
            ovs.append((*B.sub_layer(txt, 1200), t + a2, t + b2))
    ovs.append((*B.score_layer(score_txt(), 1350), t, t + nE / FPS))
    NF = nI + sum(B.fr(r["L"]) + B.fr(r["R"]) for r in v["rounds"]) + nE
    DUR = NF / FPS
    # звук — тот же граф, что у render()
    af, am, uses, k_use = [], [], {}, {}
    for i, *_ in apieces:
        uses[i] = uses.get(i, 0) + 1
    for i, n in uses.items():
        if n > 1:
            af.append(f"[{i}:a]asplit={n}" + "".join(f"[s{i}_{u}]" for u in range(n)))
    for j, (i, s0, d, pos, gdb, fo) in enumerate(apieces):
        ms = int(round(pos * 1000))
        if uses[i] > 1:
            src = f"[s{i}_{k_use.get(i, 0)}]"
            k_use[i] = k_use.get(i, 0) + 1
        else:
            src = f"[{i}:a]"
        af.append(f"{src}atrim={s0:.3f}:{s0 + d:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
                  f"volume={gdb:.2f}dB,afade=t=in:d={0.03 if s0 == 0 else 0.005},"
                  f"afade=t=out:st={max(0.0, d - max(fo, 0.005)):.3f}:d={max(fo, 0.005):.3f},adelay={ms}|{ms}[a{j}]")
        am.append(f"[a{j}]")
    af.append("".join(am) + f"amix=inputs={len(am)}:normalize=0:dropout_transition=0,atrim=0:{DUR:.3f},"
              f"afade=t=out:st={DUR - 0.2:.3f}:d=0.2,alimiter=limit=0.84:level=0,aresample=44100[aud]")
    vi = n_in[0]
    tmp = dest.with_name(dest.stem + ".part.mp4")
    errp = dest.with_name(dest.stem + ".part.err")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", f"{W}x{H}",
           "-framerate", str(FPS), "-i", "pipe:0", "-filter_complex", ";".join(af), "-map", f"{vi}:v", "-map", "[aud]",
           "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    cut_win = [(c - 0.12, c + 0.18) for c in cuts]
    lays = [(_layer(p), x, y, a, b) for p, x, y, a, b in ovs]
    mask = _mask() if pip else None
    with errp.open("wb") as ef:
        pr = (tcp_io.PopenIn(cmd, stdout=subprocess.DEVNULL, stderr=ef) if TCP
              else subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=ef))
        pool = ThreadPoolExecutor(4)

        def sub(i):                                              # окна распаковываются заранее, на 2 куска вперёд
            sg = segs[i]
            n_ = sg[2] if sg[0] == "full" else sg[3]
            return (pool.submit(_decode_raw, sg[1], n_), pool.submit(_decode_raw, sg[2], n_) if sg[0] != "full" else None)
        futs = [sub(i) for i in range(min(3, len(segs)))]
        try:
            N = 0
            for si, seg in enumerate(segs):
                if si + 3 < len(segs):
                    futs.append(sub(si + 3))
                f1, f2 = futs[si]
                futs[si] = None
                kind, n = seg[0], (seg[2] if seg[0] == "full" else seg[3])
                rf = f1.result()
                rg = f2.result() if kind != "full" else None
                for c0 in range(0, n, CH):                           # в видеокарту — только кусок кадров
                    c1 = min(n, c0 + CH)
                    Y, fU, fV = _face_planes(v, *_chunk(rf, c0, c1))
                    U, V = _up2(fU), _up2(fV)
                    if kind != "full":
                        gY, gU, gV = (x.half() for x in _chunk(rg, c0, c1))
                        if seg[4]:                                     # раскрытие: игра под размытием (gblur 18)
                            gY, gU, gV = _gauss(gY, 18), _gauss(gU, 18), _gauss(gV, 18)
                    if kind == "split":
                        Y = torch.cat([Y, gY], 1)
                        U = torch.cat([U, _up2(gU)], 1)
                        V = torch.cat([V, _up2(gV)], 1)
                    elif kind == "pip":
                        sl = (slice(None), slice(CARD_Y, CARD_Y + CARD_H), slice(CARD_X, CARD_X + CARD_W))
                        for P, g in ((Y, gY), (U, _up2(gU)), (V, _up2(gV))):
                            P[sl] = P[sl] * (1 - mask) + g * mask
                    ts = [(N + i) / FPS for i in range(c1 - c0)]
                    bl = [i for i, tt in enumerate(ts) if any(a <= tt <= b for a, b in cut_win)]
                    if bl:                                             # склейка: размытие 26 (у цветности — 52 в 4:4:4)
                        Y[bl], U[bl], V[bl] = _gauss(Y[bl], 26), _gauss(U[bl], 52), _gauss(V[bl], 52)
                    for (lY, lU, lV, lA), x, y, a, b in lays:
                        on = [i for i, tt in enumerate(ts) if a <= tt <= b - 0.001]
                        if not on:
                            continue
                        h, w = lA.shape
                        X0, Y0, X1, Y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
                        if X1 <= X0 or Y1 <= Y0:
                            continue
                        al = lA[Y0 - y:Y1 - y, X0 - x:X1 - x]
                        for P, L in ((Y, lY), (U, lU), (V, lV)):
                            reg = P[on, Y0:Y1, X0:X1]
                            P[on, Y0:Y1, X0:X1] = reg * (1 - al) + L[Y0 - y:Y1 - y, X0 - x:X1 - x] * al
                    k = c1 - c0
                    yo = Y.round().clamp(0, 255).to(torch.uint8).reshape(k, -1)
                    uo = TF.avg_pool2d(U[:, None].float(), 2)[:, 0].round().clamp(0, 255).to(torch.uint8).reshape(k, -1)
                    vo = TF.avg_pool2d(V[:, None].float(), 2)[:, 0].round().clamp(0, 255).to(torch.uint8).reshape(k, -1)
                    pr.stdin.write(torch.cat([yo, uo, vo], 1).cpu().numpy().tobytes())
                    N += k
                del rf, rg
            pr.stdin.close()
            pr.wait(timeout=300)
        except Exception:
            pr.kill()
            raise
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    err = errp.read_bytes()[-600:].decode("utf-8", "replace") if errp.exists() else ""
    errp.unlink(missing_ok=True)
    if pr.returncode == 0 and B.nframes(tmp) == NF:
        tmp.replace(dest)
        return
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: код {pr.returncode} кадров {N}/{NF} {err}")


def test() -> int:
    rows = plan()
    want = [("couple", 0, "split", "shadow", True), ("couple", 1, "pip", "line", True), ("couple", 4, "split", "line", False),
            ("couple", 0, "pip", "shadow", False), ("mom", 2, "split", "line", False), ("mom", 3, "pip", "shadow", False)]
    pick = []
    for w in want:
        v = next((v for v in rows if v["plat"] == "TT" and (v["st"], v["k"], v["lay"], v["hs"], v["co"]) == w), None)
        if v:
            pick.append(v)
    pick.append(next(v for v in rows if v["plat"] == "YT" and v["st"] == "couple" and v["co"]))
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.mp4"):
        old.unlink()
    jobs = [(v, out / f"{ID}_t{i + 1}_{v['st']}_{v['lay']}_{v['hs']}{'_cold' if v['co'] else ''}_hook{v['k'] + 1}_{v['plat'].lower()}.mp4")
            for i, v in enumerate(pick)]
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    print(f"{len(jobs)} тестов за {time.time() - t0:.1f} с")
    B.sheet([d for _, d in jobs], WORK / "test_sheet.jpg")
    for v, d in jobs:
        print(d.name, f"{B.nframes(d) / FPS:.1f} с", "|", " / ".join(r["title"] for r in v["rounds"]), "| bad:", G.bad_frames(d))
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2554_bandle.py")
    t0, made = time.time(), [0]
    GPU = gpu_ok()
    print('сборка на видеокарте' if GPU else 'сборка ffmpeg', flush=True)

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            (render_gpu if GPU else render)(v, dest)
            bad = G.bad_frames(dest)
            if bad:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"плохие кадры {bad[:8]}")
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2554 Bandle: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
