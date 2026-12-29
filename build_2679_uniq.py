#!/usr/bin/env python3
"""POST-2679 «Уник» · 7 анимационных историй (инстаграм loudhistorytv, 58 с, вшитые субтитры, без диктора — только музыка)
× 10 концепций перемонтажа = 70 роликов. ТЗ: «Зауникалить качественно ролики, где-то перемонтировать самостоятельно».

Что меняется в каждой версии (см. память reference-copy-detection: кроп/цвет/скорость площадки узнают — нужны новая
раскладка, новая структура и новый звук):
  * раскладка — 9 разных положений кадра на холсте (слева/центр/справа × верх/середина/низ, масштаб 0,80–0,86): субтитры
    исходника почти во всю ширину (3–97 %), зум их режет, поэтому кадр только уменьшаем; каждая раскладка со своей графикой;
  * структура — финал вперёд, части 1 и 2, короткая версия, главы, ускорение с таймером, реакции, карточки в конце;
  * звук — музыка исходника (чужие треки) убрана целиком, вместо неё треки Pixabay без Content ID + звуки переходов.
Концепции: K01 финал вперёд · K02 карточка с названием и полосой прогресса · K03 часть 1 · K04 часть 2 с «Previously» ·
K05 короткая версия ~30 с · K06 три главы · K07 вопрос-хук · K08 ускоренная ×1,2 с обратным отсчётом · K09 документалка
(леттербокс, зерно, сепия, сериф) · K10 реакции + вопрос в конце.

Сборка: кадры исходника — в обычной памяти, склейка холста в torch на видеокарте, сырые кадры → NVENC (шаблон
build_inspoy_moveon_v2). Проверка: число кадров, чёрные/зелёные кадры, громкость; схожесть — dHash 16×16 каждого кадра,
порог 40 (как check_uniq_allframes) против оригинала и остальных версий того же ролика.

  python build_2679_uniq.py --test            # 10 концепций первого ролика → output/_work/2679/test
  python build_2679_uniq.py --batch           # все 70 → output/2679_loudhistory_70
  python build_2679_uniq.py --uniq <папка>    # только проверка схожести
"""
from __future__ import annotations

import argparse
import shutil
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401
from core import gpu_ffmpeg as G  # noqa: E402
from core import farm_node, hw  # noqa: E402

ID = "2679"
W, H, FPS = 1080, 1920, 30
SRC = ROOT / "downloads" / "ig7_src"
ANA = ROOT / "output" / "_work" / "ig7"
WORK = ROOT / "output" / "_work" / ID
OUT = ROOT / "output" / f"{ID}_loudhistory_70"
MUS = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
PROG = ROOT / "output" / "_work" / "_qa_progress"
DEV = torch.device(hw.device())
try:                                                       # ноутбук (Arc): нет нужной операции — склейка на процессоре
    if DEV.type != "cuda":                                 # на ПК не трогаем видеокарту до очереди (память может быть занята)
        F.interpolate(torch.zeros(1, 3, 8, 8, device=DEV), size=(12, 12), mode="bicubic", align_corners=False)
        F.adaptive_avg_pool2d(torch.zeros(1, 1, 32, 34, device=DEV), (16, 17))
except Exception:                                          # noqa: BLE001
    DEV = torch.device("cpu")
F_BEBAS = ROOT / "fonts" / "bebas" / "BebasNeue-Regular.ttf"
F_TT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans36pt-Black.ttf"
F_SERIF = ROOT / "fonts" / "playfair" / "georgiab.ttf"
F_SERIF_I = ROOT / "fonts" / "playfair" / "georgiai.ttf"
F_EMOJI = ROOT / "fonts" / "playfair" / "seguiemj.ttf"
AMBER, WHITE, INK = (255, 186, 40), (255, 255, 255), (14, 14, 18)
SAFE = (140, 200, 940, 1540)                              # core/safe_zones: 9:16
EPIC = ["trailer_576568", "trailer_627555", "drama_491632", "trailer_524357"]
BEAT = ["house_538759", "phonk_633169", "trap_512482", "house_614889", "trap_591318", "house_618587", "trap_623043", "drill_438398"]
SOFT = ["piano_508963", "sadpiano_575883"]

T2 = {"bell": ["THE WOMAN WHO BECAME", "A FOG BELL"], "ferry": ["THE CAPTAIN WHO", "BECAME THE PLUG"],
      "ring": ["THE RING THAT", "TOOK HER FINGER"], "elephant": ["THE ELEPHANT WHO", "CLIMBED A CLIFF"],
      "croc": ["SHE FOUGHT A", "CROCODILE AT 12"], "dog": ["THE SMALLEST PUPPY", "SAVED HIM TWICE"],
      "nurse": ["THE PATIENT WHO", "SAVED NINE KIDS"]}
META = {
    "Dharee_u4-v": dict(
        slug="bell", title="THE WOMAN WHO BECAME A FOG BELL", sub="SAN FRANCISCO · 1906", doc=("The Fog Bell", "San Francisco, 1906"),
        hook=["WOULD YOU RING A BELL", "FOR 20 HOURS STRAIGHT?"],
        ch=[(0.0, "THE MACHINE BREAKS"), (13.75, "20 HOURS"), (24.75, "THE NAIL HAMMER")],
        teaser=(18.5, 21.5), split=24.75,
        keep=[(0, 2.75), (5.75, 10.75), (17.5, 21.75), (24.75, 31.5), (47.25, 55.0)],
        react=[(9.0, "BY HAND?!"), (19.5, "20 HOURS 😳"), (29.0, "A NAIL HAMMER…"), (48.0, "STILL THERE 🫡"), (53.5, "LEGEND")],
        endq=["COULD YOU", "DO IT?"]),
    "Dhbj-6puFPx": dict(
        slug="ferry", title="THE CAPTAIN WHO BECAME THE PLUG", sub="NEW YORK · 1870", doc=("The Ferry Captain", "New York, 1870"),
        hook=["HOW DO YOU STOP A SINKING", "FERRY FULL OF KIDS?"],
        ch=[(0.0, "THE CRASH"), (13.25, "THE HOLE"), (31.5, "ONE HOUR IN THE ICE")],
        teaser=(28.0, 31.0), split=27.25,
        keep=[(0, 2.75), (8.25, 16.75), (19.25, 23.5), (27.75, 31.5), (35.25, 40.0), (42.5, 45.0), (47.25, 51.75)],
        react=[(9.5, "OH NO"), (21.0, "WITH COATS?!"), (29.0, "HIS OWN BODY 😳"), (37.5, "A WHOLE HOUR ❄️"), (50.5, "WHAT A MAN 🫡")],
        endq=["WOULD YOU", "HAVE STAYED?"]),
    "DhcKssEuP1X": dict(
        slug="ring", title="THE RING THAT TOOK HER FINGER", sub="NEW YORK · 1947", doc=("The Radioactive Ring", "New York, 1947"),
        hook=["WHAT IF YOUR RING WAS", "SLOWLY POISONING YOU?"],
        ch=[(0.0, "THE RING"), (19.75, "16 YEARS LATER"), (35.25, "WHERE THE GOLD CAME FROM")],
        teaser=(27.75, 30.25), split=30.25,
        keep=[(0, 5.75), (8.25, 13.75), (24.75, 32.75), (43.0, 47.25), (51.5, 53.5), (56.0, 58.3)],
        react=[(4.5, "SO PRETTY 💍"), (9.5, "WAIT…"), (28.5, "RADIOACTIVE?! ☢️"), (41.0, "1 IN 1,000 😳"), (57.0, "THE IRONY…")],
        endq=["WOULD YOU GET", "YOURS TESTED?"]),
    "DhdTGb9uj8S": dict(
        slug="elephant", title="THE ELEPHANT WHO CLIMBED A CLIFF", sub="BURMA · 1944", doc=("Bandoola", "Burma, 1944"),
        hook=["CAN AN ELEPHANT CLIMB", "A 270-FOOT CLIFF?"],
        ch=[(0.0, "NO WAY OUT"), (15.0, "THE STAIRS"), (33.75, "THE CLIMB")],
        teaser=(33.75, 36.5), split=33.75,
        keep=[(0, 5.75), (9.5, 18.75), (22.5, 26.25), (33.75, 36.5), (44.0, 52.5), (54.5, 58.3)],
        react=[(4.5, "270 FEET?!"), (16.5, "STAIRS FOR ELEPHANTS 😳"), (24.0, "NO PRESSURE…"), (35.0, "GO BANDOOLA 🐘"), (50.5, "HE DID IT 🥹")],
        endq=["WOULD YOU", "GO FIRST?"]),
    "DhehsHIunbG": dict(
        slug="croc", title="SHE FOUGHT A CROCODILE AT 12", sub="AUSTRALIA · 1981", doc=("The Girl and the Crocodile", "Australia, 1981"),
        hook=["COULD A 12-YEAR-OLD BEAT", "A 12-FOOT CROCODILE?"],
        ch=[(0.0, "THE ATTACK"), (13.25, "UNDERWATER"), (30.25, "THE WAY HOME")],
        teaser=(38.25, 41.0), split=27.25,
        keep=[(0, 5.75), (8.25, 18.0), (23.0, 27.25), (30.25, 33.25), (38.25, 40.5), (45.0, 48.5), (55.25, 58.3)],
        react=[(4.0, "SHE'S 12?!"), (16.5, "NOT AGAIN 😱"), (26.0, "NO NO NO"), (39.5, "LET'S GOOO 💪"), (48.0, "SHE'S DRIVING?! 😳")],
        endq=["WOULD YOU", "HOLD ON?"]),
    "Dhf9fSsuDNl": dict(
        slug="dog", title="THE SMALLEST PUPPY SAVED HIM TWICE", sub="JAPAN", doc=("Tama", "A true story from Japan"),
        hook=["WHAT CAN THE SMALLEST", "PUPPY OF THE LITTER DO?"],
        ch=[(0.0, "BURIED ALIVE"), (17.5, "TWO YEARS LATER"), (45.0, "TOO SMALL, THEY SAID")],
        teaser=(30.25, 33.25), split=27.75,
        keep=[(0, 5.75), (8.25, 23.0), (30.25, 33.25), (45.0, 47.25), (54.0, 58.3)],
        react=[(6.5, "HER PAWS 😭"), (16.5, "GOOD GIRL 🐕"), (21.0, "AGAIN?!"), (31.5, "SHE NEVER QUITS"), (51.5, "SHE HAS STATUES 🥹")],
        endq=["WOULD YOUR DOG", "DO THIS?"]),
    "DhhF8lvuIk_": dict(
        slug="nurse", title="THE PATIENT WHO SAVED NINE KIDS", sub="NEW YORK · 1904", doc=("Mary McCann", "New York, 1904"),
        hook=["SICK WITH A FEVER — WOULD YOU", "SWIM TO A BURNING SHIP?"],
        ch=[(0.0, "THE BURNING SHIP"), (10.25, "INTO THE WATER"), (31.5, "ONE MORE")],
        teaser=(33.75, 36.5), split=31.5,
        keep=[(0, 6.0), (10.25, 12.25), (18.75, 22.0), (26.25, 28.25), (31.5, 36.5), (46.0, 50.75), (54.0, 58.3)],
        react=[(3.0, "WITH A FEVER?!"), (11.0, "A BABY 😭"), (20.0, "NO…"), (35.0, "AGAIN?! 😳"), (56.5, "A REAL HERO 🫡")],
        endq=["WOULD YOU", "GO BACK IN?"]),
}
KEYS = list(META)
KNAME = {1: "coldopen", 2: "card", 3: "part1", 4: "part2", 5: "short", 6: "chapters", 7: "hook", 8: "fast", 9: "doc", 10: "react"}
# раскладка: (ширина, высота, x0, y0, скругление) — 9 семейств «гориз. × верт.», все пары проверены метрикой
LAY = {1: (928, 1650, 76, 0, 30),        # центр-верх
       2: (866, 1540, 107, 380, 34),     # центр-низ, сверху название
       3: (928, 1650, 0, 134, 0),        # лево-середина
       4: (928, 1650, 0, 134, 0),        # (вторая половина истории — общих кадров с K03 нет)
       5: (928, 1650, 152, 134, 0),      # право-середина
       6: (928, 1650, 152, 0, 0),        # право-верх
       7: (908, 1614, 0, 306, 0),        # лево-низ, сверху хук
       8: (908, 1614, 172, 306, 0),      # право-низ, сверху таймер
       9: (864, 1536, 108, 192, 0),      # центр-середина, леттербокс
       10: (928, 1650, 0, 0, 0)}         # лево-верх
MINI = (670, 1192, 205, 380, 18)


# ───────────────────────────── графика (PIL, рисуем в 2× и уменьшаем) ─────────────────────────────
_FC: dict = {}


def font(p: Path, px: int) -> ImageFont.FreeTypeFont:
    k = (str(p), px)
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(p), px)
    return _FC[k]


def _is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF


def _runs(s: str) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for ch in s:
        if ch == "\ufe0f":
            continue
        e = _is_emoji(ch)
        if out and out[-1][1] == e and not e:
            out[-1] = (out[-1][0] + ch, e)
        else:
            out.append((ch, e))
    return out


def line_w(s: str, f, fe) -> float:
    return sum((fe if e else f).getlength(t) for t, e in _runs(s))


def text_img(lines: list[str], fp: Path, px: int, fills: list[tuple], stroke: int = 0, stroke_fill=(0, 0, 0),
             shadow: float = 0.6, lh: float = 1.04, maxw: int | None = None) -> Image.Image:
    """Строки по центру, свой цвет у каждой, обводка + мягкая тень; эмодзи — цветным шрифтом. maxw — ужимает кегль."""
    SS = 2
    while True:
        f, fe = font(fp, px * SS), font(F_EMOJI, int(px * SS * 0.86))
        ws = [line_w(s, f, fe) for s in lines]
        if maxw is None or max(ws) <= maxw * SS or px <= 24:
            break
        px -= 2
    asc, desc = f.getmetrics()
    lhp = int((asc + desc) * lh)
    pad = (stroke + 14) * SS
    cw, chh = int(max(ws)) + 2 * pad, lhp * len(lines) + 2 * pad
    im = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        x = (cw - ws[i]) / 2
        y = pad + i * lhp
        for t, e in _runs(s):
            if e:
                d.text((x, y + int(px * SS * 0.10)), t, font=fe, embedded_color=True)
                x += fe.getlength(t)
            else:
                d.text((x, y), t, font=f, fill=fills[min(i, len(fills) - 1)], stroke_width=stroke * SS, stroke_fill=stroke_fill)
                x += f.getlength(t)
    if shadow:
        a = im.split()[3].filter(ImageFilter.GaussianBlur(7 * SS))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * shadow)))
        base = Image.new("RGBA", im.size, (0, 0, 0, 0))
        base.alpha_composite(sh, (0, 4 * SS))
        base.alpha_composite(im)
        im = base
    return im.resize((cw // SS, chh // SS), Image.LANCZOS)


def vgrad(w: int, h: int, top: tuple, bot: tuple) -> Image.Image:
    t = np.linspace(0, 1, h)[:, None, None]
    a = np.array(top, np.float32)[None, None] * (1 - t) + np.array(bot, np.float32)[None, None] * t
    return Image.fromarray(np.repeat(a, w, 1).astype(np.uint8), "RGB")


def pill(text: str, px: int = 44, kind: str = "amber", maxw: int = 760) -> Image.Image:
    """Плашка-чип: янтарный градиент с тёмным текстом или тёмное стекло с белым текстом и янтарной чертой."""
    SS = 2
    while True:
        f, fe = font(F_BEBAS, px * SS), font(F_EMOJI, int(px * SS * 0.8))
        tw = line_w(text, f, fe)
        if tw <= (maxw - 60) * SS or px <= 26:
            break
        px -= 2
    asc, desc = f.getmetrics()
    padx, pady = int(px * 0.55) * SS, int(px * 0.22) * SS
    acc = int(px * 0.28) * SS if kind == "glass" else 0
    w, h = int(tw) + 2 * padx + acc, asc + desc + 2 * pady
    r = h // 2 if kind == "amber" else int(h * 0.28)
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    if kind == "amber":
        body = vgrad(w, h, (255, 214, 92), (246, 158, 14)).convert("RGBA")
        fill = INK
    else:
        body = vgrad(w, h, (34, 34, 40), (12, 12, 16)).convert("RGBA")
        fill = WHITE
    body.putalpha(m.point(lambda v: int(v * (1.0 if kind == "amber" else 0.86))))
    d = ImageDraw.Draw(body)
    if kind == "glass":
        d.rounded_rectangle((padx // 2, pady, padx // 2 + 5 * SS, h - pady), 3 * SS, fill=AMBER + (255,))
    else:
        hl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(hl).rounded_rectangle((3 * SS, 3 * SS, w - 3 * SS, h // 2), r, fill=(255, 255, 255, 50))
        body = Image.alpha_composite(body, hl)
        d = ImageDraw.Draw(body)
    x = padx + acc
    for t, e in _runs(text):
        if e:
            d.text((x, pady + int(px * SS * 0.12)), t, font=fe, embedded_color=True)
            x += fe.getlength(t)
        else:
            d.text((x, pady + int(px * SS * 0.04)), t, font=f, fill=fill)
            x += f.getlength(t)
    P = 22 * SS
    can = Image.new("RGBA", (w + 2 * P, h + 2 * P), (0, 0, 0, 0))
    sh = Image.new("RGBA", can.size, (0, 0, 0, 0))
    sm = Image.new("L", can.size, 0)
    sm.paste(m, (P, P + 6 * SS))
    sh.putalpha(sm.filter(ImageFilter.GaussianBlur(9 * SS)).point(lambda v: int(v * 0.55)))
    can.alpha_composite(sh)
    can.alpha_composite(body, (P, P))
    return can.resize((can.width // SS, can.height // SS), Image.LANCZOS)


def tone_of(frames: np.ndarray) -> tuple:
    """Тёмный оттенок фона из среднего цвета ролика."""
    m = frames[::40, ::16, ::16].reshape(-1, 3).mean(0)
    m = m / max(1.0, m.max()) * 255
    return tuple(float(x) for x in m)


def make_bg(tone: tuple, lay: tuple, k: int, v: dict, nch: list[float] | None = None) -> Image.Image:
    """Холст 1080×1920: тёмный градиент в тон ролика + тень под кадром + статичная графика концепции."""
    w, h, x0, y0, r = lay
    c1 = tuple(int(t * 0.16 + 8) for t in tone)
    c2 = tuple(int(t * 0.05 + 4) for t in tone)
    if k == 9:
        c1 = c2 = (0, 0, 0)
    g0 = np.asarray(vgrad(W, H, c1, c2), np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    glow = np.exp(-(((xx - (x0 + w / 2)) / 900) ** 2 + ((yy - 380) / 700) ** 2))[..., None]   # мягкое пятно в тон ролика
    g0 = g0 + glow * np.array(tone, np.float32)[None, None] * (0.0 if k == 9 else 0.10)
    g0 = g0 + np.random.default_rng(7).normal(0, 2.2, (H, W, 1)).astype(np.float32)
    bg = Image.fromarray(g0.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")
    d = ImageDraw.Draw(bg)
    if k != 9:
        sm = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sm).rounded_rectangle((x0 - 4, y0 + 10, x0 + w + 4, y0 + h + 22), r + 6, fill=255)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(sm.filter(ImageFilter.GaussianBlur(26)).point(lambda a: int(a * 0.7)))
        bg.alpha_composite(sh)
        d = ImageDraw.Draw(bg)
    cx = (SAFE[0] + SAFE[2]) // 2
    if k == 1:                                             # низ: янтарная черта
        d.rounded_rectangle((x0 + 40, y0 + h + 46, x0 + w - 40, y0 + h + 50), 2, fill=AMBER + (150,))
    if k == 2:                                             # сверху название в две строки
        t = text_img(T2[v["slug"]], F_BEBAS, 70, [WHITE, AMBER], shadow=0.5, lh=0.92, maxw=780)
        bg.alpha_composite(t, (cx - t.width // 2, 200 - 14))
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle((SAFE[0], 362, SAFE[2], 368), 3, fill=(255, 255, 255, 46))
    if k in (3, 4):                                        # справа: «часть 1 из 2» + две точки
        sx = x0 + w + (W - x0 - w) // 2
        vlabel(bg, f"PART {k - 2} OF 2", sx, 960, AMBER)
        d = ImageDraw.Draw(bg)
        for i, yy in enumerate((300, 380)):
            on = (i == 0) == (k == 3)
            d.ellipse((sx - 18, yy - 18, sx + 18, yy + 18), fill=AMBER + (255,) if on else (0, 0, 0, 0), outline=AMBER + (255,), width=4)
    if k == 5:                                             # слева: киноперфорация
        sx = x0 // 2
        for yy in range(40, H - 40, 118):
            d.rounded_rectangle((sx - 26, yy, sx + 26, yy + 70), 10, fill=(255, 255, 255, 30))
        d.line((x0 - 14, 0, x0 - 14, H), fill=(255, 255, 255, 26), width=2)
    if k == 6:                                             # слева: шкала глав (бегунок рисуется при сборке)
        sx = x0 // 2
        d.line((sx, 320, sx, 1380), fill=(255, 255, 255, 46), width=4)
        for f_ in (nch or []):
            yy = int(320 + f_ * 1060)
            d.ellipse((sx - 13, yy - 13, sx + 13, yy + 13), fill=(30, 30, 36, 255), outline=AMBER + (255,), width=4)
    if k == 7:                                             # справа подпись; хук и шапка — слоями при сборке
        vlabel(bg, "A TRUE STORY", x0 + w + (W - x0 - w) // 2, 960, (235, 235, 240))
        d = ImageDraw.Draw(bg)
    if k == 8:                                             # сверху «секунд осталось» (число и полоса — при сборке)
        t = text_img(["SECONDS LEFT"], F_BEBAS, 46, [WHITE], shadow=0.4)
        bg.alpha_composite(t, (SAFE[0] + 150, 214))
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle((SAFE[0], 292, SAFE[2], 298), 3, fill=(255, 255, 255, 46))
        vlabel(bg, "1.2X SPEED RUN", x0 // 2, 1000, (235, 235, 240))
        d = ImageDraw.Draw(bg)
    if k == 10:
        d.rounded_rectangle((x0 + 40, y0 + h + 46, x0 + w - 40, y0 + h + 50), 2, fill=(255, 255, 255, 60))
        vlabel(bg, "REAL EVENTS", x0 + w + (W - x0 - w) // 2, 820, (235, 235, 240))
    if k == 9:                                             # тонкая рамка «кадра плёнки»
        d = ImageDraw.Draw(bg)
        d.rectangle((x0 - 14, y0 - 14, x0 + w + 13, y0 + h + 13), outline=(255, 255, 255, 70), width=2)
    return bg.convert("RGB")


def vlabel(bg: Image.Image, text: str, cx: int, cy: int, col: tuple) -> None:
    """Вертикальная подпись в боковой полосе (читается снизу вверх) + тонкие линии над и под ней."""
    f = font(F_BEBAS, 44)
    tw_ = int(f.getlength(" ".join(text))) + 8
    t = Image.new("RGBA", (tw_, 60), (0, 0, 0, 0))
    ImageDraw.Draw(t).text((4, 4), " ".join(text), font=f, fill=col + (150,))
    t = t.rotate(90, expand=True)
    bg.alpha_composite(t, (cx - t.width // 2, cy - t.height // 2))
    d = ImageDraw.Draw(bg)
    d.line((cx, cy - t.height // 2 - 150, cx, cy - t.height // 2 - 24), fill=col + (60,), width=3)
    d.line((cx, cy + t.height // 2 + 24, cx, cy + t.height // 2 + 150), fill=col + (60,), width=3)


def title_block(label: str, title: list[str], foot: str | None = None, big: int = 170) -> Image.Image:
    """Блок заголовка (прозрачный слой): янтарная надпись, крупный заголовок, черта, строка снизу; под ним мягкая тень."""
    tt = text_img(title, F_BEBAS, big, [WHITE], shadow=0.0, lh=0.9, maxw=720)
    lb = text_img([label], F_BEBAS, 58, [AMBER], shadow=0.0, maxw=720) if label else None
    ft = text_img([foot], F_BEBAS, 54, [(240, 240, 244)], shadow=0.0, maxw=720) if foot else None
    wd = max(x.width for x in (tt, lb, ft) if x) + 120
    hh = (lb.height - 30 if lb else 0) + tt.height + 26 + (ft.height if ft else 0) + 90
    im = Image.new("RGBA", (wd, hh), (0, 0, 0, 0))
    y = 40
    if lb:
        im.alpha_composite(lb, ((wd - lb.width) // 2, y))
        y += lb.height - 34
    im.alpha_composite(tt, ((wd - tt.width) // 2, y))
    y += tt.height - 6
    ImageDraw.Draw(im).rounded_rectangle((wd // 2 - 110, y, wd // 2 + 110, y + 8), 4, fill=AMBER + (255,))
    if ft:
        im.alpha_composite(ft, ((wd - ft.width) // 2, y + 18))
    al = im.split()[3]
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(al.filter(ImageFilter.GaussianBlur(26)).point(lambda v_: min(255, int(v_ * 2.2))))
    sh2 = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh2.putalpha(al.filter(ImageFilter.GaussianBlur(6)).point(lambda v_: min(255, int(v_ * 1.4))))
    return Image.alpha_composite(Image.alpha_composite(sh, sh2), im)


# ───────────────────────────── исходники ─────────────────────────────
def load_src(key: str) -> dict:
    p = next(SRC.glob(f"*_{key}.mp4"))
    a = json.loads((ANA / "asr" / f"{key}.json").read_text(encoding="utf-8"))
    fr = np.empty((int(a["n"]) + 12, 1280, 720, 3), np.uint8)   # читаем из трубы сразу в массив: без второй копии в памяти
    mv, got = memoryview(fr).cast("B"), 0
    pr = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(p), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    while got < len(mv):
        r = pr.stdout.readinto(mv[got:got + (1 << 24)])
        if not r:
            break
        got += r
    pr.stdout.close()
    pr.wait()
    fr = fr[:got // (1280 * 720 * 3)]
    return dict(key=key, path=p, fr=fr, fps=float(a["fps"]), n=len(fr), dur=len(fr) / float(a["fps"]), cuts=a["cuts"], tone=tone_of(fr),
                cd=caption_change(key), sd=pic_change(key))


def caption_change(key: str) -> np.ndarray:
    """По кадрам исходника: насколько сменился текст субтитров относительно прошлого кадра (0 — тот же, ≥ 1 — фраза
    заменена целиком, 0,3–1 — добавилась строка). Текст = светлая точка с чёрной обводкой рядом (снег, пена, огонь без
    обводки не считаются). Режем только по этим кадрам — иначе 1–3 кадра чужого субтитра на стыке."""
    c = ANA / "cd2" / f"{key}.npy"
    if c.exists():
        return np.load(c)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(next(SRC.glob(f"*_{key}.mp4"))), "-vf",
                          "crop=720:640:0:500,scale=360:320:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    y = torch.from_numpy(np.frombuffer(raw, np.uint8).reshape(-1, 1, 320, 360).copy())
    ms = []
    for i in range(0, len(y), 128):
        g = y[i:i + 128].float()
        ms.append((g > 200) & (-F.max_pool2d(-g, 5, 1, 2) < 45))
    m = torch.cat(ms)[:, 0]
    area = m.flatten(1).sum(1).float()
    x = (m[1:] != m[:-1]).flatten(1).sum(1).float()
    d = np.zeros(len(m), np.float32)
    d[1:] = (x / torch.maximum(torch.maximum(area[1:], area[:-1]), torch.tensor(250.0))).numpy()
    c.parent.mkdir(parents=True, exist_ok=True)
    save_npy(c, d)
    return d


def pic_change(key: str) -> np.ndarray:
    """По кадрам исходника: насколько сменилась КАРТИНКА вне полосы субтитров относительно прошлого кадра (средняя разница
    серого 36×64). Список склеек из разбора неточен на ±1 кадр и часть склеек пропускает, а план в этих роликах часто
    меняется за 1 кадр ДО смены субтитра — тогда в конец куска попадал 1 кадр чужого плана (медсестра, паром)."""
    c = ANA / "sd" / f"{key}.npy"
    if c.exists():
        return np.load(c)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(next(SRC.glob(f"*_{key}.mp4"))), "-vf", "scale=36:64:flags=area,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    g = np.frombuffer(raw, np.uint8).reshape(-1, 64, 36).astype(np.float32)
    g = np.concatenate([g[:, :27], g[:, 50:]], 1)
    d = np.zeros(len(g), np.float32)
    d[1:] = np.abs(g[1:] - g[:-1]).mean((1, 2))
    c.parent.mkdir(parents=True, exist_ok=True)
    save_npy(c, d)
    return d


def load_cd(S: dict) -> None:
    S["cd"] = caption_change(S["key"])
    S["sd"] = pic_change(S["key"])


def edge(S: dict, t: float, side: str) -> float:
    """Граница куска без чужих кадров. side «b» (конец): план сменился за 1–3 кадра до границы → кончаем на смене плана.
    side «a» (начало): план сменился через 1–3 кадра после границы → начинаем со смены плана."""
    sd, fps = S["sd"], S["fps"]
    f = int(round(t * fps))
    if f <= 3 or f >= len(sd) - 4:
        return t
    if side == "b":
        thr = max(10.0, 2.2 * float(np.median(sd[max(1, f - 14):f - 3])))
        c = [g for g in range(f - 3, f) if sd[g] >= thr]
        return min(c) / fps if c else t
    thr = max(10.0, 2.2 * float(np.median(sd[f + 4:f + 15])))
    c = [g for g in range(f + 1, f + 4) if sd[g] >= thr and sd[g] > 1.5 * sd[f]]
    return max(c) / fps if c else t


def snap(S: dict, t: float, side: str | None = None) -> float:
    if side:
        return edge(S, snap(S, t), side)
    """Граница фразы (распознана с шагом 0,25 с) → точный кадр, где меняется субтитр; нет смены рядом — склейка сцены."""
    if t <= 0.05:
        return 0.0
    if t >= S["dur"] - 0.3:
        return S["dur"]
    cd, fps = S["cd"], S["fps"]
    f0, f1 = max(1, int((t - 0.42) * fps)), min(len(cd) - 1, int((t + 0.14) * fps) + 1)
    f = f0 + int(np.argmax(cd[f0:f1]))
    if cd[f] >= 0.8:                                       # смена фразы: ≥ 1; дальше 2–3 кадра «подпрыгивания» нового текста
        while True:                                        # (тоже ≥ 0,8, с паузой в кадр) — берём ПЕРВЫЙ кадр этой серии,
            prev = [g for g in (f - 1, f - 2, f - 3) if g >= 1 and cd[g] >= 0.8]   # иначе в конец куска попадают 2 чужих кадра
            if not prev:
                break
            f = min(prev)
        return f / fps
    c = [x for x in S["cuts"] if t - 0.45 <= x <= t + 0.2]
    return min(c, key=lambda x: abs(x - (t - 0.1))) if c else t


def calm_windows(S: dict, t_end: float, need: float = 0.9) -> list[float]:
    """Начала отрезков ≥ need секунд без смены субтитра/сцены внутри (для мини-кадров «Previously»)."""
    cd, fps = S["cd"], S["fps"]
    sd, last = S["sd"], min(len(cd), int(t_end * fps))
    jump = [f for f in range(2, last) if sd[f] >= max(12.0, 2.2 * float(np.median(sd[max(1, f - 14):max(2, f - 3)])))]   # скачок картинки:
    pk = sorted(set([0] + [f for f in range(1, last) if cd[f] > 0.35] + jump + [int(round(x * fps)) for x in S["cuts"] if x < t_end]))   # пропущенные склейки
    pk.append(int(t_end * fps))
    return [pk[i] / fps for i in range(len(pk) - 1) if (pk[i + 1] - pk[i]) / fps >= need]


# Чёрные кадры исходника (затемнение, кольцо на чёрном фоне, рентген) одинаковы в любой раскладке — версии «узнавали» друг друга
# на 1–3 %. В одной версии из пары кадр получает еле заметный подъём яркости слева направо (0…14 из 255): на обычной картинке
# не видно, а отпечаток плоских кадров становится другим.
RAMP = {("ring", 6), ("ring", 9), ("ring", 10), ("dog", 4), ("dog", 9)}


class TL:
    """Лента ролика: куски исходника и карточки → список выходных кадров."""

    def __init__(self, S: dict):
        self.S, self.items, self.n = S, [], 0

    def src(self, a: float, b: float, sp: float = 1.0, lay: tuple | None = None, flash: bool = False, main: bool = True):
        n = max(1, int(round((b - a) / sp * FPS)))
        idx = np.minimum(((a + (np.arange(n) + 0.5) / FPS * sp) * self.S["fps"]).astype(int), min(self.S["n"], int(b * self.S["fps"])) - 1)
        self.items.append(dict(kind="src", f0=self.n, n=n, idx=np.maximum(idx, 0), a=a, b=b, sp=sp, lay=lay, flash=flash, main=main, dim=None))
        self.n += n

    def freeze(self, t: float, dur: float, dim: float = 0.42):
        """Стоп-кадр в той же раскладке, притемнённый (под финальный текст)."""
        n = int(round(dur * FPS))
        i = min(self.S["n"] - 1, max(0, int(t * self.S["fps"])))
        self.items.append(dict(kind="src", f0=self.n, n=n, idx=np.full(n, i), a=t, b=t, sp=1.0, lay=None, flash=False, main=False, dim=dim))
        self.n += n

    def out_t(self, ts: float) -> float | None:
        """Время исходника → время в ролике (основной показ, не тизер)."""
        for it in self.items:
            if it["kind"] == "src" and it["main"] and it["a"] <= ts < it["b"]:
                return (it["f0"] + (ts - it["a"]) / it["sp"] * FPS) / FPS
        return None


def plan(S: dict, k: int) -> dict:
    v = META[S["key"]]
    D = S["dur"]
    lay = LAY[k]
    w, h, x0, y0, r = lay
    tl = TL(S)
    ov: list[dict] = []                                    # dict(img, x, y, t0, t1, slide)
    sfx: list[tuple] = []                                  # (с, файл, громкость)
    dyn: dict = {}
    chx, chy = max(x0 + 26, SAFE[0] + 6), (352 if y0 == 0 else max(y0 + 22, SAFE[1] + 8))   # чип: в кадре, в безопасной зоне,
    #                                                          мимо верхних надписей исходника («HOUR 14» и т. п.)
    nch = None
    tcx = int(min(max(x0 + w / 2, 540 - 30), 540 + 30))     # центр блока заголовка: по кадру, но в безопасной зоне
    ty = max(y0 + 150, 250)

    def block(img, t0, t1, fade=0.22):
        ov.append(dict(img=img, x=tcx - img.width // 2, y=ty, t0=t0, t1=t1, fade=fade, slide=18))

    if k == 1:
        ta, tb = snap(S, v["teaser"][0], "a"), snap(S, v["teaser"][1], "b")
        tl.src(ta, tb, main=False)
        tl.src(0, D, flash=True)
        t1 = (tb - ta)
        ov.append(dict(img=pill("TRUE STORY", 54), x=chx - 22, y=chy - 22, t0=0.0, t1=t1))
        ov.append(dict(img=pill("HOW IT STARTED", 54, "glass"), x=chx - 22, y=chy - 22, t0=t1 + 0.1, t1=t1 + 2.6))
        sfx += [(0.0, "boom/impact03_294435.mp3", 0.5), (max(0, t1 - 0.45), "whoosh/cinematic_376875.mp3", 0.7)]
        music = EPIC
    elif k == 2:
        tl.src(0, D)
        dyn["bar"] = (SAFE[0], 362, SAFE[2] - SAFE[0], 6, "fill")
        music = BEAT
    elif k == 3:
        sp_ = snap(S, v["split"], "b")
        tl.src(0, sp_)
        tl.freeze(sp_ - 0.1, 2.2)
        block(title_block("PART 1 ENDS HERE", ["TO BE", "CONTINUED"], "PART 2 IS ON OUR PAGE"), sp_ + 0.05, sp_ + 2.2)
        ov.append(dict(img=pill("PART 1 / 2", 52), x=chx - 22, y=chy - 22, t0=0.0, t1=sp_))
        sfx.append((max(0, sp_ - 0.4), "riser/swoosh_390289.mp3", 0.6))
        music = SOFT + EPIC[:2]
    elif k == 4:
        sp_ = snap(S, v["split"], "a")
        best = None
        for need, md_ in ((0.78, 0.7), (0.64, 0.56), (0.5, 0.43)):   # частые склейки/движение → мини-кадры короче
            cw_ = calm_windows(S, sp_, need)
            if len(cw_) < 3:
                continue
            pick = [cw_[0], min(cw_[1:-1], key=lambda x: abs(x - (cw_[0] + cw_[-1]) / 2)), cw_[-1]]
            spread = (pick[2] - pick[0]) / sp_                     # три момента должны быть из разных мест первой части
            if best is None or spread > best[0] + 0.15:
                best = (spread, pick, md_)
            if spread >= 0.6:
                break
        assert best, "мало спокойных окон для «Previously»"
        cw, md = best[1], best[2]
        for i, a in enumerate(cw):
            tl.src(a + 1 / S["fps"], a + 1 / S["fps"] + md, lay=MINI, main=False)
        t0 = 0.0
        t1 = tl.n / FPS
        tl.src(sp_, D, flash=True)
        block(title_block("THE STORY CONTINUES", ["PART 2"]), t1 + 0.1, t1 + 1.5)
        prev = pill("PREVIOUSLY", 46, "glass")
        ov.append(dict(img=prev, x=540 - prev.width // 2, y=MINI[3] - prev.height + 4, t0=t0, t1=t1))
        ov.append(dict(img=pill("PART 2 / 2", 52), x=chx - 22, y=chy - 22, t0=t1 + 0.1, t1=9999))
        sfx += [(t1 - 0.4, "whoosh/cinematic_376875.mp3", 0.7)]
        music = EPIC
    elif k == 5:
        for i, (a, b) in enumerate(v["keep"]):
            tl.src(snap(S, a, "a"), snap(S, b, "b"))
        ov.append(dict(img=pill(f"THE {int(round(tl.n / FPS / 5) * 5)}-SECOND VERSION", 50, "glass"), x=chx - 22, y=chy - 22, t0=0.0, t1=3.2))
        music = BEAT[1:] + BEAT[:1]
    elif k == 6:
        cs = [snap(S, c[0]) for c in v["ch"]] + [D]
        nch = [c / D for c in cs[:-1]]
        for i, (_, name) in enumerate(v["ch"]):
            t0 = tl.n / FPS
            tl.src(cs[i], cs[i + 1], flash=(i > 0))
            block(title_block(f"CHAPTER {i + 1}", two(name), big=150), t0 + 0.05, t0 + 1.5)
            ov.append(dict(img=pill(f"{i + 1} · {name}", 46, "glass"), x=chx - 22, y=chy - 22, t0=t0 + 1.6, t1=tl.n / FPS))
            sfx.append((t0, "boom/sub1_302682.mp3", 0.5))
        dyn["marker"] = (x0 // 2, 320, 1060)
        music = BEAT[3:] + BEAT[:3]
    elif k == 7:
        tl.src(0, D)
        hk = Image.new("RGBA", (W, 620), (0, 0, 0, 0))     # хук: тёмная подложка-градиент сверху + крупный вопрос, первые 3,3 с
        al = np.clip(1.25 - np.linspace(0, 1, 620) * 1.25, 0, 1)[:, None] * 225
        hk.putalpha(Image.fromarray(np.repeat(al, W, 1).astype(np.uint8), "L"))
        ht = text_img(v["hook"], F_BEBAS, 104, [WHITE, AMBER], shadow=0.8, lh=0.94, maxw=780)
        hk.alpha_composite(ht, (540 - ht.width // 2, 210))
        ov.append(dict(img=hk, x=0, y=0, t0=0.0, t1=3.3, fade=0.3, slide=0))
        hd = text_img([f"TRUE STORY · {v['sub']}", v["title"]], F_BEBAS, 46, [AMBER, WHITE], shadow=0.5, lh=0.96, maxw=780)
        ov.append(dict(img=hd, x=540 - hd.width // 2, y=186, t0=3.3, t1=9999, fade=0.4, slide=0))
        music = BEAT[2:] + BEAT[:2]
    elif k == 8:
        tl.src(0, D, sp=1.2)
        dyn["timer"] = (SAFE[0], 196)
        dyn["bar"] = (SAFE[0], 292, SAFE[2] - SAFE[0], 6, "drain")
        music = [BEAT[1], BEAT[0], BEAT[5], BEAT[3], BEAT[7], BEAT[2], BEAT[6]]
    elif k == 9:
        tl.src(0, D)
        t = text_img([v["doc"][0]], F_SERIF_I, 84, [WHITE], shadow=0.9, maxw=720)
        s = text_img([v["doc"][1].upper()], F_BEBAS, 44, [(235, 225, 200)], shadow=0.8, maxw=720)
        ov.append(dict(img=t, x=540 - t.width // 2, y=214, t0=0.35, t1=4.2, fade=0.5))
        ov.append(dict(img=s, x=540 - s.width // 2, y=214 + t.height - 30, t0=0.7, t1=4.2, fade=0.5))
        music = SOFT + [EPIC[2]]
    else:
        tl.src(0, D)
        for i, (ts, txt) in enumerate(v["react"]):
            st = text_img([txt], F_TT, 80, [WHITE], stroke=7, shadow=0.7, maxw=640).rotate(-4 if i % 2 == 0 else 3, expand=True, resample=Image.BICUBIC)
            xx = (SAFE[0] + 10) if i % 2 == 0 else min(SAFE[2], x0 + w - 16) - st.width
            ov.append(dict(img=st, x=max(SAFE[0], xx), y=1330 + (i % 2) * 40, t0=ts, t1=ts + 2.1, slide=26, src_time=True))   # под субтитрами
            sfx.append((ts, "pop/pop_402323.mp3", 0.5))
        te = tl.n / FPS
        tl.freeze(D - 0.1, 2.0)
        block(title_block("TRUE STORY", v["endq"], "TELL US IN THE COMMENTS"), te + 0.05, te + 2.0)
        music = BEAT[4:] + BEAT[:4]
    for o in ov:                                           # время исходника → время ролика
        if o.pop("src_time", False):
            t = tl.out_t(o["t0"])
            o["t1"] = t + (o["t1"] - o["t0"])
            o["t0"] = t
    for i, s in enumerate(sfx):
        if s[1].startswith("pop/"):
            sfx[i] = (tl.out_t(s[0]) or s[0], s[1], s[2])
    i_v = KEYS.index(S["key"])
    return dict(k=k, lay=lay, tl=tl, ov=ov, sfx=sfx, dyn=dyn, nch=nch, music=music[i_v % len(music)], n=tl.n, dur=tl.n / FPS,
                ramp=(v["slug"], k) in RAMP)


# ───────────────────────────── музыка ─────────────────────────────
_MS: dict = {}


def music_start(name: str, need: float) -> tuple[Path, float]:
    """Самое громкое окно трека (с шагом 1 с) — ролик начинается на плотном месте."""
    p = MUS / f"{name}.mp3"
    if name not in _MS:
        x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                                         capture_output=True).stdout, np.float32)
        e = np.sqrt(np.convolve(x ** 2, np.ones(8000) / 8000, mode="same"))[::8000]
        _MS[name] = e
    e = _MS[name]
    n = int(math.ceil(need)) + 1
    if len(e) <= n + 2:
        return p, 0.0
    c = np.concatenate([[0], np.cumsum(e)])
    win = c[n:] - c[:-n]
    return p, float(int(np.argmax(win)))


# ───────────────────────────── сборка на видеокарте ─────────────────────────────
def to_t(im: Image.Image) -> torch.Tensor:
    a = np.asarray(im.convert("RGBA"), np.float32)
    t = torch.from_numpy(a).to(DEV).permute(2, 0, 1)
    al = t[3:4] / 255.0
    return torch.cat([t[:3] * al, al], 0)                  # цвет уже умножен на прозрачность


def rmask(w: int, h: int, r: int) -> torch.Tensor:
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
    return torch.from_numpy(np.asarray(m.resize((w, h), Image.LANCZOS), np.float32) / 255.0).to(DEV)[None, None]


def over(cv: torch.Tensor, t: torch.Tensor, x: int, y: int, a: float) -> None:
    h, w = t.shape[1:]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0 or a <= 0:
        return
    s = t[:, y0 - y:y1 - y, x0 - x:x1 - x]
    cv[:, y0:y1, x0:x1] = cv[:, y0:y1, x0:x1] * (1 - s[3:4] * a) + s[:3] * a


def render(S: dict, P: dict, out: Path, tmp: Path, prog=None) -> dict:
    k, tl, lay = P["k"], P["tl"], P["lay"]
    v = META[S["key"]]
    bg = torch.from_numpy(np.asarray(make_bg(S["tone"], lay, k, v, P["nch"]), np.float32)).to(DEV).permute(2, 0, 1)
    masks = {lay: rmask(lay[0], lay[1], lay[4]), MINI: rmask(MINI[0], MINI[1], MINI[4])}
    ovs = [dict(o, t=to_t(o["img"])) for o in P["ov"]]
    digits = {i: to_t(text_img([f"{i:02d}"], F_BEBAS, 104, [AMBER], shadow=0.5)) for i in range(0, 61)} if "timer" in P["dyn"] else {}
    marker = None
    if "marker" in P["dyn"]:
        m = Image.new("RGBA", (44, 44), (0, 0, 0, 0))
        ImageDraw.Draw(m).ellipse((4, 4, 39, 39), fill=AMBER + (255,), outline=(255, 255, 255, 255), width=4)
        marker = to_t(m)
    grain = (torch.randn(8, 1, H // 2, W // 2, device=DEV) * 7.0) if k == 9 else None
    amber = torch.tensor(AMBER, dtype=torch.float32, device=DEV)[:, None, None]
    mus, m0 = music_start(P["music"], P["dur"])
    D = P["dur"]
    fc = [f"[1:a]atrim=0:{D:.3f},asetpts=N/SR/TB,afade=t=in:d=0.06,afade=t=out:st={D - 0.9:.3f}:d=0.9,volume=0.9[m]"]
    ins, mix = [], "[m]"
    for i, (ts, f, g) in enumerate(P["sfx"]):
        ins += ["-i", str(SFX / f)]
        fc.append(f"[{i + 2}:a]atrim=0:2.5,adelay={int(ts * 1000)}|{int(ts * 1000)},volume={g}[s{i}]")
        mix += f"[s{i}]"
    fc.append(f"{mix}amix=inputs={len(P['sfx']) + 1}:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-stream_loop", "-1", "-ss", f"{m0:.2f}", "-i", str(mus), *ins, "-filter_complex", ";".join(fc),
           "-map", "0:v", "-map", "[a]", "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p",
           *G.NVENC, "-g", "60", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-t", f"{D:.3f}", *G.CLEAN, str(tmp)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    B = 12
    try:
        for it in tl.items:
            for b0 in range(0, it["n"], B):
                nb = min(B, it["n"] - b0)
                if it["kind"] == "src":
                    L = it["lay"] or lay
                    w, h, x0, y0, _ = L
                    src = torch.from_numpy(S["fr"][it["idx"][b0:b0 + nb]]).to(DEV).permute(0, 3, 1, 2).float()
                    up = F.interpolate(src, size=(h, w), mode="bicubic", align_corners=False).clamp_(0, 255)
                    if P.get("ramp"):
                        up = up * (1 - 14.0 / 255) + torch.linspace(0.0, 14.0, w, device=DEV)[None, None, None, :]   # и белое (снег) тоже
                    if k == 9:                             # документалка: меньше цвета, тёплый тон, зерно
                        lum = (up * torch.tensor([0.299, 0.587, 0.114], device=DEV)[None, :, None, None]).sum(1, keepdim=True)
                        up = (up * 0.62 + lum * 0.38) * torch.tensor([1.05, 1.0, 0.90], device=DEV)[None, :, None, None]
                        gi = torch.randint(0, 8, (nb,), device=DEV)
                        up = (up + F.interpolate(grain[gi], size=(h, w), mode="bilinear", align_corners=False)).clamp_(0, 255)
                    if it["dim"]:                          # стоп-кадр: плавно темнеет под финальный текст
                        kk = torch.tensor([1 - (1 - it["dim"]) * min(1.0, (b0 + j + 1) / 8) for j in range(nb)], device=DEV)
                        up = up * kk[:, None, None, None]
                    cv = bg[None].repeat(nb, 1, 1, 1)
                    m = masks[L]
                    if L is MINI:
                        cv[:, :, y0 - 8:y0 + h + 8, x0 - 8:x0 + w + 8] = 245.0
                    cv[:, :, y0:y0 + h, x0:x0 + w] = cv[:, :, y0:y0 + h, x0:x0 + w] * (1 - m) + up * m
                for j in range(nb):
                    fo = it["f0"] + b0 + j
                    t = fo / FPS
                    loc = b0 + j
                    if True:
                        for o in ovs:
                            if o["t0"] <= t < o["t1"]:
                                fd = o.get("fade", 0.14)
                                a = min(1.0, (t - o["t0"]) / fd + 0.2, (o["t1"] - t) / fd)
                                sl = o.get("slide", 14)
                                dy = int(round(sl * max(0.0, 1 - (t - o["t0"]) / 0.16) ** 2))
                                over(cv[j], o["t"], o["x"], o["y"] + dy, a)
                        fr_ = fo / max(1, tl.n - 1)
                        if "bar" in P["dyn"]:
                            bx, by, bw, bh, mode = P["dyn"]["bar"]
                            ww = int(bw * (fr_ if mode == "fill" else 1 - fr_))
                            if ww > 0:
                                cv[j, :, by:by + bh, bx:bx + ww] = amber
                        if "timer" in P["dyn"]:
                            tx, ty = P["dyn"]["timer"]
                            over(cv[j], digits[min(60, int(math.ceil(D - t)))], tx - 14, ty - 22, 1.0)
                        if marker is not None:
                            mx, my, mh = P["dyn"]["marker"]
                            ts_ = it["a"] + (loc / FPS) * it["sp"]
                            over(cv[j], marker, mx - 22, int(my + ts_ / S["dur"] * mh) - 22, 1.0)
                    if it["flash"] and loc < 5:            # вспышка на стыке
                        a = (1 - loc / 5) * 0.85
                        cv[j] = cv[j] * (1 - a) + 255.0 * a
                cv = cv.clamp_(0, 255)
                enc.stdin.write(cv.round().byte().permute(0, 2, 3, 1).contiguous().cpu().numpy().tobytes())
                if prog:
                    prog(it["f0"] + b0 + nb, tl.n)
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait() != 0:
            raise RuntimeError(err[-600:])
    finally:
        if enc.poll() is None:
            enc.kill()
    shutil.move(str(tmp), str(out))
    return dict(n=tl.n, dur=D, music=P["music"], m0=m0)


# ───────────────────────────── проверки ─────────────────────────────
def check(out: Path, n: int, dark_ok: np.ndarray | None = None) -> list[str]:
    """dark_ok[i] — кадр исходника в этом месте сам почти чёрный (затемнение в сюжете): это не брак."""
    bad = []
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries",
                                   "stream=codec_type,width,height,r_frame_rate,nb_read_packets,sample_rate:format=duration:format_tags",
                                   "-of", "json", str(out)], capture_output=True, text=True).stdout)
    vs = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    au = [s for s in j["streams"] if s["codec_type"] == "audio"][0]
    if (vs["width"], vs["height"], vs["r_frame_rate"]) != (W, H, "30/1"):
        bad.append(f"формат {vs['width']}x{vs['height']} {vs['r_frame_rate']}")
    if int(vs["nb_read_packets"]) != n:
        bad.append(f"кадров {vs['nb_read_packets']} вместо {n}")
    if au["sample_rate"] != "44100":
        bad.append("звук не 44,1 кГц")
    tags = {a: b for a, b in j["format"].get("tags", {}).items() if a not in ("major_brand", "minor_version", "compatible_brands")}
    if tags:
        bad.append(f"метаданные {tags}")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-hwaccel", "cuda", "-i", str(out), "-filter_complex",
                        "[0:v]scale=54:96,format=rgb24[v];[0:a]ebur128[a]", "-map", "[v]", "-f", "rawvideo", "-", "-map", "[a]", "-f", "null", "-"],
                       capture_output=True)
    fr = np.frombuffer(r.stdout, np.uint8).reshape(-1, 96, 54, 3)
    if len(fr) != n:
        bad.append(f"распаковалось {len(fr)} из {n}")
    m = fr.astype(np.int16).mean(axis=(1, 2))
    dead = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12)
            or ((r_ + g_ + b_) / 3 < 3 and not (dark_ok is not None and i < len(dark_ok) and dark_ok[i]))]
    if dead:
        bad.append(f"пустые/зелёные кадры {dead[:5]}")
    lu = [ln for ln in r.stderr.decode("utf-8", "replace").splitlines() if " I:" in ln]
    lufs = float(lu[-1].split()[1]) if lu else -99
    if not -17 <= lufs <= -12:
        bad.append(f"громкость {lufs}")
    return bad


def file_hash(p: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(p), "-vf", "scale=17:16:flags=area,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 16, 17).astype(np.int16)
    return (fr[:, :, 1:] > fr[:, :, :-1]).reshape(len(fr), -1)


def sims(hashes: dict[str, np.ndarray], thr: int = 40) -> dict:
    """Доля кадров, узнаваемых в другом ролике (прямо и в зеркале), по всем парам — как check_uniq_allframes."""
    names = list(hashes)
    T = {n: torch.from_numpy(hashes[n].astype(np.float32)).to(DEV) for n in names}
    Mi = {n: torch.from_numpy(hashes[n].reshape(-1, 16, 16)[:, :, ::-1].reshape(len(hashes[n]), -1).astype(np.float32) * -1 + 1).to(DEV) for n in names}
    res = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            A, Bh = T[a], T[b]
            hit_a = torch.zeros(len(A), dtype=torch.bool, device=DEV)
            hit_b = torch.zeros(len(Bh), dtype=torch.bool, device=DEV)
            for X in (Bh, Mi[b]):
                d = A.sum(1)[:, None] + X.sum(1)[None] - 2 * A @ X.T
                hit_a |= d.min(1).values <= thr
                hit_b |= d.min(0).values <= thr
            res[(a, b)] = float(max(hit_a.sum(), hit_b.sum())) / min(len(A), len(Bh))
    return res


def two(name: str) -> list[str]:
    """Длинный заголовок карточки — в две строки по смыслу (делим у середины по пробелу)."""
    w = name.split()
    if len(name) <= 11 or len(w) < 2:
        return [name]
    best = min(range(1, len(w)), key=lambda i: abs(len(" ".join(w[:i])) - len(" ".join(w[i:]))))
    return [" ".join(w[:best]), " ".join(w[best:])]


def save_npy(path: Path, arr: np.ndarray) -> None:
    def w(tmp):
        with open(tmp, "wb") as fh:
            np.save(fh, arr)
    farm_node.save_atomic(path, w)


def name_of(key: str, k: int) -> str:
    return f"{ID}_loudhistory_{META[key]['slug']}_{k:02d}_{KNAME[k]}_1.mp4"


def vram_wait(limit: int = 5200, hours: float = 3.0) -> None:
    """Видеокарта общая с другими задачами: пока ЧУЖИЕ процессы держат > limit МБ памяти — ждём (17.11 синий экран при
    7,98 ГБ; 29.12 две сборки рядом с чужой задачей → ошибка драйвера). Своя память из показаний вычитается."""
    if DEV.type != "cuda":
        return
    t_end = time.time() + hours * 3600
    while time.time() < t_end:
        try:
            used = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True).stdout.split()[0])
        except (OSError, ValueError, IndexError):
            return
        mine = torch.cuda.memory_reserved() / 2 ** 20 + (350 if torch.cuda.is_initialized() else 0)
        if used - mine < limit:
            return
        torch.cuda.empty_cache()
        time.sleep(10)


def sim_report(dest: Path, hd: Path) -> dict:
    """Схожесть по ГОТОВЫМ ФАЙЛАМ (отпечаток каждого кадра, порог 40): каждая версия против оригинала и против
    остальных версий того же ролика. Отпечатки файлов кэшируются."""
    from concurrent.futures import ThreadPoolExecutor

    def fh(path: Path) -> np.ndarray:
        c = hd / (path.name + ".npy")
        if c.exists() and c.stat().st_mtime >= path.stat().st_mtime:
            return np.load(c)
        h = file_hash(path)
        save_npy(c, h)
        return h

    rep = {}
    with ThreadPoolExecutor(3) as ex:
        for key in KEYS:
            fs = {"orig": next(SRC.glob(f"*_{key}.mp4"))}
            fs.update({f"k{k:02d}": dest / name_of(key, k) for k in range(1, 11) if (dest / name_of(key, k)).exists()})
            if len(fs) < 2:
                continue
            H_ = dict(zip(fs, ex.map(fh, fs.values())))
            sm = sims(H_)
            wo = max(v_ for (x, y), v_ in sm.items() if x == "orig")
            wp = max([v_ for (x, y), v_ in sm.items() if x != "orig"] or [0])
            over1 = {f"{x}-{y}": round(v_ * 100, 1) for (x, y), v_ in sm.items() if v_ > 0.01}
            print(f"== {META[key]['slug']} ({len(H_) - 1} версий): с оригиналом худшая {wo * 100:.2f} %, между версиями худшая {wp * 100:.2f} %"
                  + (f" | больше 1 %: {over1}" if over1 else ""), flush=True)
            rep[key] = dict(n=len(H_) - 1, orig=wo, pair=wp, over=over1)
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--sim", action="store_true", help="только отчёт о схожести по готовым")
    ap.add_argument("--verify", type=int, default=0)
    ap.add_argument("--keys", default="")
    ap.add_argument("--ks", default="")
    ap.add_argument("--rot", type=int, default=0, help="с какого ролика начинать (разводит процессы)")
    a = ap.parse_args()
    keys = [x for x in a.keys.split(",") if x] or (KEYS[:1] if a.test else KEYS)
    keys = keys[a.rot % len(keys):] + keys[:a.rot % len(keys)]
    ks = [int(x) for x in a.ks.split(",") if x] or list(range(1, 11))
    dest = WORK / "test" if a.test else OUT
    hd = WORK / ("hash_test" if a.test else "hash")
    hd.mkdir(parents=True, exist_ok=True)
    if a.sim:
        rep = sim_report(dest, hd)
        (WORK / ("sim_test.json" if a.test else "sim.json")).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    cl = farm_node.Claims(WORK / ("claims_test" if a.test else "claims"))
    tmpd = farm_node.local_dir(WORK / "tmp")
    prog = farm_node.Progress("build_2679_uniq.py")
    total, t0, made = len(keys) * len(ks), time.time(), 0
    count = lambda: sum(1 for key in keys for k in ks if cl.is_done(name_of(key, k)))  # noqa: E731
    for key in keys:
        S = None
        for k in ks:
            nm = name_of(key, k)
            out = dest / nm
            if not cl.take(nm):
                continue
            try:
                if S is None:
                    prog(f"{ID} Уник: читаю исходник {META[key]['slug']}", count(), total)
                    S = load_src(key)
                prog(f"{ID} Уник: сборка {META[key]['slug']} · {KNAME[k]}", count(), total)
                P = plan(S, k)
                prog(f"{ID} Уник: жду видеокарту (занята другой задачей) · {META[key]['slug']} · {KNAME[k]}", count(), total)
                vram_wait()
                prog(f"{ID} Уник: сборка {META[key]['slug']} · {KNAME[k]}", count(), total)
                r = render(S, P, out, tmpd / f"{os.getpid()}_{nm}")
                if "lum" not in S:                     # яркость каждого кадра исходника — чтобы затемнение сюжета не считать браком
                    S["lum"] = np.array([float(S["fr"][i, ::16, ::16].mean()) for i in range(len(S["fr"]))], np.float32)
                sidx = np.concatenate([it["idx"] for it in P["tl"].items])
                bad = check(out, r["n"], S["lum"][np.minimum(sidx, len(S["lum"]) - 1)] < 14)
                print(f"{nm} | {r['dur']:.1f} с | музыка {r['music']} с {r['m0']:.0f} с | {'OK' if not bad else 'БРАК: ' + '; '.join(bad)}", flush=True)
                if bad:
                    out.unlink(missing_ok=True)
                    cl.drop(nm)
                    continue
                cl.done(nm)
                made += 1
            except Exception as e:                         # noqa: BLE001
                cl.drop(nm)
                print(f"{nm} | ОШИБКА {type(e).__name__}: {str(e)[-300:]}", flush=True)
        del S
    prog.close()
    print(f"готово: собрано {made}, всего готово {count()} из {total}, {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
