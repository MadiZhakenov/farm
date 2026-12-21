#!/usr/bin/env python3
"""POST-2373 OneState США (STATE9CNL) · 500 TT + 500 YT × 9 с (21.12).

ТЗ: «Зашла айди (POST-1866 = наш 1864 «друг кинул код в чат», YT p1), новые подписи и новый визуал, 500+500».
Юзер 21.12: «макеты … как в промокоде делал сегодня» (2521/2522) и «схожесть между любыми парами 0–1 %».

Ролик: сверху чёткая игра OneState (карточка со скруглением на размытой той же игре или полоса во всю ширину) с подписью;
снизу из-за кадра — iPhone с перепиской (Phone из build_2521_leak, по-английски): друг кидает код → нажатие «скопировано» →
баннер OneState «Promo code activated · +$10,000» → реакция («WAIT», «$10,000??? 😭»); на игре всплывает «+$10,000».
Уникальность: куски игры по плану всего набора (plan_2373.py: отпечатки на видеокарте, все пары ≤ 1 %).

  python build_2373.py --test
  python build_2373.py --batch --tt 500 --yt 500 --jobs 6        (ПК; ноутбук — то же, план общий)
"""
from __future__ import annotations

import argparse
import functools
import inspect
import json
import math
import random
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1701 as B  # noqa: E402  (исходники, план кусков, проверка, партия на две машины)
import build_2521_leak as L  # noqa: E402  (iPhone с перепиской)
import matreshka_rp as R  # noqa: E402  (звук, шрифты, эмодзи, слои)
from core import gpu_ffmpeg as G  # noqa: E402

ID = 2373
CODE = "STATE9CNL"
W, H, FPS = 1080, 1920, 30
DUR = 9.0
NF = int(DUR * FPS)
WORK = ROOT / "output" / "_work" / "2373"
PREP = WORK / "prep"
B.ID, B.WORK, B.PREP = ID, WORK, PREP

# ───────────────────────── раскладки ─────────────────────────
ASPECT = 1.2                                  # кадр игры (ш/в) у обеих раскладок
LAY = {
    "card": dict(x=40, y=96, w=1000, h=834, r=40),     # карточка на размытой игре, низ уходит под телефон
    "band": dict(x=0, y=0, w=1080, h=900, r=0),         # полоса во всю ширину сверху
}
SCR_Y = 880                                   # верх экрана телефона (низ телефона за кадром)
BAN_Y = 74                                    # баннер ниже скруглений экрана и «острова»
CAP_CY = 285                                  # подпись: y ≈ 210–360 (безопасная зона ≥ 200)

# геометрия телефона 2521 → ниже в кадре (глобалы модуля читаются методами Phone при вызове)
L.SCR_Y = SCR_Y
L.SH_ = H - SCR_Y
L.PY = SCR_Y - L.BZ - L.BD - 6
L.LH_ = H - L.PY
L.SY_ = SCR_Y - L.PY
L.CH1 = 1530 - SCR_Y
L.INP = L.CH1 + 12
L.KB = L.INP + 100
L.screen_mask.cache_clear()
L.phone_frame.cache_clear()
FADE_Y0, FADE_Y1 = 1585, 1890

# подсказки клавиатуры по-английски — в кавычках “ ”, не «ёлочках»
_src = textwrap.dedent(inspect.getsource(L.Phone.bottom)).replace(
    'f"«{s}»" if i == 1 else s', '(f"“{s}”" if self.lang == "en" else f"«{s}»") if i == 1 else s')
_ns: dict = {}
exec(_src, L.__dict__, _ns)  # noqa: S102
L.Phone.bottom = _ns["bottom"]

L.BACK["en"] = "Chats"
L.KEYS["en"] = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
L.SUGG["en"] = ["I", "ok", "lol"]
L.THEMES.update({
    "green": dict(nav=(18, 24, 22), wall=[(14, 48, 40), (20, 34, 46), (10, 56, 48), (26, 40, 34)],
                  out0=(46, 204, 120), out1=(20, 160, 100), inn=(34, 44, 42), accent=(70, 220, 150),
                  sub=(130, 150, 144), tin=(140, 160, 154), tout=(226, 255, 238)),
    "pink": dict(nav=(24, 20, 26), wall=[(70, 24, 56), (40, 22, 62), (76, 30, 48), (30, 26, 58)],
                 out0=(255, 102, 170), out1=(222, 64, 150), inn=(44, 38, 48), accent=(255, 130, 190),
                 sub=(156, 140, 156), tin=(166, 150, 166), tout=(255, 232, 244)),
    "mono": dict(nav=(16, 16, 18), wall=[(28, 28, 32), (20, 22, 28), (34, 32, 36), (18, 20, 24)],
                 out0=(40, 140, 255), out1=(10, 110, 245), inn=(44, 44, 48), accent=(60, 150, 255),
                 sub=(140, 140, 148), tin=(150, 150, 158), tout=(232, 242, 255)),
})

HIST = [
    [("out", "you on tonight?", "8:58"), ("in", "after 9", "9:02"), ("out", "bet 👍", "9:03")],
    [("in", "u still up?", "11:40"), ("out", "yeah why", "11:41")],
    [("out", "where are u", "7:12"), ("in", "in the city lol", "7:15"), ("out", "omw 🎮", "7:16")],
    [("in", "did u finish the taxi job", "6:02"), ("out", "almost", "6:05")],
]
L.T["en"] = dict(
    typing="typing…", online="online", today="Today", hist=HIST[0], msg="Message", copied="Code copied", time="9:47",
    contacts=[("Jake", (255, 138, 76), (232, 70, 98)), ("bro 🎮", (92, 170, 255), (110, 92, 255)),
              ("Mia", (255, 120, 170), (190, 80, 255)), ("Tyler", (70, 210, 160), (40, 150, 210)),
              ("Emma ✨", (255, 190, 70), (255, 120, 60)), ("cousin Ray", (120, 200, 255), (60, 120, 230)),
              ("Chris", (160, 160, 175), (90, 90, 112)), ("sis", (255, 160, 120), (240, 90, 120))],
)

CHATS = [
    [("in", "you play onestate right?"), ("out", "yeah why"), ("in", "type this before they patch it 🤫"), ("code",),
     ("copy",), ("banner",), ("out", "WAIT"), ("out", "$10,000??? 😭")],
    [("in", "don't tell anyone i sent this"), ("code",), ("copy",), ("out", "what is it"), ("in", "just try it 💀"),
     ("banner",), ("out", "BRO IT WORKED 😭")],
    [("in", "yo"), ("in", "code for onestate 👇"), ("code",), ("copy",), ("out", "if this is a prank…"), ("banner",),
     ("out", "OK I'M RICH 😭")],
    [("out", "any onestate codes?"), ("in", "here. keep it quiet 🤫"), ("code",), ("copy",), ("banner",),
     ("out", "NO WAY"), ("in", "told you lol")],
    [("in", "someone dropped this in the server"), ("in", "they deleted it already"), ("code",), ("copy",),
     ("banner",), ("out", "$10,000 just landed 😳")],
    [("in", "still grinding the mechanic job?"), ("out", "yeah 💀"), ("in", "stop. type this"), ("code",), ("copy",),
     ("banner",), ("out", "I'M QUITTING 😭")],
    [("in", "check onestate rn"), ("code",), ("copy",), ("out", "what's this for"), ("in", "trust me"), ("banner",),
     ("out", "WHAT 😭😭")],
    [("in", "my cousin works there lol"), ("in", "use this"), ("code",), ("copy",), ("banner",), ("out", "HOW 😳"),
     ("in", "don't ask 🤫")],
]
TITLES = [
    "MY FRIEND SENT ME|A ONESTATE CODE 😳", "HE SAID “DON'T|SHARE THIS” 🤫", "TESTING THE CODE|MY COUSIN SENT 👀",
    "DOES THIS CODE|ACTUALLY WORK?? 😳", "BRO GATEKEPT THIS|CODE FOR A MONTH", "THE GROUP CHAT|CAME IN CLUTCH 😭",
    "SHE SENT A CODE|AND WENT OFFLINE 💀", "I ALMOST IGNORED|THIS TEXT…", "NEVER LEAVING MY|FRIEND ON READ AGAIN",
    "POV: YOUR BROTHER|KNOWS THE CODE", "TRYING IT BEFORE|THEY PATCH IT 👀", "THE 3AM TEXT THAT|CHANGED EVERYTHING",
]
MUSIC = [ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / n for n in
         ("phonk_633169.mp3", "trap_512482.mp3", "trap_591318.mp3", "trap_623043.mp3", "drill_438398.mp3",
          "house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3", "funk_527077.mp3",
          "funk_614901.mp3", "hiphop_525029.mp3", "hiphop90s_617537.mp3")]
LOGO = ROOT / "downloads" / "2188" / "promo" / "New Logo" / "Copy of logo_shield_color_2048.png"


# ───────────────────────── переписка: события ─────────────────────────
def r30(t: float) -> int:
    return round(t * FPS)


def timeline(chat: list) -> tuple[list[dict], int, int, float]:
    """→ (сообщения, кадр нажатия на код, кадр баннера, конец). Свои сообщения сначала набираются в поле."""
    t, ev, prev = 0.40, [], None
    copy_f = banner_f = -999
    for m in chat:
        kind = m[0]
        if kind in ("in", "code"):
            ty = 0.50 if kind == "code" else (0.40 if prev != "in" else 0.30)
            ev.append(dict(kind=kind, text=m[1] if kind == "in" else "", typing=(r30(t), r30(t + ty)), field=None,
                           f=r30(t + ty)))
            t += ty + (0.42 if kind == "code" else 0.24 + 0.011 * len(m[1]))
        elif kind == "out":
            tt = 0.18 + 0.010 * len(m[1])
            ev.append(dict(kind="out", text=m[1], typing=None, field=(r30(t), r30(t + tt)), f=r30(t + tt + 0.06)))
            t += tt + 0.06 + 0.24 + 0.007 * len(m[1])
        elif kind == "copy":
            copy_f = r30(t)
            t += 0.70
        elif kind == "banner":
            banner_f = r30(t)
            t += 0.80
        prev = kind
    return ev, copy_f, banner_f, t


def banner_img() -> Image.Image:
    """Уведомление iOS от OneState поверх экрана (тёмное стекло, иконка-щит, зелёная сумма)."""
    bw, bh = 740, 168
    im = L.rrect((bw, bh), 40, (36, 36, 40, 246))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, bw - 1, bh - 1), 40, outline=(255, 255, 255, 30), width=2)
    ic = 92
    icon = Image.fromarray(L.vgrad(ic, ic, (40, 44, 60), (14, 16, 24)), "RGB").convert("RGBA")
    icon.putalpha(L.rrect((ic, ic), 22, (255, 255, 255, 255)).getchannel("A"))
    lg = Image.open(LOGO).convert("RGBA")
    lg = lg.crop(lg.getbbox())
    s = 70 / max(lg.size)
    lg = lg.resize((max(1, round(lg.width * s)), max(1, round(lg.height * s))), Image.Resampling.LANCZOS)
    icon.alpha_composite(lg, ((ic - lg.width) // 2, (ic - lg.height) // 2))
    im.alpha_composite(icon, (24, (bh - ic) // 2))
    d = ImageDraw.Draw(im)
    x = 24 + ic + 22
    f1, f2, f3 = L.fnt(str(L.F_SEMI), 31), L.fnt(str(L.F_MED), 31), L.fnt(str(L.F_REG), 29)
    d.text((x, 52), "OneState", font=f1, anchor="ls", fill=(255, 255, 255))
    d.text((bw - 28, 52), "now", font=L.fnt(str(L.F_REG), 26), anchor="rs", fill=(160, 160, 168))
    L.text_at(im, x, 96, "Promo code activated ✅", f2, (255, 255, 255))
    d.text((x, 138), "+$10,000", font=L.fnt(str(L.F_BOLD), 29), anchor="ls", fill=(64, 222, 120))
    d.text((x + L.fnt(str(L.F_BOLD), 29).getlength("+$10,000 "), 138), "added to your balance", font=f3, anchor="ls",
           fill=(200, 200, 208))
    return im


def chat_frames(ph, chat: list, hist: list):
    """RGB-кадры ЭКРАНА телефона (SW_×SH_) на все NF кадров (как build_2521_leak.chat_frames + баннер); корпус —
    статичная картинка phone_body() поверх в ffmpeg (скруглённые углы экрана закрывает рамка)."""
    LL = ph.L
    ev, copy_f, banner_f, _ = timeline(chat)
    hist = [dict(kind=k_, text=t_, tm=tm_, f=-99) for k_, t_, tm_ in hist]
    ban = banner_img()
    last_key, last = None, None
    SW_, CH0, CH1, INP = L.SW_, L.CH0, L.CH1, L.INP
    for f in range(NF):
        vis = [e for e in ev if e["f"] <= f]
        typing = next((e for e in ev if e["typing"] and e["typing"][0] <= f < e["typing"][1]), None)
        fe = next((e for e in ev if e["field"] and e["field"][0] <= f < e["f"]), None)
        field = ""
        if fe:
            n = len(fe["text"])
            p = min(1.0, (f - fe["field"][0] + 1) / max(1, fe["field"][1] - fe["field"][0]))
            field = fe["text"][:max(1, round(n * p))]
        status = LL["typing"] if typing else LL["online"]
        newest = vis[-1] if vis and f - vis[-1]["f"] < 8 else None
        tph = (f - f % 2) % 25 if typing else -1
        hl = f - copy_f if 0 <= f - copy_f < 10 else -1
        tf = f - copy_f - 3
        toast = tf if 0 <= tf < 34 else -1                       # «скопировано» ~1,1 с и исчезает
        bf = f - banner_f
        bn = min(bf, 12) if bf >= 0 else -1
        key = (len(vis), (f - newest["f"]) if newest else -1, status, tph, hl, toast, bn, field)
        if key == last_key:
            yield last
            continue
        scr = ph.wall.copy()
        items = hist + vis
        if typing:
            items = items + [dict(kind="typing", f=-99)]
        sides = ["out" if e["kind"] == "out" else "in" for e in items]
        y = CH1
        code_pos = None
        for idx in range(len(items) - 1, -1, -1):
            e = items[idx]
            side = sides[idx]
            tail = idx == len(items) - 1 or sides[idx + 1] != side
            b = ph.typing(tph) if e["kind"] == "typing" else ph.bubble(e["kind"], e.get("text", ""), e.get("tm", ""), tail)
            gap = 6 if idx + 1 < len(items) and sides[idx + 1] == side else 16
            if idx == len(items) - 1:
                gap = 0
            y -= gap
            p = 1.0
            if newest is not None and e is newest:
                p = min(1.0, (f - e["f"] + 1) / 7)
            hgt = b.height * L.ease_out(p)
            if y - hgt + b.height < CH0 - 20:
                break
            bb = b
            if p < 1.0:
                s = 0.72 + 0.28 * L.ease_back(p)
                bb = b.resize((max(1, round(b.width * s)), max(1, round(b.height * s))), Image.Resampling.BICUBIC)
                a = np.asarray(bb).copy()
                a[..., 3] = (a[..., 3] * min(1.0, p * 1.6)).astype(np.uint8)
                bb = Image.fromarray(a, "RGBA")
            if e["kind"] == "code" and hl >= 0:
                s = 0.965 + 0.035 * min(1.0, abs(hl - 3) / 3) if hl < 7 else 1.0
                bb = bb.resize((round(bb.width * s), round(bb.height * s)), Image.Resampling.BICUBIC)
                a = np.asarray(bb).copy()
                lift = (1 - hl / 10) * 0.16
                a[..., :3] = np.clip(a[..., :3] * (1 - lift) + 255 * lift, 0, 255).astype(np.uint8)
                bb = Image.fromarray(a, "RGBA")
            x = SW_ - 14 - bb.width if side == "out" else 14
            yy = round(y - bb.height + (b.height - bb.height) / 2) if p >= 1.0 else round(y - bb.height)
            if yy > -bb.height:
                scr.alpha_composite(bb, (x, yy))
            if e["kind"] == "code":
                code_pos = (x + bb.width - 52, yy + bb.height * 0.40)
            y -= hgt
        if hl >= 0 and code_pos:
            rr = round(34 - hl * 1.2)
            tp = L.touch_img(rr)
            a = np.asarray(tp).copy()
            a[..., 3] = (a[..., 3] * (1 - max(0, hl - 5) / 5)).astype(np.uint8)
            scr.alpha_composite(Image.fromarray(a, "RGBA"), (round(code_pos[0] - tp.width / 2),
                                                               round(code_pos[1] - tp.height / 2)))
        scr.alpha_composite(ph.top(status), (0, 0))
        scr.alpha_composite(ph.bottom(field), (0, INP))
        if toast >= 0:
            p = L.ease_out((toast + 1) / 8) * (1 - L.ease_out(max(0, toast - 26) / 7))
            ft = L.fnt(str(L.F_MED), 28)
            txt = LL["copied"]
            bw = int(ft.getlength(txt) + 104)
            tb = L.rrect((bw, 72), 22, (16, 16, 18, round(238 * p)))

            def ic(d, k, p=p):
                d.ellipse((0, 0, 34 * k - 1, 34 * k - 1), outline=(255, 255, 255, round(255 * p)), width=3 * k)
                d.line((9 * k, 17 * k, 15 * k, 23 * k), fill=(255, 255, 255, round(255 * p)), width=3 * k)
                d.line((15 * k, 23 * k, 25 * k, 11 * k), fill=(255, 255, 255, round(255 * p)), width=3 * k)
            tb.alpha_composite(L.ss_draw((34, 34), ic), (28, 19))
            ImageDraw.Draw(tb).text((76, 37), txt, font=ft, anchor="lm", fill=(255, 255, 255, round(255 * p)))
            scr.alpha_composite(tb, ((SW_ - bw) // 2, CH0 + 22 - round((1 - p) * 14)))
        if bn >= 0:                                              # баннер выезжает сверху экрана и остаётся
            p = L.ease_back(min(1.0, (bn + 1) / 12))
            yb = round(-ban.height + (ban.height + BAN_Y) * p)
            scr.alpha_composite(ban, ((SW_ - ban.width) // 2, yb))
        last_key, last = key, scr.convert("RGB").tobytes()
        yield last


# ───────────────────────── статичные слои ─────────────────────────
def lpath(name: str) -> Path:
    PREP.mkdir(parents=True, exist_ok=True)
    return PREP / name


@functools.lru_cache(maxsize=None)
def card_layers(lay: str) -> tuple[Path, Path]:
    """Маска скругления карточки игры + её тень (PNG)."""
    c = LAY[lay]
    mp, sp = lpath(f"mask_{lay}.png"), lpath(f"shadow_{lay}.png")
    if not mp.exists():
        k = 3
        m = Image.new("L", (c["w"] * k, c["h"] * k), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, c["w"] * k - 1, c["h"] * k - 1), max(1, c["r"]) * k, fill=255)
        m.resize((c["w"], c["h"]), Image.Resampling.LANCZOS).save(mp)
    if not sp.exists():
        s = Image.new("RGBA", (c["w"] + 160, c["h"] + 160), (0, 0, 0, 0))
        ImageDraw.Draw(s).rounded_rectangle((80, 96, c["w"] + 80, c["h"] + 96), max(1, c["r"]), fill=(0, 0, 0, 190))
        s.filter(ImageFilter.GaussianBlur(28)).save(sp)
    return mp, sp


@functools.lru_cache(maxsize=None)
def phone_fx() -> tuple[Path, Path]:
    """Тень телефона (поверх игры — телефон «лежит» на карточке) и затемнение низа кадра."""
    sp, fp = lpath("phone_shadow.png"), lpath("fade.png")
    if not sp.exists():
        s = Image.new("L", (W, H), 0)
        ox0, oy0 = L.PX + L.SX_ - L.BZ - L.BD, L.PY + L.SY_ - L.BZ - L.BD
        ImageDraw.Draw(s).rounded_rectangle((ox0 + 8, oy0 - 10, ox0 + L.SW_ + 2 * (L.BZ + L.BD) - 8, H + 300),
                                            L.SRAD + L.BZ + L.BD, fill=255)
        s = s.filter(ImageFilter.GaussianBlur(40)).point(lambda v: int(v * 0.80))
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        im.putalpha(s)
        im.crop((0, SCR_Y - 200, W, H)).save(sp)
    if not fp.exists():
        y = np.arange(H, dtype=np.float32)
        a = np.clip((y - FADE_Y0) / (FADE_Y1 - FADE_Y0), 0, 1) ** 1.3 * 0.93
        col = np.zeros((H, W, 4), np.uint8)
        col[..., 3] = (a * 255).astype(np.uint8)[:, None]
        Image.fromarray(col, "RGBA").crop((0, FADE_Y0, W, H)).save(fp)
    return sp, fp


@functools.lru_cache(maxsize=None)
def phone_body() -> Path:
    p = lpath("phone_body.png")
    if not p.exists():
        L.phone_frame().save(p)
    return p


def title_layer(ti: int) -> tuple[Path, int, int]:
    txt = TITLES[ti]
    return R.cached_layer(f"2373|title|{txt}|{CAP_CY}", lambda: L.cap_layer(txt, CAP_CY, 66, maxh=170), txt[:30])


@functools.lru_cache(maxsize=None)
def money_layer() -> tuple[Path, int, int]:
    """«+$10,000» зелёным поверх игры (как начисление в игре): чёрная обводка + мягкая тень, без плашки."""
    p = lpath("money.png")
    f = R.font(118, R.F_BLACK)
    txt = "+$10,000"
    tw_ = f.getlength(txt)
    im = Image.new("RGBA", (int(tw_) + 80, 190), (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((40, 150), txt, font=f, anchor="ls", fill=(0, 0, 0, 200), stroke_width=10,
                            stroke_fill=(0, 0, 0, 200))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(im).text((40, 146), txt, font=f, anchor="ls", fill=(80, 232, 120), stroke_width=9,
                            stroke_fill=(6, 40, 16))
    im = im.crop(im.getbbox())
    if not p.exists():
        im.save(p)
    return p, im.width, im.height


# ───────────────────────── план кусков игры ─────────────────────────
def plan_segs(rng: random.Random, planner, zmax: float = 1.35) -> list[dict] | None:
    """2–3 куска из разных записей; кадр игры 1,2 : 1, зум 1,0–1,35 от центра окна (правило ≤ 1,35)."""
    k = rng.choice([2, 3, 3])
    cuts = sorted(rng.uniform(0.3, 0.7) for _ in range(k - 1)) if k == 2 else \
        sorted([rng.uniform(0.28, 0.38), rng.uniform(0.62, 0.72)])
    bounds = [0.0] + [c * DUR for c in cuts] + [DUR]
    segs, last = [], None
    weights = [s["dur"] * B.src_weight(s["path"]) for s in planner.srcs]
    for i in range(k):
        dur = bounds[i + 1] - bounds[i]
        for _ in range(700):
            s = rng.choices(planner.srcs, weights)[0]
            if s["path"] == last or s["dur"] < dur + 0.9:
                continue
            t0 = s.get("lo", 0.0) + rng.uniform(0.4, s["dur"] - dur - 0.4)
            hmax = min(s["h"], s["w"] / ASPECT)
            z = rng.uniform(1.0, zmax)
            ch = hmax / z
            cw = ch * ASPECT
            x = rng.uniform(0, s["w"] - cw)
            y = rng.uniform(0, s["h"] - ch)
            crop = (round(x), round(y), round(cw), round(ch))
            if planner.free(s["path"], t0, t0 + dur, crop):
                segs.append(dict(src=s["path"], t0=round(t0, 3), dur=round(dur, 4), crop=crop, z=round(z, 3)))
                last = s["path"]
                break
        else:
            return None
    return segs


def make_job(n: int, tag: str, seed, planner) -> dict | None:
    rng = random.Random(f"{seed}-{tag}-{n}")
    segs = plan_segs(rng, planner)
    if segs is None:
        return None
    planner.take(segs)
    off = 0 if tag == "tt" else 4
    return dict(n=n, tag=tag, segs=segs, lay=("card", "band", "card")[(n + off) % 3],
                chat=(n - 1 + off) % len(CHATS), title=((n - 1) // len(CHATS) * 5 + n + off) % len(TITLES),
                theme=rng.choice(list(L.THEMES)), contact=rng.randrange(len(L.T["en"]["contacts"])),
                hist=rng.randrange(len(HIST)), music=rng.choice(MUSIC).relative_to(ROOT).as_posix(),
                mss=round(rng.uniform(4, 40), 2), money_x=rng.randint(-60, 60), seed=f"{seed}-{tag}-{n}")


def out_dir(tag: str, total: int) -> Path:
    return ROOT / "output" / f"{ID}_onestate_{CODE}_{tag.upper()}_{total}"


# ───────────────────────── звук ─────────────────────────
def audio(job: dict, dest: Path) -> None:
    n = NF * R.SR // FPS
    t = np.arange(n, dtype=np.float32) / R.SR
    mu = R.load_audio(ROOT / job["music"], job["mss"], DUR)
    mu *= 10 ** ((-19.0 - R.lufs(mu)) / 20)
    mu *= np.minimum(np.clip(t / 0.15, 0, 1), np.clip((DUR - t) / 0.6, 0, 1))[:, None]
    ev, copy_f, banner_f, _ = timeline(CHATS[job["chat"]])
    hits = [(R.POP[0 if e["kind"] != "out" else 1], e["f"] / FPS, 0.4, -21.0 if e["kind"] != "out" else -24.0) for e in ev]
    hits.append((R.POP[1], copy_f / FPS, 0.4, -20.0))
    sfx = np.zeros_like(mu)
    for path, t_, ln, db in hits:
        s_ = R.load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - R.loud_db(s_)) / 20)
        i0 = max(0, int(t_ * R.SR))
        k = min(len(s_), n - i0)
        if k > 0:
            sfx[i0:i0 + k] += s_[:k]
    kc = B._coin("kaching")                                        # «ка-чинг» на баннере + монетки
    kc = kc * 10 ** ((-17.0 - R.loud_db(kc)) / 20)
    i0 = int((banner_f / FPS + 0.05) * R.SR)
    k = min(len(kc), n - i0)
    if k > 0:
        sfx[i0:i0 + k] += kc[:k]
    rng = random.Random(job["seed"])
    tc = banner_f / FPS + 0.12
    while tc < banner_f / FPS + 0.85:
        c = B._coin("clink") * rng.uniform(0.25, 0.4)
        i0 = int(tc * R.SR)
        k = min(len(c), n - i0)
        if k > 0:
            sfx[i0:i0 + k] += c[:k]
        tc += rng.uniform(0.08, 0.12)
    mix = mu + sfx
    fo = int(0.35 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ───────────────────────── сборка ─────────────────────────
PROXY = WORK / "proxy"
_PX: dict = {}


def src_input(sg: dict) -> tuple[Path, tuple]:
    """Облегчённая копия исходника (proxy_2373.py: 1080p 30 к/с, ключ каждые 15 кадров), если готова; кроп плана —
    в пиксели копии. Нет копии — исходник как есть."""
    if sg["src"] not in _PX:
        px = PROXY / sg["src"].replace("/", "__")
        m = px.with_suffix(".json")
        if not (px.exists() and m.exists()):
            return ROOT / sg["src"], tuple(sg["crop"])
        _PX[sg["src"]] = (px, json.loads(m.read_text(encoding="utf-8")))
    px, m = _PX[sg["src"]]
    kx, ky = m["w"] / m["sw"], m["h"] / m["sh"]
    x, y, w, h = sg["crop"]
    x2, y2 = round(x * kx) // 2 * 2, round(y * ky) // 2 * 2
    w2 = min(round(w * kx), m["w"] - x2) // 2 * 2
    h2 = min(round(h * ky), m["h"] - y2) // 2 * 2
    return px, (x2, y2, w2, h2)


def build(job: dict, dest: Path) -> None:
    from core.gpu_slots import gpu_slot
    tmpd = dest.parent / f".{dest.stem}_tmp"
    tmpd.mkdir(parents=True, exist_ok=True)
    wav = tmpd / "a.wav"
    audio(job, wav)
    c = LAY[job["lay"]]
    cw, ch = c["w"], c["h"]
    mp, sp = card_layers(job["lay"])
    psh, pfd = phone_fx()
    tl = title_layer(job["title"])
    mo = money_layer()
    ev, copy_f, banner_f, _ = timeline(CHATS[job["chat"]])
    tb = banner_f / FPS + 0.10
    mx = (W - mo[1]) // 2 + job["money_x"]
    my = c["y"] + min(ch, SCR_Y - c["y"]) - 150 - mo[2]                 # над телефоном, на игре
    bounds, acc = [0], 0.0
    for sg in job["segs"]:
        acc += sg["dur"]
        bounds.append(round(acc * FPS))
    bounds[-1] = NF
    nfr = [bounds[i + 1] - bounds[i] for i in range(len(job["segs"]))]
    args = ["ffmpeg", "-v", "error", "-y"]
    for sg in job["segs"]:
        src, crop = src_input(sg)
        gi = G.gpu_input(src, crop=crop, resize=(cw, ch), ss=max(0.0, sg["t0"] - 1 / FPS))
        args += gi[:2] + ["-surfaces", "6"] + gi[2:]                 # меньше видеопамяти на распаковщик → больше сборок
    k = len(job["segs"])
    ph = L.Phone(L.THEMES[job["theme"]], "en", L.T["en"]["contacts"][job["contact"]], CODE)
    args += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L.SW_}x{L.SH_}", "-r", str(FPS), "-i", "pipe:0",
             "-i", str(mp), "-i", str(sp), "-i", str(psh), "-i", str(pfd), "-i", str(tl[0]), "-i", str(mo[0]),
             "-i", str(phone_body()), "-i", str(wav)]
    iP, iM, iS, iPS, iF, iT, iMo, iBd, iA = range(k, k + 9)
    slide = "70*pow(max(0\\,1-(n+1)/10)\\,3)"                       # телефон въезжает снизу за 10 кадров
    fl = []
    for i, sg in enumerate(job["segs"]):
        fl.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={FPS}:round=near,trim=start_frame=1:end_frame={nfr[i] + 1},"
                  f"setpts=PTS-STARTPTS,format=yuv420p,setsar=1[g{i}]")
    fl.append("".join(f"[g{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,settb=1/{FPS},setpts=N,split[ga][gb]")
    # фон — та же игра, размытая и темнее (на весь кадр)
    fl.append(f"[gb]scale=-2:240:flags=area,crop=136:240,gblur=sigma=7,eq=brightness=-0.16:saturation=1.15,"
              f"scale={W}:{H}:flags=bicubic,setsar=1,format=yuv420p[bg]")
    if c["r"] > 0:
        fl.append(f"[{iM}:v]format=gray,loop=loop={NF - 1}:size=1:start=0,setpts=N/{FPS}/TB[mk]")
        fl.append(f"[ga]format=yuva420p[ga2];[ga2][mk]alphamerge[card]")
        fl.append(f"[bg][{iS}:v]overlay={c['x'] - 80}:{c['y'] - 80}[b0];[b0][card]overlay={c['x']}:{c['y']}:format=auto[b1]")
    else:
        fl.append(f"[bg][ga]overlay={c['x']}:{c['y']}[b1]")
    fl.append(f"[{iT}:v]format=rgba[tt];[b1][tt]overlay={tl[1]}:{tl[2]}[b2]")
    fl.append(f"[{iMo}:v]format=rgba,loop=loop={NF - 1}:size=1:start=0,setpts=N/{FPS}/TB,"
              f"fade=t=in:st={tb:.3f}:d=0.18:alpha=1,fade=t=out:st={tb + 1.9:.3f}:d=0.35:alpha=1[mo]")
    fl.append(f"[b2][mo]overlay=x={mx}:y='{my}+46*pow(max(0\\,1-(t-{tb:.3f})/0.35)\\,3)':eval=frame:"
              f"enable='between(t,{tb:.3f},{tb + 2.3:.3f})'[b3]")
    fl.append(f"[b3][{iPS}:v]overlay=0:{SCR_Y - 200}[b4];[{iP}:v]format=yuv420p[scr];"
              f"[b4][scr]overlay={L.PX + L.SX_}:'{L.PY + L.SY_}+{slide}':eval=frame[b4b];"
              f"[b4b][{iBd}:v]overlay={L.PX}:'{L.PY}+{slide}':eval=frame:format=auto[b5];"
              f"[b5][{iF}:v]overlay=0:{FADE_Y0},trim=end_frame={NF},format=yuv420p[v]")
    args += ["-filter_complex", ";".join(fl), "-map", "[v]", "-map", f"{iA}:a", "-r", str(FPS), "-frames:v", str(NF),
             "-t", f"{DUR}"]
    args += G.NVENC + R.LOUD + G.CLEAN
    tmp = dest.with_name(dest.stem + ".part.mp4")
    args += [str(tmp)]
    err: list = []
    # кадры экрана — ДО слота (в памяти только уникальные, повторы — тот же объект): слот = сессия NVENC (на GeForce
    # их ≤ 8), её держим только пока ffmpeg собирает, а не пока Python рисует чат (замер 21.12: 12 слотов →
    # «OpenEncodeSessionEx failed», 8 слотов по ~30 с → потолок ~17 роликов/мин)
    frames = list(chat_frames(ph, CHATS[job["chat"]], HIST[job["hist"]]))
    with gpu_slot():
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

        def drain():
            err.append(p.stderr.read())
        th = threading.Thread(target=drain, daemon=True)
        th.start()
        try:
            for fr in frames:
                p.stdin.write(fr)
            p.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        rc = p.wait()
        th.join(5)
    shutil.rmtree(tmpd, ignore_errors=True)
    if rc != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg код {rc}: " + (err[0] if err else b"").decode("utf-8", "replace")[-1500:])
    tmp.replace(dest)


def check(path: Path) -> list:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf", "scale=54:96", "-f",
                          "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if not raw:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=54:96", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    bad = list(G.bad_frames_arr(fr))
    if len(fr) != NF:
        bad.append(f"кадров {len(fr)} вместо {NF}")
    return bad


B.make_job, B.out_dir, B.build, B.check = make_job, out_dir, build, check
_prog0 = B.prog
B.prog = lambda stage, done, total: _prog0(stage.replace("1701 OneState код", "2373 OneState США"), done, total)


def ensure_sources() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    s = WORK / "sources.json"
    if not s.exists():
        shutil.copy2(WORK / "sources_1864.json", s)


def test(k: int = 8) -> None:
    ensure_sources()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    planner = B.Planner(B.sources(), WORK / "used_test.json")
    planner.used = {}
    jobs = []
    for n in range(1, k + 1):
        j = make_job(n, "tt" if n % 2 else "yt", 777, planner)
        j["chat"] = (n - 1) % len(CHATS)
        j["title"] = (n * 3) % len(TITLES)
        j["theme"] = list(L.THEMES)[(n - 1) % len(L.THEMES)]
        j["lay"] = ("card", "band")[n % 2]
        jobs.append(j)
    for j in jobs:
        _, _, _, end = timeline(CHATS[j["chat"]])
        assert end <= 8.6, (j["chat"], end)

    def one(j):
        dest = out / f"2373_t{j['n']}_{j['lay']}_{j['theme']}.mp4"
        t = time.time()
        build(j, dest)
        return dest, time.time() - t, B.check(dest)

    with ThreadPoolExecutor(4) as ex:
        for j, (dest, dt, bad) in zip(jobs, ex.map(one, jobs)):
            print(dest.name, f"{dt:.1f} с", "брак:", bad[:3], TITLES[j["title"]], flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--seed", type=int, default=23730)
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    if a.test:
        test()
    if a.batch:
        ensure_sources()
        print("эта машина собрала", B.batch(a.tt, a.yt, a.seed, a.jobs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
