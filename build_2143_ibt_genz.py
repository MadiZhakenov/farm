#!/usr/bin/env python3
"""2143 Idle Bank Tycoon · «WHO INVENTED THIS» — повтор чужого концепта (реф YouTube UqoixOWiwa4), 750 TT + 750 YT, 6 с.

Формула рефа: первый кадр — эмоциональная реакция (лицо), резкая склейка на реальный геймплей IBT на телефоне в руке/на
столе, один текстволл с первого кадра до конца на том же месте, мелкая строка «Idle Bank Tycoon» на кадре игры.
Юзер 09.12: «сильно уникализировать — другие концепции, сохраняя формулу», тексты тоже можно. Три концепции:
  A «лицо → игра»: реакция с лёгким наездом → игра ×2/×4; короткие хуки (ТЗ 1 + новые); белый текст с тонкой обводкой;
  B «история»: длинные истории (ТЗ 2 + новые) на белых плашках TikTok; про парня — её лицо → его лицо → игра,
    остальные — её лицо → игра → она же дальше по клипу;
  C «экран пополам»: сверху реакция, снизу игра — с первого кадра; короткие хуки; белый текст на мягкой тёмной плашке.
Игра на телефоне не закрывается текстом (кроп/зум ≤ 1.35 уводит телефон со стены). Исходники — заготовки 1080×1920 30 к/с
(downloads/2143/px, б-роллы HLG → hable; px2/px4 — ускоренные ×2/×4). Музыка — без Content ID.

  python build_2143_ibt_genz.py --test             → output/_work/2143/test (9 роликов) + лист
  python build_2143_ibt_genz.py --batch --jobs 8   → output/2143_idlebank_{TT,YT}_750 (ПК + ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import json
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
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

WORK = ROOT / "output" / "_work" / "2143"
LAY = WORK / "layers"
SRC = ROOT / "downloads" / "2143"
W, H, FPS, DUR = 1080, 1920, 30, 6.0
NF = int(DUR * FPS)
HALF = 960                                   # концепция C: половина экрана
COUNTS = {"TT": 750, "YT": 750}              # ТЗ 09.12: 750 + 750, на NAS по 250 (NAS_CHUNK=250)
FOLDER = {"TT": "2143_idlebank_TT_750", "YT": "2143_idlebank_YT_750"}
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = [str(NOCID / f) for f in ("phonk_633169.mp3", "trap_512482.mp3", "trap_591318.mp3", "trap_623043.mp3",
                                    "funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop90s_617537.mp3",
                                    "hiphop_525029.mp3", "house_538759.mp3", "house_614889.mp3", "drill_438398.mp3")]

# ── тексты ────────────────────────────────────────────────────────────────────────────────────────────────────────
# короткие хуки: ТЗ (дословно, строка 1 — хук, строка 2 — развязка) + новые в том же голосе
SHORT_TZ = [
    ("Guys, literally WHO INVENTED THIS", "i have my own bank now 😭"),
    ("I could KISS whoever made this game", "look at all these people lining up at MY bank"),
    ("I love Gen Z bc WDYM someone made a game", "where i can just open my own bank??"),
    ("No seriously WHO came up with this", "i can point at a whole building and go “yeah that’s my bank”"),
    ("I could KISS whoever gave me my own bank", "like look at her. she’s mine 😭"),
    ("I love Gen Z bc WDYM i opened a game to kill time", "and now i’m running an entire bank"),
    ("Literally who invented this", "why am i checking my game balance more than my actual one"),
    ("Whoever made this game, come here", "i need to kiss you on the forehead. i own a bank now"),
    ("I love Gen Z bc WDYM this is how i relax now", "lying in bed running a whole bank 😭"),
    ("Guys WHO made this", "i opened one bank and now there’s a second branch??"),
    ("I could KISS whoever put me in charge of this place", "i finally have a bank balance i’m excited to check 💀"),
    ("Literally who invented this bc look at that line", "those people are waiting to get into MY bank"),
    ("I love Gen Z bc WDYM i can say “my bank”", "and mean the one i actually own in a game 😭"),
    ("I could KISS whoever came up with this", "i can’t even keep a plant alive but look at my bank"),
    ("Guys WHO thought i could be trusted with a whole bank", "because apparently business is booming 😭"),
]
SHORT_NEW = [
    ("I love Gen Z bc WDYM i own a bank now", "and all i invested was my lunch break 😭"),
    ("Guys WHO made this", "i said “one more upgrade” 40 minutes ago"),
    ("I could KISS whoever made this game", "there’s a line outside my bank and i’m in pajamas"),
    ("Literally who invented this", "i’m a bank owner between episodes 😭"),
    ("No seriously WHO came up with this", "i keep giving myself a promotion every 5 minutes"),
    ("Guys, literally WHO INVENTED THIS", "my coffee went cold bc i was hiring tellers 💀"),
    ("I could KISS whoever made this", "i went from one counter to a whole vault 😭"),
    ("Literally who invented this bc", "i keep saying “my customers” like it’s a real job"),
    ("I love Gen Z bc WDYM someone made a game", "where the line out the door is MY line 😭"),
    ("Guys WHO made this", "i upgraded my vault instead of doing my laundry 💀"),
    ("No bc who came up with this", "i opened a second bank before i opened my emails"),
    ("I could KISS whoever made this game", "i’m the only person i know who owns a bank 😭"),
    ("Literally WHO invented this", "“sorry can’t talk, i’m at the bank” and i mean MY bank"),
    ("I love Gen Z bc WDYM i’m a banker now", "and nobody even asked for my resume 😭"),
    ("Whoever made this game, i owe you", "i check my bank more than my texts now"),
    ("No seriously who invented this", "i just tipped myself for opening a new branch 😭"),
    ("I could KISS whoever made this", "watching my bank fill up is my new self care"),
    ("Guys WHO let me run a bank", "my real savings could never 💀"),
    ("I love Gen Z bc WDYM i have a vault now", "i have never had a vault in my life 😭"),
    ("Literally who invented this", "my bank is open 24/7 and so am i apparently"),
]
SHORT = SHORT_TZ + SHORT_NEW
# истории: ТЗ 2 (дословно) + новые; bf=True — про парня (её лицо → его лицо → игра)
STORY_TZ = [
    "my boyfriend said he had to go open the bank this morning and i said “okay drive safe” because i was half asleep. tell me why he walked three feet to the couch and opened Idle Bank Tycoon. i almost offered to pack him lunch 😭",
    "guys literally WHO INVENTED Idle Bank Tycoon because i opened it while waiting for my food to get here and now i have a whole bank with people lining up outside. my food got here and i said “one sec, i have customers” TO MYSELF",
    "my boyfriend asked if i wanted to come to his grand opening and i said “wait what do i wear.” he goes “whatever you have on is fine” and scoots over on the couch. he was opening a branch in Idle Bank Tycoon. i had already picked shoes.",
    "I love Gen Z bc WDYM someone made a game where i can run my own bank. i haven’t opened the email from my actual bank because the subject line scared me but somehow in Idle Bank Tycoon i’m the person in charge 😭",
    "my bf just said “babe don’t be mad but i opened another location” in the exact voice he uses when he’s spent actual money. i put my drink down and everything. he turned his phone around and it was his second bank in Idle Bank Tycoon.",
    "i could KISS whoever made Idle Bank Tycoon because my real bank put me on hold for 40 minutes and i used that time to open my own bank. by the time somebody picked up i was genuinely annoyed they’d interrupted me 💀",
    "my boyfriend told me there was a line outside and i got up and pulled back the curtains. he goes “no babe outside MY bank” and turns his phone around. he meant the people in Idle Bank Tycoon. i was standing there looking up and down the street in my socks.",
    "my dad asked my boyfriend what he’d been up to lately and he said “i opened a bank.” my dad put his fork down. this man pulled up Idle Bank Tycoon and gave him a full tour of the branch. my dad’s first question was “so how’s business”",
    "why did nobody tell me there’s a game where you can have your own bank bc my friend called and asked if i was free and i said “give me a sec, i’m at the bank.” she offered to pick me up. i was in bed playing Idle Bank Tycoon 😭",
    "my boyfriend said “babe come look how much we made today” and i got excited because we’d just listed his old desk for sale. he showed me the balance in Idle Bank Tycoon. the desk is still in our hallway.",
    "literally WHO came up with Idle Bank Tycoon because i showed my mom the bank i built and she goes “wow, so you can do things when you want to.” we were standing next to the laundry i said i’d fold three days ago. WHY did i show her 😭",
    "i asked my boyfriend to pick a movie while i made popcorn. i came back and he said “wait, i’m with a customer.” i thought somebody had called him. no. he had his little bank open in Idle Bank Tycoon and wanted me to wait for the line to clear.",
    "my boyfriend sent me a screenshot and said “this is what i’ve been working on all weekend.” i thought it was gonna be the bookshelf he said he’d put together. it was his bank in Idle Bank Tycoon. why am i looking at a second branch when my books are still on the floor 💀",
    "WDYM i just said “i think we need a second location” out loud in my kitchen. nobody was there. i was looking at the line in Idle Bank Tycoon and apparently i needed to run it past the empty room before i opened another bank 😭",
    "i asked my boyfriend if he could take the trash out and he said “in a minute, i just opened another branch.” i laughed but he turned his phone around to show me his bank in Idle Bank Tycoon and i went “oh sorry” like i’d interrupted him at work. why did i apologize",
]
STORY_NEW = [
    "my boyfriend whispered “i got promoted” in the middle of the movie. i paused it and hugged him. then he said “to bank manager” and showed me Idle Bank Tycoon. he let me hug him the whole time 😭",
    "my roommate knocked on my door and asked why i keep saying “next customer please” at 1am. i didn’t have a good answer. i was running my bank in Idle Bank Tycoon and the line was long 💀",
    "my mom called and asked how work was going and i said business is booming. she was so proud of me. i didn’t have the heart to tell her i meant my bank in Idle Bank Tycoon 😭",
    "my boyfriend asked me to sign something and i got nervous for a second. it was a “partnership agreement” he wrote on a sticky note. he wants me to co-own his bank in Idle Bank Tycoon. i signed it.",
    "my sister asked to borrow $20 and i said “let me check my bank.” i opened Idle Bank Tycoon out of habit. she saw the balance and asked for $200 💀",
    "my boyfriend said “i can’t come to bed yet, the vault is almost full.” i thought it was some kind of metaphor. he was upgrading his vault in Idle Bank Tycoon 😭",
    "i told my coworkers i’m opening a second location this weekend and now they want to come to the opening. i either tell them it’s my bank in Idle Bank Tycoon or i start looking for a building 💀",
    "my boyfriend called me from the other room just to say “babe the line is out the door.” i ran over thinking something was wrong. he wanted me to see the customers in his bank in Idle Bank Tycoon. i stayed and watched with him.",
    "my grandma asked what i do for fun now and i said i run a bank. she asked if i was hiring. i showed her Idle Bank Tycoon and now she plays it more than i do 😭",
    "i was in a meeting and said “we should expand to a second branch” out loud. everyone nodded. i was thinking about my bank in Idle Bank Tycoon. it’s on the agenda for next week now 💀",
]
STORY = STORY_TZ + STORY_NEW
# 2143 ⭐ (Карина 09.12): +50 TT на тест отдельной ссылкой — без денежных слов (cash/money/$…), «bank» замазан ⭐
STAR = "--star" in sys.argv
_MONEY = re.compile(r"cash|money|\$|balance|savings|invest|spent|borrow|how much we made", re.I)


def _star(t: str) -> str:
    return re.sub(r"(?i)\b(b)a(nk)", lambda m: m.group(1) + "⭐" + m.group(2), t)


if STAR:
    SHORT = [(_star(a), _star(b)) for a, b in SHORT if not _MONEY.search(a + " " + b)]
    STORY = [_star(t) for t in STORY if not _MONEY.search(t)]
    COUNTS = {"TT": 50}
    FOLDER = {"TT": "2143_idlebank_star_TT_50"}
    LAY = WORK / "layers_star"
BRAND = _star("Idle Bank Tycoon") if STAR else "Idle Bank Tycoon"
BF = [bool(re.search(r"\b(boyfriend|bf)\b", s)) and not s.startswith("my dad") for s in STORY]

# ── исходники (заготовки px/*.mp4): окна реакций и кадры игры ─────────────────────────────────────────────────────
# лица: клип, начало, конец, центр лица (доля высоты), пол
FACES = [("F1", 0.0, 2.9, .33, "f"), ("F1", 4.0, 7.4, .33, "f"), ("F1", 7.5, 9.9, .34, "f"), ("F1", 10.0, 12.0, .33, "f"),
         ("F1", 12.0, 14.8, .33, "f"), ("F4", 0.5, 6.6, .40, "f"), ("F4", 6.6, 9.6, .42, "f"),
         ("F5", 1.2, 3.4, .36, "f"), ("F5", 6.5, 13.2, .36, "f"), ("F6", 0.4, 3.8, .30, "f"), ("F6", 4.0, 10.3, .32, "f"),
         ("F2", 0.3, 2.6, .25, "m"), ("F2", 3.0, 6.3, .28, "m"), ("F3", 0.0, 9.4, .34, "m"), ("F7", 0.6, 10.5, .33, "m")]
# игра: клип, окно (с), центр телефона x, y, полувысота телефона (доли кадра), ускорения (по убыванию)
GAME = [("R09", 0.0, 17.5, .22, .72, .14, (4, 2)), ("R11", 0.0, 13.5, .52, .80, .13, (4, 2)),
        ("R12", 0.0, 15.5, .55, .66, .10, (4, 2)), ("R13", 0.0, 4.6, .58, .62, .10, (2,)),
        ("R15", 0.0, 4.6, .58, .72, .11, (2,)), ("R17", 0.0, 4.6, .45, .80, .14, (2,)),
        ("R16", 5.0, 7.6, .52, .70, .17, (2,)), ("R14", 0.0, 10.5, .55, .52, .32, (4, 2)),
        ("R10", 0.0, 15.5, .50, .33, .16, (2,)), ("R06", 10.0, 16.5, .55, .35, .24, (2,)),
        ("R07", 14.0, 21.5, .55, .31, .22, (2,)), ("R08", 7.0, 15.5, .55, .34, .24, (2,)),
        ("R04", 4.0, 8.5, .45, .27, .22, (2,)),
        # длинные: в руках сверху над столом (R01, R02), стол с ноутбуком (R18), тёмная комната (R19)
        ("R01", 0.0, 36.5, .30, .30, .19, (4, 2)),
        ("R02", 0.0, 60.5, .55, .42, .14, (4, 2)), ("R18", 0.0, 15.8, .45, .72, .14, (4, 2)),
        ("R19", 0.0, 92.0, .55, .34, .28, (4, 2))]
ZMAX = 1.35
PUSH = 0.06

# ── текст ─────────────────────────────────────────────────────────────────────────────────────────────────────────
SAFE_X = (140, 940)


def font(px: int):
    return R._load_font(px)


def lw(line: str, px: int) -> float:
    return A._line_width_mixed(line, font(px), px, 0)


NB = " "
KEEP = ("Gen Z", "WHO INVENTED THIS", "Idle Bank Tycoon", "WHO came up", "WHO made this", "WHO INVENTED",
        "Guys, literally", "out loud", "in a game", "my bank", "MY bank", "second branch", "40 minutes",
        "invented this", "made this game", "kill time", "Gen Z bc", "put me in charge")
if STAR:
    KEEP = tuple(_star(k) for k in KEEP)
WEAK = {"i", "a", "the", "my", "to", "and", "of", "in", "at", "on", "for", "so", "is", "was", "bc", "i’m", "an", "or",
        "but", "with", "be", "your", "he", "she", "we", "it", "that", "just", "been", "had", "if", "when", "than", "as"}


@functools.lru_cache(maxsize=None)
def wrap(text: str, px: int, width: int) -> tuple:
    """Переносы по смыслу (правило «логичные переносы»): меньше строк; строка не кончается служебным словом
    («bc», «i», «the»…) и открытой кавычкой; устойчивые сочетания не рвём; разрыв после запятой/точки — лучше;
    строки по ширине ровные."""
    t = text
    for k in KEEP:
        t = t.replace(k, k.replace(" ", NB))
    words = t.split(" ")
    n = len(words)
    wd = {}

    def w(i, j):
        if (i, j) not in wd:
            wd[i, j] = lw(" ".join(words[i:j]).replace(NB, " "), px)
        return wd[i, j]

    def pen(j):                                          # строка кончается словом j-1, дальше есть слова
        last = words[j - 1].replace(NB, " ")
        core = last.strip(".,!?”“\"").lower()
        c = 0.0
        if core in WEAK:
            c += 4
        if last.startswith("“") and not last.endswith("”"):
            c += 4
        if last[-1] in ",.?!”":
            c -= 1.5
        if words[j].startswith("“"):                     # перенос перед открывающей кавычкой — естественный
            c -= 1.5
        return c

    for L in range(1, n + 1):
        tot = w(0, n)
        tgt = tot / L
        INF = float("inf")
        dp = [[INF] * (n + 1) for _ in range(L + 1)]
        bk = [[0] * (n + 1) for _ in range(L + 1)]
        dp[0][0] = 0.0
        for l in range(1, L + 1):
            for j in range(1, n + 1):
                for i in range(l - 1, j):
                    if dp[l - 1][i] == INF:
                        continue
                    ww = w(i, j)
                    if ww > width:
                        continue
                    c = dp[l - 1][i] + 3 * ((tgt - ww) / width) ** 2 + (pen(j) if j < n else 0)
                    if c < dp[l][j]:
                        dp[l][j], bk[l][j] = c, i
        if dp[L][n] < INF:
            out, j = [], n
            for l in range(L, 0, -1):
                i = bk[l][j]
                out.append(" ".join(words[i:j]).replace(NB, " "))
                j = i
            return tuple(out[::-1])
    return (text,)


def story_blocks(s: str) -> list[str]:
    parts = re.split(r"(?<=[.?!”])\s+(?=[a-z“A-Z])", s)
    out = []
    for p in parts:
        if out and len(p.split()) <= 2:
            out[-1] += " " + p
        else:
            out.append(p)
    return out


STY = {  # стиль: межстрочный, отступ между блоками, поля плашки
    "outline": dict(lh=1.18, gap=0.25, padx=0.0, pady=0.15),     # A: белый, тонкая чёрная обводка + мягкая тень (как TikTok)
    "plates": dict(lh=1.32, gap=0.22, padx=0.42, pady=0.0),      # B: чёрный на белых плашках по строкам (TikTok classic)
    "box": dict(lh=1.2, gap=0.25, padx=0.6, pady=0.55),          # (не используется: экран пополам снят)
    "stroke": dict(lh=1.2, gap=0.28, padx=0.0, pady=0.12),       # C: белый + жирная чёрная обводка, без тени
}


@functools.lru_cache(maxsize=None)
def layout(kind: str, k: int, style: str, region: tuple, width: int, pxmax: int) -> tuple:
    """→ px, lh, rows[(y, line)], (top, bot); region = (y0, y1, «top»|«bottom»|«center»)."""
    st = STY[style]
    y0, y1, side = region
    blocks = list(SHORT[k]) if kind == "short" else story_blocks(STORY[k])
    for px in range(pxmax, 31, -2):
        lh, gap, pady = int(px * st["lh"]), int(px * st["gap"]), int(px * st["pady"])
        bl = [wrap(b, px, width - 2 * int(px * st["padx"])) for b in blocks]
        h = sum(len(b) * lh for b in bl) + gap * (len(bl) - 1)
        if h + 2 * pady <= y1 - y0:
            break
    y = {"top": y0 + pady, "bottom": y1 - pady - h, "center": (y0 + y1 - h) // 2}[side]
    rows = []
    for b in bl:
        for ln in b:
            rows.append((y, ln))
            y += lh
        y += gap
    return px, lh, tuple(rows), (rows[0][0] - pady, rows[-1][0] + lh + pady)


def draw_line(img: Image.Image, d: ImageDraw.ImageDraw, x: float, base: float, line: str, px: int, fill, stroke=0,
              sfill=(0, 0, 0, 255)) -> None:
    f = font(px)
    e_px = A._emoji_px(px)
    for kind, chunk in A._tokenize_runs(line):
        if not chunk:
            continue
        if kind == "emoji":
            em = A._apple_emoji_rgba(chunk, e_px)
            if em is not None:
                img.alpha_composite(em, (int(round(x)), int(round(base - e_px * 0.84))))
        else:
            d.text((x, base), chunk, font=f, anchor="ls", fill=fill, stroke_width=stroke, stroke_fill=sfill)
        x += A._chunk_width(chunk, kind, f, px, 0)


def text_img(rows, px, lh, style) -> Image.Image:
    st = STY[style]
    f = font(px)
    asc, desc = f.getmetrics()
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    ws = [lw(ln, px) for _, ln in rows]
    if style == "stroke":
        for (y, ln), w in zip(rows, ws):
            draw_line(txt, d, (W - w) / 2, y + (lh - asc - desc) / 2 + asc, ln, px, (255, 255, 255, 255),
                      max(3, round(px * 0.085)))
        return txt
    if style == "outline":
        for (y, ln), w in zip(rows, ws):
            draw_line(txt, d, (W - w) / 2, y + (lh - asc - desc) / 2 + asc, ln, px, (255, 255, 255, 255),
                      max(2, round(px * 0.05)))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(txt.getchannel("A").filter(ImageFilter.GaussianBlur(6)).point(lambda a: int(a * 0.55)))
        under = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        under.paste(sh, (0, 3), sh)
        return Image.alpha_composite(under, txt)
    under = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    du = ImageDraw.Draw(under)
    if style == "plates":
        padx, rad = int(px * st["padx"]), int(px * 0.3)
        for (y, _), w in zip(rows, ws):
            x0 = (W - w) / 2
            du.rounded_rectangle([x0 - padx, y - 1, x0 + w + padx, y + lh + 1], radius=rad, fill=(255, 255, 255, 245))
        for (y, ln), w in zip(rows, ws):
            draw_line(txt, d, (W - w) / 2, y + (lh - asc - desc) / 2 + asc, ln, px, (20, 20, 20, 255))
        return Image.alpha_composite(under, txt)
    # box
    padx, pady = int(px * st["padx"]), int(px * st["pady"])
    bw = int(max(ws)) + 2 * padx
    top, bot = rows[0][0] - pady, rows[-1][0] + lh + pady
    du.rounded_rectangle([(W - bw) // 2, top, (W + bw) // 2, bot], radius=int(px * 0.7), fill=(0, 0, 0, 150))
    under = under.filter(ImageFilter.GaussianBlur(1.5))
    for (y, ln), w in zip(rows, ws):
        draw_line(txt, d, (W - w) / 2, y + (lh - asc - desc) / 2 + asc, ln, px, (255, 255, 255, 255))
    return Image.alpha_composite(under, txt)


def save_layer(img: Image.Image, name: str) -> tuple[Path, int, int]:
    if bad := check_overlay(img):
        raise SystemExit(f"2143 {name}: текст вне безопасной зоны: {bad}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    p = LAY / f"{name}.png"
    img.crop((x0, y0, bb[2], bb[3])).save(p, compress_level=1)
    (LAY / f"{name}.xy").write_text(f"{x0} {y0}")
    return p, x0, y0


def layer(v: dict) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    name = f"w_{v['concept']}_{v['k']}_{v['region'][2]}_{v['region'][0]}_{v['width']}"
    p = LAY / f"{name}.png"
    if p.exists() and p.with_suffix(".xy").exists():
        x, y = map(int, p.with_suffix(".xy").read_text().split())
        return p, x, y
    kind = "story" if v["concept"] == "B" else "short"
    px, lh, rows, _ = layout(kind, v["k"], v["style"], tuple(v["region"]), v["width"], v["pxmax"])
    return save_layer(text_img(rows, px, lh, v["style"]), name)


def brand_layer(y: int) -> tuple[Path, int, int]:
    """Мелкая строка «Idle Bank Tycoon» (ТЗ: на склейке с геймплеем)."""
    LAY.mkdir(parents=True, exist_ok=True)
    name = f"brand_{y}"
    p = LAY / f"{name}.png"
    if p.exists():
        x, yy = map(int, p.with_suffix(".xy").read_text().split())
        return p, x, yy
    px = 34
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = lw(BRAND, px)
    if STAR:
        draw_line(img, d, (W - w) / 2, y + px, BRAND, px, (255, 255, 255, 255), 2)
    else:
        d.text(((W - w) / 2, y + px), "Idle Bank Tycoon", font=font(px), anchor="ls", fill=(255, 255, 255, 255),
               stroke_width=2, stroke_fill=(0, 0, 0, 255))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.putalpha(img.getchannel("A").filter(ImageFilter.GaussianBlur(4)).point(lambda a: int(a * 0.5)))
    under = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    under.paste(sh, (0, 2), sh)
    return save_layer(Image.alpha_composite(under, img), name)


# ── план ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def fit_game(g: tuple, wall: tuple, oh: int, rng, zlo=1.0, zhi=ZMAX, out_lo=0.0) -> dict | None:
    """Кроп/зум кадра игры, чтобы телефон (центр ± полувысота) не попал под стену текста wall=(top, bot) в долях
    выхода высотой oh. → dict(z, x0, y0, cw, ch) в пикселях заготовки, или None."""
    _, _, _, sx, sy, half, _ = g
    ow = W
    zs = [round(zlo + (zhi - zlo) * i / 6, 3) for i in range(7)]
    rng.shuffle(zs)
    for z in sorted(zs, key=lambda q: abs(q - rng.uniform(zlo, zhi))):
        cw, ch = ow / z, oh / z
        if ch > H:
            continue
        hh = half * H / ch                                  # полувысота телефона в долях выхода
        ulo, uhi = (sy * H - (H - ch)) / ch, sy * H / ch    # куда можно поставить центр телефона
        top, bot = wall
        if top <= 0.02:                                     # стена сверху (или её нет в этой половине)
            want = max(bot + 0.025 + hh, out_lo + hh)
            lim = 1.02 - hh
            uy = min(max(want, ulo), uhi)
            if not (uy >= want - 1e-3 and uy <= lim):
                continue
        else:                                               # стена снизу
            want = top - 0.025 - hh
            uy = max(min(want, uhi), ulo)
            if not (uy <= want + 1e-3 and uy - hh >= out_lo - 0.02):
                continue
        x0 = min(max(sx * W - 0.5 * cw, 0), W - cw)
        y0 = min(max(sy * H - uy * ch, 0), H - ch)
        return dict(z=z, x0=round(x0), y0=round(y0), cw=round(cw), ch=round(ch))
    return None


def face_crop(f: tuple, oh: int, z: float, uy: float = 0.42) -> dict:
    cw, ch = W / z, oh / z
    y0 = min(max(f[3] * H - uy * ch, 0), H - ch)
    return dict(z=z, x0=round((W - cw) / 2), y0=round(y0), cw=round(cw), ch=round(ch))


def order_rows() -> list[tuple[str, int]]:
    if STAR:
        return [("TT", i) for i in range(COUNTS["TT"])]
    return [(("TT", "YT")[i % 2], i // 2) for i in range(sum(COUNTS.values()))]


def plan(seed: int = 2143) -> list[dict]:
    rng = random.Random(seed)
    use: dict = {}

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.2)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    def take_face(sex: str | None, d: float, extra: float = 0.0):
        fs = [f for f in FACES if (sex is None or f[4] == sex) and f[2] - f[1] >= d + extra + 0.1]
        f = least(fs, lambda f: f"{f[0]}_{f[1]}")
        return f, round(rng.uniform(f[1], f[2] - d - extra - 0.05), 2)

    def take_game(d: float, wall: tuple, oh: int, out_lo: float = 0.0):
        cands = []
        for g in GAME:
            sp = next((s for s in g[6] if (g[2] - g[1]) >= d * s + 0.2), None)
            if sp is None:
                continue
            fit = fit_game(g, wall, oh, rng, out_lo=out_lo)
            if fit:
                cands.append((g, sp, fit))
        if not cands:
            return None
        g, sp, fit = least(cands, lambda c: f"{c[0][0]}_{c[0][1]}")
        t = round(rng.uniform(g[1], g[2] - d * sp - 0.1), 2)
        return dict(clip=g[0], speed=sp, t=t, **fit)

    rows = []
    nshort = nstory = 0
    for j, (plat, n) in enumerate(order_rows()):
        concept = "ABC"[j % 3]
        v = dict(plat=plat, n=n, concept=concept, track=rng.randrange(len(TRACKS)), mss=round(rng.uniform(2, 40), 1),
                 grade=rng.choice(("n", "warm", "cool")))
        for _ in range(40):
            if concept == "A":
                k = SHORT_ORDER[nshort % len(SHORT)]
                side = rng.choice(("top", "top", "bottom"))
                region = (230, 760, "top") if side == "top" else (1030, 1520, "bottom")
                v.update(k=k, style="outline", region=region, width=rng.choice((780, 740)), pxmax=68)
                px, lh, rows_, (top, bot) = layout("short", k, "outline", region, v["width"], 68)
                by = bot + 22 if side == "top" else top - 22 - 40
                wall = ((0.0, (by + 50) / H) if side == "top" else (by / H, 1.0))
                a = round(rng.uniform(1.7, 2.3) * FPS) / FPS
                f, t = take_face(None, a)
                gm = take_game(DUR - a, wall, H)
                if not gm:
                    continue
                z = round(rng.uniform(1.0, 1.15), 3)
                v.update(seg=(a, DUR - a), brand_y=by,
                         face=dict(clip=f[0], t=t, push=True, **face_crop(f, H, z, uy=rng.uniform(0.36, 0.46))), game=gm)
                nshort += 1
                break
            if concept == "B":
                k = STORY_ORDER[nstory % len(STORY)]
                side = rng.choice(("top", "top", "bottom"))
                region = (225, 1000, "top") if side == "top" else (840, 1525, "bottom")
                v.update(k=k, style="plates", region=region, width=rng.choice((796, 760)), pxmax=50)
                px, lh, rows_, (top, bot) = layout("story", k, "plates", region, v["width"], 50)
                by = bot + 20 if side == "top" else top - 20 - 40
                wall = ((0.0, (by + 50) / H) if side == "top" else (by / H, 1.0))
                if BF[k]:
                    a, b = round(rng.uniform(1.5, 1.9) * FPS) / FPS, round(rng.uniform(1.1, 1.4) * FPS) / FPS
                    f, t = take_face("f", a)
                    m, tm = take_face("m", b)
                    gm = take_game(DUR - a - b, wall, H)
                    if not gm:
                        continue
                    v.update(seg=(a, b, DUR - a - b), order="ffg", brand_y=by,
                             face=dict(clip=f[0], t=t, push=False, **face_crop(f, H, round(rng.uniform(1.0, 1.12), 3))),
                             face2=dict(clip=m[0], t=tm, push=True, **face_crop(m, H, round(rng.uniform(1.0, 1.1), 3))),
                             game=gm)
                else:
                    a, g = round(rng.uniform(1.6, 2.0) * FPS) / FPS, round(rng.uniform(2.3, 2.7) * FPS) / FPS
                    c = DUR - a - g
                    f, t = take_face("f", a, extra=g + c)            # она же дальше по клипу: время прошло
                    gm = take_game(g, wall, H)
                    if not gm:
                        continue
                    z = round(rng.uniform(1.0, 1.12), 3)
                    fc = face_crop(f, H, z)
                    v.update(seg=(a, g, c), order="fgf", brand_y=by, face=dict(clip=f[0], t=t, push=False, **fc),
                             face2=dict(clip=f[0], t=round(t + a + g, 2), push=True, **fc), game=gm)
                nstory += 1
                break
            # C «джамп-кат» (юзер 09.12: экран пополам «оч неоч»): реакция → наезд на неё же позже по клипу →
            # смена камеры → игра → резкий наезд на телефон позже по клипу (денег уже больше)
            k = SHORT_ORDER[(nshort + 17) % len(SHORT)]
            side = rng.choice(("top", "top", "bottom"))
            region = (230, 760, "top") if side == "top" else (1030, 1520, "bottom")
            v.update(k=k, style="stroke", region=region, width=rng.choice((780, 740)), pxmax=70)
            px, lh, rows_, (top, bot) = layout("short", k, "stroke", region, v["width"], 70)
            by = bot + 22 if side == "top" else top - 22 - 40
            wall = ((0.0, (by + 50) / H) if side == "top" else (by / H, 1.0))
            a1, a2 = round(rng.uniform(0.9, 1.2) * FPS) / FPS, round(rng.uniform(0.9, 1.1) * FPS) / FPS
            g1 = round(rng.uniform(1.5, 1.9) * FPS) / FPS
            g2 = DUR - a1 - a2 - g1
            gap = round(rng.uniform(0.4, 1.2), 2)
            f, t = take_face(None, a1, extra=gap + a2)
            gm = take_game(g1 + 1.0 + g2, wall, H)
            if not gm:
                continue
            g = next(x for x in GAME if x[0] == gm["clip"] and x[1] <= gm["t"] <= x[2])
            fit2 = fit_game(g, wall, H, rng, zlo=min(gm["z"] + 0.15, 1.3), zhi=ZMAX) or                 {q: gm[q] for q in ("z", "x0", "y0", "cw", "ch")}
            z1 = round(rng.uniform(1.0, 1.1), 3)
            fc1 = face_crop(f, H, z1)
            v.update(seg=(a1, a2, g1, g2), order="ffgg", cuts=("jump", "switch", "jump"), brand_y=by,
                     face=dict(clip=f[0], t=t, push=False, **fc1),
                     face2=dict(clip=f[0], t=round(t + a1 + gap, 2), push=False, **face_crop(f, H, min(ZMAX, round(z1 * 1.22, 3)))),
                     game=gm, game2=dict(clip=gm["clip"], speed=gm["speed"], t=round(gm["t"] + (g1 + 1.0) * gm["speed"], 2), **fit2))
            nshort += 1
            break
        else:
            raise SystemExit(f"2143: строка {j} ({concept}) — не нашёл кадр игры под стену текста")
        for key in ("face", "face2", "game", "game2"):
            if key in v:
                assert v[key]["z"] * (1 + PUSH if v[key].get("push") else 1) <= ZMAX + 1e-6, "зум > 1.35"
        rows.append(v)
    return rows


SHORT_ORDER = list(range(len(SHORT)))
STORY_ORDER = list(range(len(STORY)))
random.Random(43).shuffle(SHORT_ORDER)
random.Random(44).shuffle(STORY_ORDER)


# ── сборка ────────────────────────────────────────────────────────────────────────────────────────────────────────
GRADES = {"n": "eq=brightness=-0.01:saturation=1.03", "warm": "colorbalance=rs=0.03:bs=-0.03:rm=0.02:bm=-0.02",
          "cool": "colorbalance=rs=-0.02:bs=0.03,eq=saturation=1.02"}


@functools.lru_cache(maxsize=None)
def dur(p: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


AFX = f"atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.15,afade=t=out:st={DUR - 0.5}:d=0.5"


@functools.lru_cache(maxsize=None)
def loud(mus: str, mss: float) -> str:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{mss:.1f}", "-i", mus, "-af",
                        f"{AFX},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def src_of(sg: dict) -> tuple[Path, float]:
    sp = sg.get("speed", 1)
    d = SRC / ("px" if sp == 1 else f"px{sp}")
    return d / f"{sg['clip']}.mp4", sg["t"] / sp


def gin(sg: dict, d: float, oh: int) -> list:
    src, t = src_of(sg)
    return ["-ss", f"{t:.3f}", "-t", f"{d + 0.4:.2f}",
            *G.gpu_input(src, crop=(sg["x0"], sg["y0"], sg["cw"], sg["ch"]), resize=(W, oh))]


# Смена камеры (юзер 09.12: «эффект переключения камеры — офигенное было», рецепт 1983 по замеру рефа): кадр до
# склейки замирает ~0.35 с → жёсткая склейка → первые кадры после неё тёмные/синие, не в фокусе и смазаны, к ~0.3 с норма.
NFRZ = 10
SETTLE = [(0.45, 0.58, 0.82, 8, 24, 1.10), (0.61, 0.83, 1.10, 6, 14, 1.06), (0.84, 0.84, 0.84, 5, 7, 1.03),
          (0.82, 0.82, 0.82, 4, 3, 1.015), (0.81, 0.81, 0.81, 3, 0, 1.0), (0.95, 0.95, 0.95, 0, 0, 1.0),
          (0.97, 0.97, 0.97, 0, 0, 1.0), (0.98, 0.98, 0.98, 0, 0, 1.0), (0.99, 0.99, 0.99, 0, 0, 1.0)]


def chain(i: int, sg: dict, nfr: int, oh: int, grade: str, freeze: bool = False, settle: bool = False) -> str:
    c = f"[{i}:v]fps={FPS},setsar=1"
    if sg.get("push"):                                   # лёгкий наезд к центру
        c += (f",scale={int(W * 1.2) // 2 * 2}:{int(oh * 1.2) // 2 * 2},zoompan=z='1+{PUSH}*on/{nfr}':d=1:"
              f"x='iw/2-(iw/zoom/2)':y='ih*0.42*(1-1/zoom)':s={W}x{oh}:fps={FPS}")
    c += f",{GRADES[grade]},tpad=stop_mode=clone:stop_duration=0.5,format=yuv420p"
    if freeze:                                           # кадр замирает перед сменой камеры
        c += (f",trim=end_frame={nfr - NFRZ},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={NFRZ / FPS + 0.2:.3f}")
    c += f",trim=end_frame={nfr},setpts=PTS-STARTPTS"
    if not settle:
        return c + f"[s{i}];"
    ns = len(SETTLE)
    c += f",split=2[m{i}a][m{i}b];[m{i}a]trim=end_frame={ns},split={ns}" + "".join(f"[q{i}_{k}]" for k in range(ns)) + ";"
    c += f"[m{i}b]trim=start_frame={ns},setpts=PTS-STARTPTS[r{i}];"
    segs = ""
    for k, (r, g, b, sig, mot, z) in enumerate(SETTLE):
        f = f"[q{i}_{k}]trim=start_frame={k}:end_frame={k + 1},setpts=PTS-STARTPTS"
        if z > 1:                                        # кадр ещё «доворачивается»: крупнее и сдвинут
            sw, sh = int(W * z) // 2 * 2, int(oh * z) // 2 * 2
            f += f",scale={sw}:{sh},crop={W}:{oh}:{(sw - W) // 5}:{(sh - oh) // 2}"
        if mot:
            f += f",avgblur=sizeX={mot}:sizeY=1"
        if sig:
            f += f",gblur=sigma={sig}"
        c += f + f",colorchannelmixer=rr={r}:gg={g}:bb={b},format=yuv420p,setsar=1[e{i}_{k}];"
        segs += f"[e{i}_{k}]"
    return c + f"{segs}[r{i}]concat=n={ns + 1}:v=1:a=0,settb=1/{FPS},setpts=N[s{i}];"


def render(v: dict, dest: Path) -> None:
    ins, fc = [], ""
    fr = [int(round(x * FPS)) for x in v["seg"]]
    fr[-1] = NF - sum(fr[:-1])
    gstart = gend = None
    order = {"ffg": ("face", "face2", "game"), "fgf": ("face", "game", "face2"),
             "ffgg": ("face", "face2", "game", "game2")}.get(v.get("order"), ("face", "game"))
    cuts = v.get("cuts") or ("switch",) * (len(order) - 1)   # склейка: смена камеры или джамп-кат
    t0 = 0.0
    for i, (key, n) in enumerate(zip(order, fr)):
        ins += gin(v[key], n / FPS, H)
        fc += chain(i, v[key], n, H, v["grade"], freeze=i + 1 < len(order) and cuts[i] == "switch",
                    settle=i > 0 and cuts[i - 1] == "switch")
        if key.startswith("game"):
            gstart = t0 if gstart is None else gstart
            gend = t0 + n / FPS
        t0 += n / FPS
    nin = len(order)
    fc += "".join(f"[s{i}]" for i in range(nin)) + f"concat=n={nin}:v=1:a=0[bg];"
    png, x, y = layer(v)
    bp, bx, byy = brand_layer(v["brand_y"])
    ins += ["-i", str(png), "-i", str(bp)]
    fc += f"[bg][{nin}:v]overlay={x}:{y}[b1];[b1][{nin + 1}:v]overlay={bx}:{byy}:enable='between(t,{gstart:.3f},{gend:.3f})'[v];"
    mus = TRACKS[v["track"]]
    mss = round(min(v["mss"], max(0.0, dur(mus) - DUR - 1)), 1)
    ins += ["-ss", f"{mss:.1f}", "-i", mus]
    fc += f"[{nin + 2}:a]{AFX},{loud(mus, mss)},aresample=44100[a]"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(3):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "128k", *G.CLEAN, str(tmp)],
                           capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"2143_ibt{'_star' if STAR else ''}_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def test() -> int:
    rows = plan()
    pick = []
    for c in "ABC":
        seen_g, seen_f = set(), set()
        for v in rows:
            if v["concept"] != c or v["game"]["clip"] in seen_g or v["face"]["clip"] in seen_f:
                continue
            if c == "B" and sum(1 for p in pick if p["concept"] == "B" and p.get("order") == v.get("order")) >= 2:
                continue
            pick.append(v)
            seen_g.add(v["game"]["clip"])
            seen_f.add(v["face"]["clip"])
            if sum(1 for p in pick if p["concept"] == c) == 3:
                break
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"2143_{v['concept']}{i % 3 + 1}_{v['face']['clip']}_{v['game']['clip']}x{v['game']['speed']}.mp4")
            for i, v in enumerate(pick)]
    with ThreadPoolExecutor(9) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in ((0.5, v["seg"][0] + 0.5, sum(v["seg"][:2]) + 0.8, 5.6) if v["concept"] == "C" else (0.8, v["seg"][0] + 0.8, 5.6)):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 9) * 240}_{(i // 9) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["seg"], v.get("order", ""), v["k"], v["game"]["z"], v["game"]["t"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / ("claims_star" if STAR else "claims"))
    prog = Progress("build_2143_ibt_genz.py")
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
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2143 Idle Bank Tycoon ⭐ (50 на тест): сборка" if STAR else "2143 Idle Bank Tycoon: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--star", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
