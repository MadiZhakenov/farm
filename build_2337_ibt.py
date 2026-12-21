#!/usr/bin/env python3
"""POST-2337 Idle Bank Tycoon «WHO INVENTED THIS» — ТЗ 2143 (Google Doc 1dGAcXDN…), 500 TT + 500 YT + 20 IG, 6 с.

Правка юзера 14.12 по примеру (TikTok 7718299672623795487: лицо ~1,7 с, игра ~4,3 с): «лицо коротко, игра долго — нужно
3,5 с лицо и 2,5 с игра». Монтаж — одобренный в 2180 (G под бит / I человек в углу / H квадрат с историей, белый текст с
чёрной обводкой, «bank» обычным словом), но лицо ровно 3,5 с (внутри — джамп-каты, чтобы не скучно), игра 2,5 с.

  python build_2337_ibt.py --test            → output/_work/2337/test (9 роликов) + лист
  python build_2337_ibt.py --batch --jobs 8  → output/2337_idlebank_{TT,YT}_200_p1/_200_p2/_100_p3 + _IG_20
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

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2143_ibt_genz as B  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ID = "2337"
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
B.LAY = LAY
W, H, FPS, DUR, NF = B.W, B.H, B.FPS, B.DUR, B.NF
FOLDERS = []
for _pl in ("TT", "YT"):                               # сдача на NAS кусками по 200 (500 → 200 + 200 + 100)
    FOLDERS += [(f"2337_idlebank_{_pl}_200_p1", 200), (f"2337_idlebank_{_pl}_200_p2", 200),
                (f"2337_idlebank_{_pl}_100_p3", 100)]
FOLDERS.append(("2337_idlebank_IG_20", 20))
OPEN = True                                            # как 2180 nostar (юзер 11.12): «bank» обычным словом, все тексты ТЗ
FACE_T = 3.5                                           # юзер 14.12: лицо 3,5 с, игра 2,5 с
TOTAL = sum(n for _, n in FOLDERS)                     # 1020
ZMAX = 1.35
PUSH = 0.06

FONT_P = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans16pt-Bold.ttf"


@functools.lru_cache(maxsize=None)
def font(px: int):
    return ImageFont.truetype(str(FONT_P), px)


B.font = font                                          # ширины строк и переносы — этим шрифтом

NOCID = B.NOCID
TRACKS = [str(NOCID / f) for f in ("house_618587.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3",
                                    "warm_acoustic_232912.mp3", "funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3",
                                    "hiphop90s_617537.mp3", "hiphop_525029.mp3", "house_538759.mp3", "house_614889.mp3",
                                    "trap_512482.mp3", "trap_591318.mp3", "phonk_633169.mp3")]

# ── тексты: ТЗ + 2143 + новые ─────────────────────────────────────────────────────────────────────────────────────
SHORT_NEW2 = [
    ("Guys WHO made this game", "i said “five minutes” and now i own a vault 😭"),
    ("I could KISS whoever invented this", "my bank has a longer line than the coffee shop"),
    ("I love Gen Z bc WDYM i’m a bank owner", "on my lunch break 😭"),
    ("No bc WHO came up with this", "i just hired a security guard for my own bank 💀"),
    ("Literally who invented this", "i’m the CEO of a bank and i’m still in bed"),
    ("Guys, literally WHO INVENTED THIS", "i got a promotion and i’m the one who gave it 😭"),
    ("I could KISS whoever made this", "my bank just opened a new floor and i screamed"),
    ("I love Gen Z bc WDYM someone made a game", "where i’m finally the boss of the bank 😭"),
    ("Whoever made this game, thank you", "i have customers now. CUSTOMERS"),
    ("No seriously WHO invented this", "the line outside my bank is longer than my to-do list"),
    ("Guys WHO let me open a bank", "i can’t even fold a fitted sheet 💀"),
    ("I could KISS whoever came up with this", "i check on my bank like it’s my baby 😭"),
    ("Literally WHO made this bc", "i just opened branch number three"),
    ("I love Gen Z bc WDYM i run a bank now", "and i still can’t parallel park 😭"),
    ("Guys WHO invented this", "i upgraded the vault before i made breakfast"),
    ("I could KISS whoever made this game", "my bank never closes and neither do i 💀"),
    ("No bc literally WHO came up with this", "i keep saying “my employees” out loud"),
    ("Whoever invented this, call me", "i want to thank you in person. i own a bank 😭"),
    ("I love Gen Z bc WDYM this is my bank", "like i actually built it from one counter"),
    ("Guys, WHO made this", "i was supposed to be asleep two branches ago 💀"),
    ("I could KISS whoever put this on my phone", "look at the line. LOOK at it 😭"),
    ("Literally who invented this", "i went from one teller to a whole building"),
    ("No seriously WHO made this game", "my bank is doing better than my group chat"),
    ("I love Gen Z bc WDYM i can just own a bank", "between classes 😭"),
    ("Guys WHO came up with this", "i’m expanding again and nobody can stop me"),
]
STORY_NEW2 = [
    "my boyfriend said “sorry i’m late, there was a rush at the bank.” he was home the whole time. he meant the line in Idle Bank Tycoon. i made him dinner anyway 😭",
    "i told my best friend i can’t go out tonight because i’m opening a new branch. she asked where. i said “on my phone.” she came over and now she’s running the vault in Idle Bank Tycoon 💀",
    "my boyfriend asked me to be his “regional manager.” i said yes before i asked what it meant. it means i watch his bank in Idle Bank Tycoon while he showers 😭",
    "my little brother asked what i do all day and i said i run a bank. he didn’t believe me so i showed him Idle Bank Tycoon. now he calls me “the boss” at dinner",
    "my boyfriend woke me up at 2am to whisper “the vault is full.” i thought something happened. he was showing me his bank in Idle Bank Tycoon. i went back to sleep proud of him 💀",
    "i was on a first date and said “sorry, i need to check on my bank.” he looked so impressed. i opened Idle Bank Tycoon. he asked if he could have a branch 😭",
    "my mom asked why i was smiling at my phone and i said “business is good.” she thought i got a new job. it was my bank in Idle Bank Tycoon. i let her believe it",
    "my boyfriend told his friends he opened a second location this weekend. they all said congrats. nobody asked where. it was his bank in Idle Bank Tycoon and he took the compliments 😭",
    "i said “hold on, i have a customer” on the phone with my sister. she waited. it was a customer in my bank in Idle Bank Tycoon. she still asks how business is going 💀",
    "my roommate asked me to keep it down because i kept saying “yes!! another one!!” it was the line outside my bank in Idle Bank Tycoon. now she asks for updates every morning",
    "my boyfriend said “we need to talk about the bank” and my heart dropped. he wanted to decide together which floor to upgrade next in Idle Bank Tycoon. we voted 😭",
    "i was waiting at the dentist and by the time they called my name i had opened two new branches in Idle Bank Tycoon. i asked if i could finish this one first 💀",
]
# юзер 10.12: «слово банк и тп … надо как то скрывать» — как 2143 ⭐: без денежных слов, «bank» → «b⭐nk»
if OPEN:
    SHORT, STORY, BRAND = list(B.SHORT + SHORT_NEW2), list(B.STORY + STORY_NEW2), "Idle Bank Tycoon"
else:
    SHORT = [(B._star(a), B._star(b)) for a, b in B.SHORT + SHORT_NEW2 if not B._MONEY.search(a + " " + b)]
    STORY = [B._star(t) for t in B.STORY + STORY_NEW2 if not B._MONEY.search(t)]
    BRAND = B._star("Idle Bank Tycoon")
B.SHORT, B.STORY = SHORT, STORY

# Свой текст почти у каждого ролика (юзер 10.12: «можешь даж текста немного редачить»): хук = «зачин» × «развязка»
# (зачины ТЗ + новые, развязки — вторые строки, которые читаются сами по себе) + часть пар ТЗ как есть; эмодзи в конце
# меняется; в историях — bf/boyfriend, bc/because, эмодзи.
OPENERS = ["Guys, literally WHO INVENTED THIS", "I could KISS whoever made this game", "No seriously WHO came up with this",
           "Literally who invented this", "Guys WHO made this", "I could KISS whoever came up with this",
           "Guys WHO made this game", "I could KISS whoever invented this", "No bc WHO came up with this",
           "Literally WHO made this", "Guys WHO invented this", "No seriously WHO invented this",
           "I could KISS whoever made this", "Okay but WHO came up with this game", "Not me obsessed with this game",
           "Why did nobody tell me about this game", "Someone tell me who made this"]
_TIED = ("like ", "and ", "where ", "because", "those ", "between", "on my ", "i need to kiss", "i want to thank",
         "i have customers", "look at the line", "lying in bed", "and mean")
PUNCH = sorted({b for a, b in SHORT if not a.startswith("I love Gen Z") and not a.endswith(" bc") and not b.startswith(_TIED)})
_EMO_END = re.compile(r"\s*[\U0001F480\U0001F62D\U0001F979]+\s*$")


def is_bf(t: str) -> bool:
    return bool(re.search(r"\b(boyfriend|bf)\b", t)) and not t.startswith("my dad")


def emo(t: str, rng) -> str:
    return re.sub(r"\s+", " ", _EMO_END.sub("", t)).strip() + rng.choice(("", " 😭", " 💀", " 😭", " 🥹"))


def story_var(t: str, rng) -> str:
    if rng.random() < 0.4:
        t = re.sub(r"\bmy boyfriend\b", "my bf", t)
    if rng.random() < 0.35:
        t = re.sub(r"\bbecause\b", "bc", t)
    return emo(t, rng)
B.KEEP = B.KEEP + ("fill up", "come here", "came up with", "come up with", "own a bank", "a whole bank", "on my phone", "first date", "regional manager", "to-do list", "fitted sheet", "lunch break",
                   "security guard", "branch number three", "parallel park")
B.KEEP = B.KEEP if OPEN else tuple(B._star(k) for k in B.KEEP)

# Телефоны в б-роллах заново размечены по кадрам 10.12 (output/_work/2180/phones.jpg): в 2143 у части клипов рамка была
# мельче/ниже телефона → текст снизу наезжал на экран (R10, R11, R18, R19…). Центр x, y и полувысота — доли кадра.
PHONE = {"R09": (.28, .77, .17), "R11": (.55, .70, .19), "R12": (.72, .60, .14), "R13": (.78, .60, .14),
         "R15": (.69, .72, .17), "R17": (.38, .74, .20), "R16": (.48, .36, .28), "R14": (.55, .45, .29),
         "R10": (.50, .36, .26), "R06": (.55, .36, .33), "R07": (.55, .37, .30), "R08": (.55, .36, .30),
         "R04": (.45, .26, .26), "R01": (.40, .30, .19), "R02": (.60, .36, .22), "R18": (.40, .70, .27),
         "R19": (.45, .45, .40)}
B.GAME = [(g[0], g[1], g[2], *PHONE[g[0]], g[6]) for g in B.GAME]

# ── стили текста ──────────────────────────────────────────────────────────────────────────────────────────────────
B.STY.update({
    "clean": dict(lh=1.2, gap=0.32, padx=0.0, pady=0.2),        # хуки: белый TikTok Sans Bold + мягкая тень
    "cleans": dict(lh=1.22, gap=0.38, padx=0.0, pady=0.2),      # истории: то же, мельче
})
WHITE = (255, 255, 255, 255)


def shadowed(txt: Image.Image) -> Image.Image:
    """Белый текст без обводки и плашек: плотная короткая тень + широкий мягкий ореол — читается и на белом столе."""
    a = txt.getchannel("A")
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for blur, k, dy in ((14, 0.42, 2), (3, 0.6, 2)):
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(a.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * k)))
        layer_ = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        layer_.paste(sh, (0, dy), sh)
        out = Image.alpha_composite(out, layer_)
    return Image.alpha_composite(out, txt)


def text_img2(rows, px: int, lh: int, style: str) -> Image.Image:
    f = font(px)
    asc, desc = f.getmetrics()
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    sw = max(3, round(px * 0.075))                    # юзер 10.12: «текстам нужна черный outline» — без тени
    for y, ln in rows:
        w = B.lw(ln, px)
        B.draw_line(txt, d, (W - w) / 2, y + (lh - asc - desc) / 2 + asc, ln, px, WHITE, sw)
    return txt


@functools.lru_cache(maxsize=None)
def layout(kind: str, text, style: str, region: tuple, width: int, pxmax: int) -> tuple:
    """Как B.layout, но без строк из одного слова («watching», «Whoever»): шрифт мельчит до 16 px ради переносов."""
    st = B.STY[style]
    y0, y1, side = region
    blocks = list(text) if kind == "short" else B.story_blocks(text)
    best = None
    for px in range(pxmax, 31, -2):
        lh, gap, pady = int(px * st["lh"]), int(px * st["gap"]), int(px * st["pady"])
        bl = [B.wrap(b, px, width - 2 * int(px * st["padx"])) for b in blocks]
        h = sum(len(b) * lh for b in bl) + gap * (len(bl) - 1)
        if h + 2 * pady > y1 - y0:
            continue
        lone = any(len(b) > 1 and any(len(ln.split()) == 1 for ln in b) for b in bl)
        if best is None or not lone:
            best = (px, lh, gap, pady, bl, h)
        if not lone or px <= best[0] - 16:
            break
    px, lh, gap, pady, bl, h = best
    y = {"top": y0 + pady, "bottom": y1 - pady - h, "center": (y0 + y1 - h) // 2}[side]
    rows = []
    for b in bl:
        for ln in b:
            rows.append((y, ln))
            y += lh
        y += gap
    return px, lh, tuple(rows), (rows[0][0] - pady, rows[-1][0] + lh + pady)


def layer(v: dict) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    kind = "story" if v["concept"] == "H" else "short"
    import hashlib
    hs = hashlib.md5(repr(v["text"]).encode()).hexdigest()[:10]
    name = f"w_{v['style']}_{kind}_{hs}_{v['region'][2]}_{v['region'][0]}_{v['width']}"
    p = LAY / f"{name}.png"
    if p.exists() and p.with_suffix(".xy").exists():
        x, y = map(int, p.with_suffix(".xy").read_text().split())
        return p, x, y
    px, lh, rows, _ = layout(kind, v["text"], v["style"], tuple(v["region"]), v["width"], v["pxmax"])
    return B.save_layer(text_img2(rows, px, lh, v["style"]), name)


BRAND_H = 52


def brand_layer(y: int) -> tuple[Path, int, int]:
    """«Idle B⭐nk Tycoon» мелкой строкой (ТЗ: на склейке с геймплеем) — белым с тенью, без плашки."""
    LAY.mkdir(parents=True, exist_ok=True)
    name = f"brand3{'o' if OPEN else ''}_{y}"
    p = LAY / f"{name}.png"
    if p.exists() and p.with_suffix(".xy").exists():
        x, yy = map(int, p.with_suffix(".xy").read_text().split())
        return p, x, yy
    px = 34
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = B.lw(BRAND, px)
    B.draw_line(img, d, (W - w) / 2, y + BRAND_H / 2 + px * 0.36, BRAND, px, WHITE, 3)
    return B.save_layer(img, name)


# ── план ──────────────────────────────────────────────────────────────────────────────────────────────────────────
# Юзер 10.12 по тестам v2: «нету жёсткого монтажа… оч похоже на то, что уже было» → три схемы, которых в 2143 не было:
#   G «под бит»: лицо (общий → джамп-кат крупно) → ОДНА смена на игру → внутри игры 2–3 склейки точно на удары,
#     кроп общий ↔ ближе (юзер 10.12: бесконечное чередование лицо ↔ игра — «психопатский монтаж, не смотрибельно»);
#   I «фейскам»: реакция на весь экран → игра на весь экран, а лицо продолжает реагировать в скруглённом окне в углу
#     (угол — где нет телефона), посреди игры резкий наезд;
#   H «квадрат 1:1» (истории): видео квадратом в центре, чёрное сверху/снизу, история на чёрном; внутри она → игра → она
#     (про парня — она → он → игра), склейки рывком.
GRADES = {"n": "eq=contrast=1.03:saturation=1.05", "warm": "colorbalance=rs=0.04:bs=-0.03,eq=saturation=1.04",
          "cool": "colorbalance=rs=-0.02:bs=0.04", "soft": "eq=contrast=0.96:brightness=0.015:saturation=0.97"}
SQ_Y = 660                                             # H: квадрат 1080×1080 с y=660
# I: человек без фона (RVM, output/_work/2180/matte_2180.py) крупно в нижнем углу, низ — за краем кадра, как в Skinive
# 2000 / 1694 (юзер 10.12: прямоугольное окно «неоч», круг «тоже говно» — «как делали в углу человека по скиниву»).
MATTE = ROOT / "output" / "_work" / "2180" / "matte"   # вырезы людей (RVM) из 2180
FACE_AT = {"F1": (.35, 190), "F2": (.34, 280), "F3": (.43, 315), "F4": (.43, 690), "F5": (.44, 345), "F6": (.43, 315),
           "F7": (.37, 280)}                           # центр лица по высоте (доля кадра), ширина лица, px из 1080
CUT_FX = {"left": 320, "right": 760}                   # центр лица выреза по x (справа — левее колонки кнопок)
CUT_FY = 1320


def out_path(j: int) -> Path:
    a = 0
    for name, n in FOLDERS:
        if j < a + n:
            return ROOT / "output" / name / f"{ID}_idlebank_{j - a + 1:03d}_1.mp4"
        a += n
    raise IndexError(j)


@functools.lru_cache(maxsize=None)
def beats(mus: str, mss: float) -> tuple:
    """Удары трека в окне [mss, mss+6] (скачки громкости), с, не чаще 0.2 с."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{mss:.1f}", "-t", f"{DUR}", "-i", mus, "-ac", "1", "-ar",
                          "11025", "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    hop = 256
    n = len(x) // hop
    if n < 10:
        return ()
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    fl = np.convolve(np.maximum(0, np.diff(e, prepend=e[0])), np.ones(3) / 3, "same")
    thr = fl.mean() + 0.8 * fl.std()
    out = []
    for i in range(1, n - 1):
        if fl[i] > thr and fl[i] >= fl[i - 1] and fl[i] >= fl[i + 1]:
            t = i * hop / 11025
            if not out or t - out[-1] > 0.2:
                out.append(round(t, 3))
    return tuple(out)


def mss_of(v: dict) -> float:
    mus = TRACKS[v["track"]]
    return round(min(v["mss"], max(0.0, B.dur(mus) - DUR - 1)), 1)


ZW, ZC = 1.0, ZMAX                                     # лицо: общий план и крупно (кап зума 1,35 — правило 23.11)


@functools.lru_cache(maxsize=None)
def motion(clip: str):
    """Сколько меняется кадр клипа реакции (кадр i → i+1, сглажено): пик = самый сильный момент реакции."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(B.SRC / "px" / f"{clip}.mp4"), "-vf",
                          f"fps={FPS},scale=64:114,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8)
    a = a[:len(a) // (64 * 114) * 64 * 114].reshape(-1, 114, 64).astype(np.float32)
    return np.convolve(np.abs(np.diff(a, axis=0)).mean((1, 2)), np.ones(5) / 5, "same")


def peak_cut(clip: str, tf: float, win: tuple, bt: tuple) -> float:
    """Через сколько секунд от tf зумить: на пик реакции в окне win (если рядом удар трека ±0,12 с — на удар)."""
    m = motion(clip)
    lo, hi = round((tf + win[0]) * FPS), round((tf + win[1]) * FPS)
    seg = m[lo:hi]
    t = (lo + int(seg.argmax())) / FPS - tf if len(seg) else (win[0] + win[1]) / 2
    near = [b for b in bt if abs(b - t) <= 0.12 and win[0] <= b <= win[1]]
    t = near[0] if near else t
    return round(t * FPS) / FPS


def snaps(t0: float, t1: float, bt: tuple, rng, first: tuple, hold: tuple = (0.55, 0.9)) -> list:
    """Границы «общий / зум / общий …» на отрезке [t0, t1]: первый план first с, дальше по hold с, на удары трека."""
    cts, cur, (lo, hi) = [], t0, first
    while (nxt := round(next_cut(bt, cur, lo, hi, rng) * FPS) / FPS) <= t1 - 0.5:
        cts.append(nxt)
        cur, (lo, hi) = nxt, hold
    return [t0] + cts + [t1]


def next_cut(bt: tuple, cur: float, lo: float, hi: float, rng) -> float:
    """Следующая склейка через lo–hi с — на первый удар трека в этом окне (нет удара — случайно в окне)."""
    c = [x for x in bt if lo <= x - cur <= hi]
    return c[0] if c else cur + rng.uniform(lo, hi)


def phone_box(g: tuple, fit: dict) -> tuple:
    """Телефон на выходе (x0, y0, x1, y1) по разметке PHONE и кропу fit (кадр 1080×1920)."""
    _, _, _, sx, sy, half, _ = g
    k = W / fit["cw"]
    cx, cy, hh = (sx * W - fit["x0"]) * k, (sy * H - fit["y0"]) * k, half * H * k
    hw = hh * 0.5
    return cx - hw, cy - hh, cx + hw, cy + hh


def plan(seed: int = 2337) -> list[dict]:
    """План с кэшем на диске (4100 строк считаются ~6 мин; ноутбук и перезапуски берут готовый)."""
    import pickle
    cache = WORK / f"plan_{seed}_{TOTAL}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    rows = _plan(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(cache.name + f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(rows))
    tmp.replace(cache)
    return rows


def _plan(seed: int = 2180) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}
    trng = random.Random(seed + 3)
    korder = list(range(len(STORY)))
    random.Random(seed + 2).shuffle(korder)
    seen_txt: set = set()

    def hook():
        for _ in range(200):
            if trng.random() < 0.25:                   # пара ТЗ/2143/новая как есть (эмодзи — свой)
                a, b = trng.choice(SHORT)
            else:                                      # зачин × развязка
                a, b = trng.choice(OPENERS), trng.choice(PUNCH)
            t = (a, emo(b, trng))
            if t not in seen_txt:
                seen_txt.add(t)
                return t
        return t

    def story(i):
        for _ in range(50):
            t = story_var(STORY[korder[i % len(STORY)]], trng)
            if t not in seen_txt:
                break
        seen_txt.add(t)
        return t

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.2)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    def take_face(sex, d, skip=()):
        fs = [f for f in B.FACES if (sex is None or f[4] == sex) and f[2] - f[1] >= d + 0.2 and f[0] not in skip]
        if not fs:
            return None
        f = least(fs, lambda f: f"{f[0]}_{f[1]}")
        return f, round(rng.uniform(f[1], f[2] - d - 0.1), 2)

    def face_part(sex):
        """Лицо 3,5 с из одного клипа: (окно, t, длительность) общего плана и крупного; крупный — с пика реакции."""
        ff = take_face(sex, FACE_T + 0.1)
        if ff and rng.random() < 0.8:
            f, tf = ff
            d1 = peak_cut(f[0], tf, (1.4, 2.1), bt)
            return (f, tf, d1), (f, round(tf + d1, 3), FACE_T - d1)
        d1 = round(rng.uniform(1.6, 2.0) * FPS) / FPS                     # клип из коротких окон: зум на стыке окон
        run = take_face_run(sex, [d1, FACE_T - d1], [0.0, 0.0])
        if not run:
            return None
        (fa, ta), (fb_, tb) = run
        return (fa, ta, d1), (fb_, tb, FACE_T - d1)

    def game_pieces(g, sp, tg, crops, gd, flash):
        """Игра без скачков времени: общий ↔ ближе резкими склейками (зум держится до следующего удара)."""
        out = []
        for i, d in enumerate(gd):
            out.append(dict(kind="game", d=d, flash=flash and i == 0,
                            sg=dict(clip=g[0], speed=sp, t=round(tg, 2), **crops[i % 2])))
            tg += d * sp
        return out

    def take_face_run(sex, durs, gaps, skip=()):
        """Кадры лица подряд из одного клипа; не влезает в окно — следующее окно того же клипа (джамп-кат)."""
        fs = [f for f in B.FACES if (sex is None or f[4] == sex) and f[0] not in skip]
        cands = []
        for f0 in fs:
            ws = sorted([f for f in fs if f[0] == f0[0] and f[1] >= f0[1]], key=lambda f: f[1])
            t, wi, out = f0[1] + rng.uniform(0, max(0.0, f0[2] - f0[1] - durs[0] - 0.3)), 0, []
            for d, gp in zip(durs, gaps):
                while wi < len(ws) and max(t, ws[wi][1]) + d + 0.1 > ws[wi][2]:
                    wi += 1
                if wi >= len(ws):
                    break
                t = max(t, ws[wi][1])
                out.append((ws[wi], round(t, 2)))
                t += d + gp
            if len(out) == len(durs):
                cands.append(out)
        if not cands:
            return None
        return least(cands, lambda o: f"{o[0][0][0]}_{o[0][0][1]}")

    def take_game(d, wall=None, square=False, ok=None):
        cands = []
        for g in B.GAME:
            sp = next((s for s in g[6] if (g[2] - g[1]) >= d * s + 0.25), None)
            if sp is None:
                continue
            if square:
                if g[5] > 0.27:                        # огромный телефон в квадрат не влезает
                    continue
                cands.append((g, sp, None, None))
                continue
            fit = B.fit_game(g, wall, H, rng)
            if not fit:
                continue
            fit2 = (B.fit_game(g, wall, H, rng, zlo=min(fit["z"] + 0.28, ZMAX))
                    or B.fit_game(g, wall, H, rng, zlo=min(fit["z"] + 0.2, ZMAX))
                    or B.fit_game(g, wall, H, rng, zlo=min(fit["z"] + 0.12, 1.3)) or fit)
            extra = ok(g, fit, fit2) if ok else True    # у каждого кандидата — своё место окна реакции
            if not extra:
                continue
            cands.append((g, sp, (fit, fit2), extra))
        if not cands:
            return None
        g, sp, fits, extra = least(cands, lambda c: f"{c[0][0]}")
        return g, sp, fits, round(rng.uniform(g[1], g[2] - d * sp - 0.15), 2), extra

    def sq_crop(cx, cy, side):
        side = int(min(W, max(W / ZMAX, side))) // 2 * 2
        return dict(x0=round(min(max(cx - side / 2, 0), W - side)), y0=round(min(max(cy - side / 2, 0), H - side)),
                    cw=side, ch=side, z=round(W / side, 3))

    rows, ns, nk = [], 0, 0
    for j in range(TOTAL):
        concept = "GIH"[j % 3]
        v = dict(j=j, concept=concept, track=least(range(len(TRACKS)), lambda i: f"mus_{i}"),
                 mss=round(rng.uniform(25, 70), 1), grade=rng.choice(list(GRADES)))
        flip = rng.random() < 0.5
        for _ in range(80):
            pieces = []
            if concept in "GI":
                text = hook()
                side = "top" if (concept == "I" or rng.random() < 0.7) else "bottom"
                region = (240, 780, "top") if side == "top" else (1020, 1515, "bottom")
                v.update(text=text, style="clean", region=region, width=rng.choice((780, 740)), pxmax=64, square=False)
                _, _, _, (top, bot) = layout("short", text, "clean", region, v["width"], 64)
                by = bot + 24 if side == "top" else top - 24 - BRAND_H
                wall = (0.0, (by + BRAND_H + 6) / H) if side == "top" else (by / H, 1.0)
                v["brand_y"] = by
            # юзер 14.12 по тестам с частыми зумами: «бессмысленно, как попало, спамишь… зум можно ближе и держать
            # больше». Теперь два зума на ролик, каждый к месту: на лице — в момент самой сильной реакции (пик движения
            # в клипе, подтянут к удару трека), крупно и держим до смены на игру; на игре — общий план, чтобы увидеть
            # телефон, потом на удар ближе к экрану и держим до конца. Возврат на общий — сама склейка на игру.
            bt = beats(TRACKS[v["track"]], mss_of(v))
            gp = round(next_cut(bt, FACE_T, 1.0, 1.35, rng) * FPS) / FPS          # зум на игре: на удар, держим ≥ 1,15 с
            gd = [gp - FACE_T, DUR - gp]
            gfl = rng.random() < 0.4                   # белая вспышка на смене лицо → игра
            if concept in "GI":
                top = v["region"][2] == "top"
                uyw = rng.uniform(0.40, 0.46)
                uyc = 0.47 if top else 0.40            # крупно: глаза ниже текста сверху / выше текста снизу
            if concept == "G":                         # лицо: общий → крупно на пике реакции (держим) → игра: общий → ближе
                fr_ = face_part(None)
                gg = take_game(DUR - FACE_T + 0.1, wall)
                if not fr_ or not gg:
                    continue
                (f1, t1, d1), (f2, t2, d2) = fr_
                g, sp, fits, tg, _ = gg
                pieces = [dict(kind="face", d=d1, sg=dict(clip=f1[0], t=t1, flip=flip, **B.face_crop(f1, H, ZW, uy=uyw))),
                          dict(kind="face", d=d2, sg=dict(clip=f2[0], t=t2, flip=flip, **B.face_crop(f2, H, ZC, uy=uyc)))]
                pieces += game_pieces(g, sp, tg, fits, gd, gfl)
                v.update(pieces=pieces)
                ns += 1
            elif concept == "I":                       # фейскам: лицо (общий → крупно) → игра, реакция дальше в углу
                ff = take_face(None, DUR + 0.1, skip=("F7",))   # F7: сидит за монитором — вырез обрезан ровной линией
                if not ff:
                    continue
                f, tf = ff

                fy_, fw_ = FACE_AT[f[0]]
                cs = min(0.72, max(0.5, 215 / fw_))
                cw_, chh_ = round(W * cs / 2) * 2, round(H * cs / 2) * 2
                cy_ = int(max(CUT_FY - fy_ * chh_, H - chh_)) // 2 * 2
                ftop = cy_ + fy_ * chh_ - 0.95 * fw_ * cs           # макушка выреза

                def ok(g, fit, fit2):
                    """Вырез в нижнем углу; кадр игры сдвигаем вбок, чтобы телефон ушёл от человека и остался целиком."""
                    for y in (0,):
                        good = []
                        for nm, fx in CUT_FX.items():
                            x = (fx - cw_ // 2) // 2 * 2
                            hw_ = 0.75 * fw_ * cs                          # голова и плечи (ниже — за краем кадра)
                            boxes = ((fx - hw_, ftop, fx + hw_, CUT_FY + 0.12 * chh_),
                                     (x + 0.02 * cw_, CUT_FY + 0.12 * chh_, x + 0.98 * cw_, H))
                            def place(ft):                                 # свой сдвиг вбок для каждого кропа
                                for fr in [None] + [i / 8 for i in range(9)]:
                                    f_ = ft if fr is None else dict(ft, x0=round(fr * (W - ft["cw"])))
                                    pb = phone_box(g, f_)
                                    core = (pb[0], pb[1], pb[2], pb[1] + 0.78 * (pb[3] - pb[1]))  # плечо может зайти на
                                    if pb[0] >= 50 and pb[2] <= W - 50 and all(              # низ телефона (кнопки)
                                            q[2] < bx[0] or q[0] > bx[2] or q[3] < bx[1] or q[1] > bx[3]
                                            for bx, q in zip(boxes, (pb, core))):
                                        return f_
                                return None
                            f1, f2 = place(fit), place(fit2)
                            if f1 and f2:
                                good.append(((x, cy_), f1, f2))
                        if good:
                            return rng.choice(good)
                    return None

                gg = take_game(DUR - FACE_T + 0.1, wall, ok=ok)
                if not gg:
                    continue
                g, sp, _, tg, (cslot, fit1, fit2) = gg
                d1 = peak_cut(f[0], tf, (1.5, 2.1), bt)
                pieces = [dict(kind="face", d=d1, sg=dict(clip=f[0], t=tf, flip=flip, **B.face_crop(f, H, ZW, uy=uyw))),
                          dict(kind="face", d=FACE_T - d1, sg=dict(clip=f[0], t=round(tf + d1, 3), flip=flip,
                                                                    **B.face_crop(f, H, ZC, uy=uyc)))]
                pieces += game_pieces(g, sp, tg, (fit1, fit2), gd, gfl)
                cam = dict(clip=f[0], t=round(tf + FACE_T + 0.03, 2), flip=flip, cw=cw_, ch=chh_)
                v.update(pieces=pieces, cam=dict(sg=cam, start=FACE_T, slot=cslot))
                ns += 1
            else:                                      # H: квадрат 1:1, история на чёрном
                text = story(nk)
                v.update(text=text, style="cleans", region=(190, SQ_Y - BRAND_H - 14, "bottom"),
                         width=rng.choice((780, 760)), pxmax=44, square=True, brand_y=SQ_Y - BRAND_H - 4)
                def fsq(f, z, k=0.1):
                    return sq_crop(W / 2, f[3] * H + k * H, W / z)

                gg = take_game(DUR - FACE_T + 0.1, square=True)
                if not gg:
                    continue
                g, sp, _, tg, _ = gg
                gsq = sq_crop(g[3] * W, g[4] * H, 2 * g[5] * H * 1.25)
                gsq2 = sq_crop(g[3] * W, g[4] * H, gsq["cw"] / 1.3)
                if is_bf(text):                        # она (общий) → он сразу крупно (держим) → игра
                    a = round(next_cut(bt, 0.0, 1.8, 2.1, rng) * FPS) / FPS
                    ff, mm = take_face("f", a), take_face("m", FACE_T - a)
                    if not (ff and mm):
                        continue
                    pieces = [dict(kind="face", d=a, sg=dict(clip=ff[0][0], t=ff[1], flip=flip, **fsq(ff[0], 1.02))),
                              dict(kind="face", d=FACE_T - a, sg=dict(clip=mm[0][0], t=mm[1], flip=not flip,
                                                                       **fsq(mm[0], ZC, 0.04)))]
                else:                                  # она: общий → крупно на пике реакции (держим) → игра
                    fr_ = face_part("f")
                    if not fr_:
                        continue
                    (f1, t1, d1), (f2, t2, d2) = fr_
                    pieces = [dict(kind="face", d=d1, sg=dict(clip=f1[0], t=t1, flip=flip, **fsq(f1, 1.02))),
                              dict(kind="face", d=d2, sg=dict(clip=f2[0], t=t2, flip=flip, **fsq(f2, ZC, 0.04)))]
                pieces += game_pieces(g, sp, tg, (gsq, gsq2), gd, gfl)
                v.update(pieces=pieces)
                nk += 1
            break
        else:
            raise SystemExit(f"{ID}: строка {j} ({concept}) — не собрал план")
        for p in v["pieces"]:
            assert p["sg"]["z"] * (1 + p["sg"].get("pz", 0)) <= ZMAX + 1e-6, f"{j}: зум > {ZMAX}"
        rows.append(v)
    return rows


# ── сборка ────────────────────────────────────────────────────────────────────────────────────────────────────────
def chain(i: int, sg: dict, nfr: int, oh: int, grade: str, punch: bool, flash: bool) -> str:
    c = f"[{i}:v]fps={FPS},setsar=1"
    if sg.get("flip"):
        c += ",hflip"
    P = sg.get("pz", 0)
    z = {"in": f"1+{P}*on/{nfr}", "out": f"1+{P}*(1-on/{nfr})"}.get(sg.get("push"), "1")
    if punch:                                          # рывок зума на склейке: крупнее → норма за 5 кадров
        zs = min(1.1, (ZMAX + 0.05) / sg["z"])
        if zs > 1.01:
            z = f"max({z},if(lt(on,5),{zs:.3f}-{(zs - 1) / 5:.4f}*on,1))"
    if z != "1":
        dx = sg.get("dx", 0)
        c += (f",scale={int(W * 1.2) // 2 * 2}:{int(oh * 1.2) // 2 * 2},zoompan=z='{z}':d=1:"
              f"x='(iw-iw/zoom)*(0.5+{dx / 2:.3f}*(on/{nfr}-0.5))':y='ih*0.42*(1-1/zoom)':s={W}x{oh}:fps={FPS}")
    if flash:
        c += ",fade=t=in:s=0:n=4:color=white"
    c += f",{GRADES[grade]},tpad=stop_mode=clone:stop_duration=0.5,format=yuv420p"
    return c + f",trim=end_frame={nfr},setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N[s{i}];"


def cut_fade(cw: int, ch: int, side: str) -> Path:
    """Плавный край выреза с внутренней стороны: плечи в исходнике до края кадра — без ровной вертикальной линии."""
    dst = LAY / f"cutfade_{cw}x{ch}_{side}.png"
    if not dst.exists():
        import numpy as np
        LAY.mkdir(parents=True, exist_ok=True)
        u = np.clip((np.arange(cw) / (cw - 1) - 0.0) / 0.2, 0, 1)        # 0 → 1 на первых 20 % ширины
        u = u * u * (3 - 2 * u)
        row = u if side == "left" else u[::-1]
        Image.fromarray(np.tile((row * 255).astype(np.uint8), (ch, 1)), "L").save(dst)
    return dst


def prebuild(rows: list[dict]) -> None:
    """Все слои текста и строки игры — заранее (потоки сборки только читают их)."""
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda v: (layer(v), brand_layer(v["brand_y"])), rows))
    for v in rows:                                     # края выреза — тоже заранее (потоки и ноутбук только читают)
        if v.get("cam"):
            sg, (x, _) = v["cam"]["sg"], v["cam"]["slot"]
            cut_fade(sg["cw"], sg["ch"], "left" if x + sg["cw"] > W else "right")


def render(v: dict, dest: Path) -> None:
    pcs = v["pieces"]
    oh = W if v.get("square") else H
    fr = [int(round(p["d"] * FPS)) for p in pcs]
    fr[-1] = NF - sum(fr[:-1])
    ins, fc = [], ""
    for i, (p, n) in enumerate(zip(pcs, fr)):
        ins += B.gin(p["sg"], n / FPS, oh)
        fc += chain(i, p["sg"], n, oh, v["grade"], p.get("punch", False), p.get("flash", False))
    k = len(pcs)
    fc += "".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,settb=1/{FPS},setpts=N[cv];"
    cur = "cv"
    if v.get("square"):
        fc += f"color=black:s={W}x{H}:r={FPS}:d={DUR}[bk];[bk][cv]overlay=0:{SQ_Y}:shortest=1[sq];"
        cur = "sq"
    if v.get("cam"):                                   # человек без фона поверх игры (до конца ролика)
        cm = v["cam"]
        st, (x, y), sg = cm["start"], cm["slot"], cm["sg"]
        n0 = round(st * FPS)
        nn = NF - n0
        for src in (B.SRC / "px" / f"{sg['clip']}.mp4", MATTE / f"{sg['clip']}_a.mp4"):
            ins += ["-ss", f"{sg['t']:.3f}", "-t", f"{nn / FPS + 0.4:.2f}", *G.gpu_input(src, resize=(sg["cw"], sg["ch"]))]
        ins += ["-i", str(cut_fade(sg["cw"], sg["ch"], "left" if x + sg["cw"] > W else "right"))]
        fl = ",hflip" if sg.get("flip") else ""
        tail = f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={nn},setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N+{n0}"
        fc += (f"[{k}:v]fps={FPS},setsar=1{fl},{GRADES[v['grade']]},{tail},format=yuva420p[cf];"
               f"[{k + 1}:v]fps={FPS},setsar=1{fl},{tail},format=gray[ca0];"
               f"[{k + 2}:v]format=gray,loop=loop={nn}:size=1:start=0,trim=end_frame={nn},settb=1/{FPS},setpts=N+{n0}[gr];"
               f"[ca0][gr]blend=all_mode=multiply[ca];[cf][ca]alphamerge[cut];"
               f"[{cur}][cut]overlay={x}:{y}:eof_action=pass[w2];")
        cur = "w2"
        k += 3
    t0, spans = 0.0, []
    for p, n in zip(pcs, fr):
        if p["kind"] == "game":
            spans.append((t0, t0 + n / FPS))
        t0 += n / FPS
    en = "+".join(f"between(t,{a:.3f},{b - 0.001:.3f})" for a, b in spans)
    png, x, y = layer(v)
    bp, bx, byy = brand_layer(v["brand_y"])
    ins += ["-i", str(png), "-i", str(bp)]
    fc += (f"[{cur}][{k}:v]overlay={x}:{y}[b1];"
           f"[b1][{k + 1}:v]overlay={bx}:{byy}:enable='{en}',format=yuv420p[v];")
    mus = TRACKS[v["track"]]
    mss = mss_of(v)
    ins += ["-ss", f"{mss:.1f}", "-i", mus]
    fc += f"[{k + 2}:a]{B.AFX},{B.loud(mus, mss)},aresample=44100[a]"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(3):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "128k", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True)
        err = r.stderr[-600:]
        if r.returncode == 0 and B.nframes(tmp) == NF:
            tmp.replace(dest)
            return
        tmp.unlink(missing_ok=True)
        time.sleep(1 + 2 * att)
    raise RuntimeError(f"{dest.name}: {err}")


def test(only: str = "GIH") -> int:
    rows = plan()
    pick = []
    for c in only:
        sf, sg = set(), set()
        for v in rows:
            p0 = v["pieces"]
            gclip = next(p["sg"]["clip"] for p in p0 if p["kind"] == "game")
            if v["concept"] != c or p0[0]["sg"]["clip"] in sf:
                continue
            if c == "H" and sum(1 for p in pick if p["concept"] == "H" and is_bf(p["text"]) == is_bf(v["text"])) >= 2:
                continue
            if c != "G" and gclip in sg and len(sg) < 2:
                continue
            pick.append(v)
            sf.add(p0[0]["sg"]["clip"])
            sg.add(gclip)
            if sum(1 for p in pick if p["concept"] == c) == 3:
                break
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        if f.name.split("_")[1][0] in only:
            f.unlink()
    jobs = []
    for i, v in enumerate(pick):
        gclip = next(p["sg"]["clip"] for p in v["pieces"] if p["kind"] == "game")
        jobs.append((v, out / f"{ID}_{v['concept']}{i % 3 + 1}_{v['pieces'][0]['sg']['clip']}_{gclip}_{len(v['pieces'])}cuts.mp4"))
    prebuild(pick)
    with ThreadPoolExecutor(9) as ex:
        list(ex.map(lambda jb: render(*jb), jobs))
    ins, fl = [], []
    for v, d in jobs:
        ts = [0.8, 2.6, 4.0, 5.5]
        for t in ts:
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=200:356[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 12) * 200}_{(i // 12) * 356}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, [round(p["d"], 2) for p in v["pieces"]], "битых:", G.bad_frames(d), flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    prebuild(rows)
    cl = Claims(WORK / ("claims_open" if OPEN else "claims"))
    prog = Progress(f"build_{ID}_ibt.py")
    t0, made, bad = time.time(), [0], []

    def one(v):
        key = f"{v['j']:03d}"
        dest = out_path(v["j"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
            if b := G.bad_frames(dest):
                dest.unlink()
                raise RuntimeError(f"битые кадры {b[:6]}")
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            bad.append(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Idle Bank Tycoon: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; ошибок {len(bad)} {bad[:10]}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--only", default="GIH")
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    return test(a.only) if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
