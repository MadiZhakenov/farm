#!/usr/bin/env python3
"""2125 Bandle — концепт 1 «лицо + игра», 6 с (формат darkugc «Reacts to the app»).

200 TT + 200 YT + 50 IG. Папки 2125_bandle_TT_200 / 2125_bandle_YT_200 / 2125_bandle_INSTA_50.
  0 … F (2,3–3,0 с) — лицо креатора (Alex / Marinna, соло или вдвоём) слушает в наушниках;
  F … 6 с           — запись Bandle: 1-й слой раунда (ряд «1 Drums» горит зелёным), игра во весь кадр.
Звук — только песня из игры (ТЗ): с первого кадра играет тот же раунд, на склейке звук не прерывается.
Текст — стена хука ТЗ (дословно, 26 штук) в стиле TikTok «classic» (чёрный текст на белой плашке) сверху,
все 6 с; снизу с появлением игры — «btw the game is called Bandle». Текст в безопасной рамке 9:16.
Рамка игры сдвигается так, чтобы ряды инструментов начинались сразу под стеной текста (экран игры не закрываем).
Запреты ТЗ: Queen / Michael Jackson / Disney — раунды с такими ответами выкинуты (analyze_2125_rounds.py).

  python analyze_2125_rounds.py            # раунды → downloads/2125/rounds/*.json (ПК + ноутбук)
  python build_2125_bandle.py --test
  python build_2125_bandle.py --batch --jobs 8   (ноутбук: --jobs 3 --reverse)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
DUR, NF = 6.0, 180
D = ROOT / "downloads" / "2125"
PX = D / "proxy"
WORK = ROOT / "output" / "_work" / "2125"
LAY = WORK / "layers"
COUNTS = {"TT": 200, "YT": 200, "IG": 50}
FOLDER = {"TT": "2125_bandle_TT_200", "YT": "2125_bandle_YT_200", "IG": "2125_bandle_INSTA_50"}
# POST-2171 (10.12): добивка до 500 TT / 500 YT / 100 IG — новые ролики 201–500 / 51–100 в новые папки, старые не трогаем
TOPUP = "--topup" in sys.argv
BASE = {"TT": 200, "YT": 200, "IG": 50}
if TOPUP:
    COUNTS = {"TT": 300, "YT": 300, "IG": 50}


def topup_folder(plat: str, n_abs: int) -> str:
    if plat == "IG":
        return "2125_bandle_INSTA_50_p2"
    return f"2125_bandle_{plat}_200_p2" if n_abs < 400 else f"2125_bandle_{plat}_100_p3"
NAVY = "0x080F28"
GW, GH = 1080, 2336            # кадр записи игры (копия 1080p)
G_TOP = 120                    # сверху статус-бар телефона (часы) — срезаем
HEAD_H = 160                   # шапка игры «Guess the song played by the band» (120–280 в кадре игры)
ROW1 = 538                     # верх ряда «1 Drums» в кадре игры
ROW_STEP, ROW_H = 152, 122     # шаг рядов и высота ряда в кадре игры
RCUT = 522                     # ряды берём с 16 px над рядом 1
TEXT_X0, TEXT_X1 = 145, 935    # стена текста в безопасной рамке 9:16 (x 140–940)
TEXT_Y = (230, 255, 280)       # верх стены: разнообразие раскладки
BTW = "btw the game is called Bandle"
BTW_PX = 46                    # плашка снизу — в просвете между рядами (надписи рядов не режет), низ ≤ 1536

HOOKS = [   # ТЗ дословно
    "wdym there’s a game where you guess a song one instrument at a time… it starts with JUST the drums 😭 chat do you know this one already?",
    "why did no one tell me there’s a game where you try to guess the song before the vocals come in… i heard the drums and guessed the wrong DECADE. chat what song are y’all hearing?",
    "someone made a game where you guess the song from the drums, then it adds another instrument if you need a hint. i’m about to need the singer to introduce themselves 😭 chat any guesses?",
    "there’s a game that plays you the drums first and adds instruments as clues… tell me why my mom knew it before i even heard the bass. chat did you get it that fast too?",
    "wdym Bandle just played me the drums and asked for the whole song 😭 i can literally hear the chorus in my head but can’t think of a single word. chat what is this song",
    "someone made a game where you guess a song one instrument at a time and i was like “finally something i’ll be good at” … anyway chat please tell me y’all are waiting for the vocals too",
    "why did nobody tell me there’s a game where you can guess the song before the singer even comes in… my friend heard TWO drum hits and went “easy.” chat did that sound like anything to you?",
    "i found a game that starts with just the drums and adds more instruments until you guess the song. i swear i know this one from the car. chat what’s the title before i embarrass myself 😭",
    "wdym there’s a game that gives you the drums and expects you to name the song before the singer shows up 😭 chat what would you guess right now?",
    "someone made a game where the song comes in one instrument at a time. i’ve confidently said “wait i know this” twice and we’re still on the drums. chat do you actually know it?",
    "there’s a game where you guess the song from the drums first and my roommate went “oh this was at every school dance.” chat was this at yours too or are they making things up?",
    "i tried a game that plays you the drums and adds more instruments as hints. now i’m trying to remember a song by picturing the car i used to hear it in. chat anything?",
    "Bandle played me JUST the drums and my friend said “you had this as your alarm.” WHY would they tell me that instead of the title 😭 chat do you know it?",
    "why did nobody tell me there’s a song guessing game where the vocals are basically the last clue. i’ve been relying on hearing the title in the chorus my entire life. chat are we getting this before then?",
    "i found a game that builds the song one instrument at a time and somehow the drums made me remember an entire music video before i remembered the song. chat what’s the title?",
    "there’s a game where you guess the song before the singer comes in. my friend heard the first clue and turned their phone around to show me they’d already typed an answer. chat what are y’all locking in?",
    "wdym the first clue in this song guessing game is the drummer having a moment by themselves 😭 chat what song is this supposed to be?",
    "Bandle gives you one instrument at a time and i got so excited when the bass came in that my friend thought i knew the answer. i just liked the bass. chat do you actually have a guess?",
    "someone made a game where you hear the drums first and now my dad’s standing in the doorway going “leave it playing, i’ll get it.” chat do we wait for him or take the next clue?",
    "i opened a game that makes you guess a song one instrument at a time and told my friend “i’ll know it when the guitar comes in.” why did i say that like i also knew there was gonna be a guitar. chat what’s your guess?",
    "wdym i can recognize this song from someone singing it terribly in the kitchen but the actual drums on Bandle have me staring at a wall 😭 chat do you hear it yet?",
    "there’s a game that starts with the drums and adds instruments until you get the song. my friend said “think grocery store.” that somehow helped. chat what song do you hear in aisle five?",
    "i found a game where you try to name the song before the vocals. my roommate keeps saying “you’re gonna be mad when you see the answer” and now i’m taking this personally. chat do you know it?",
    "someone made a song guessing game that adds one instrument at a time and i just asked my friend if humming my guess counts. they said “you’re humming the drums.” chat can anyone save me here?",
    "Bandle starts with the drums and my friend guessed the song so fast i thought they were telling me to skip it. chat did you hear enough to guess already?",
    "there’s a game where you try to recognize the song one instrument at a time… i’ve heard enough to know exactly who i’d send it to and somehow still can’t name it. chat who’s got it?",
]
HOOK_LINES = [   # перенос по смыслу (фраза на строку); слова — ТЗ дословно (assert ниже)
    ['wdym there’s a game', 'where you guess a song', 'one instrument at a time…', 'it starts with JUST the drums 😭', 'chat do you know', 'this one already?'],
    ['why did no one tell me', 'there’s a game where you try', 'to guess the song', 'before the vocals come in…', 'i heard the drums', 'and guessed the wrong DECADE.', 'chat what song', 'are y’all hearing?'],
    ['someone made a game', 'where you guess the song', 'from the drums,', 'then it adds another instrument', 'if you need a hint.', 'i’m about to need the singer', 'to introduce themselves 😭', 'chat any guesses?'],
    ['there’s a game', 'that plays you the drums first', 'and adds instruments as clues…', 'tell me why my mom knew it', 'before i even heard the bass.', 'chat did you get it', 'that fast too?'],
    ['wdym Bandle', 'just played me the drums', 'and asked for the whole song 😭', 'i can literally hear', 'the chorus in my head', 'but can’t think of a single word.', 'chat what is this song'],
    ['someone made a game', 'where you guess a song', 'one instrument at a time', 'and i was like', '“finally something', 'i’ll be good at” …', 'anyway chat please tell me', 'y’all are waiting', 'for the vocals too'],
    ['why did nobody tell me', 'there’s a game', 'where you can guess the song', 'before the singer even comes in…', 'my friend heard TWO drum hits', 'and went “easy.”', 'chat did that sound', 'like anything to you?'],
    ['i found a game', 'that starts with just the drums', 'and adds more instruments', 'until you guess the song.', 'i swear i know this one', 'from the car.', 'chat what’s the title', 'before i embarrass myself 😭'],
    ['wdym there’s a game', 'that gives you the drums', 'and expects you', 'to name the song', 'before the singer shows up 😭', 'chat what would you guess', 'right now?'],
    ['someone made a game', 'where the song comes in', 'one instrument at a time.', 'i’ve confidently said', '“wait i know this” twice', 'and we’re still on the drums.', 'chat do you actually know it?'],
    ['there’s a game', 'where you guess the song', 'from the drums first', 'and my roommate went', '“oh this was', 'at every school dance.”', 'chat was this at yours too', 'or are they making things up?'],
    ['i tried a game', 'that plays you the drums', 'and adds more instruments', 'as hints.', 'now i’m trying', 'to remember a song', 'by picturing the car', 'i used to hear it in.', 'chat anything?'],
    ['Bandle played me JUST the drums', 'and my friend said', '“you had this as your alarm.”', 'WHY would they tell me that', 'instead of the title 😭', 'chat do you know it?'],
    ['why did nobody tell me', 'there’s a song guessing game', 'where the vocals are', 'basically the last clue.', 'i’ve been relying on hearing', 'the title in the chorus', 'my entire life.', 'chat are we getting this', 'before then?'],
    ['i found a game', 'that builds the song', 'one instrument at a time', 'and somehow the drums', 'made me remember', 'an entire music video', 'before i remembered the song.', 'chat what’s the title?'],
    ['there’s a game', 'where you guess the song', 'before the singer comes in.', 'my friend heard the first clue', 'and turned their phone around', 'to show me', 'they’d already typed an answer.', 'chat what are y’all locking in?'],
    ['wdym the first clue', 'in this song guessing game', 'is the drummer', 'having a moment by themselves 😭', 'chat what song is this', 'supposed to be?'],
    ['Bandle gives you', 'one instrument at a time', 'and i got so excited', 'when the bass came in', 'that my friend thought', 'i knew the answer.', 'i just liked the bass.', 'chat do you actually', 'have a guess?'],
    ['someone made a game', 'where you hear the drums first', 'and now my dad’s standing', 'in the doorway going', '“leave it playing, i’ll get it.”', 'chat do we wait for him', 'or take the next clue?'],
    ['i opened a game', 'that makes you guess a song', 'one instrument at a time', 'and told my friend', '“i’ll know it', 'when the guitar comes in.”', 'why did i say that like', 'i also knew', 'there was gonna be a guitar.', 'chat what’s your guess?'],
    ['wdym i can recognize this song', 'from someone singing it', 'terribly in the kitchen', 'but the actual drums on Bandle', 'have me staring at a wall 😭', 'chat do you hear it yet?'],
    ['there’s a game', 'that starts with the drums', 'and adds instruments', 'until you get the song.', 'my friend said', '“think grocery store.”', 'that somehow helped.', 'chat what song do you hear', 'in aisle five?'],
    ['i found a game', 'where you try to name the song', 'before the vocals.', 'my roommate keeps saying', '“you’re gonna be mad', 'when you see the answer”', 'and now i’m taking', 'this personally.', 'chat do you know it?'],
    ['someone made', 'a song guessing game', 'that adds one instrument', 'at a time', 'and i just asked my friend', 'if humming my guess counts.', 'they said', '“you’re humming the drums.”', 'chat can anyone save me here?'],
    ['Bandle starts with the drums', 'and my friend guessed the song', 'so fast i thought', 'they were telling me to skip it.', 'chat did you hear enough', 'to guess already?'],
    ['there’s a game where you try', 'to recognize the song', 'one instrument at a time…', 'i’ve heard enough to know', 'exactly who i’d send it to', 'and somehow still can’t name it.', 'chat who’s got it?'],
]
assert [" ".join(x) for x in HOOK_LINES] == HOOKS, "перенос изменил текст ТЗ"

MOM = {3}
FRIEND = {6, 10, 12, 15, 17, 19, 21, 22, 23, 24}

# лица: (папка, префикс файла, от, до) — окна без разговора в камеру (слушают в наушниках, думают, реагируют)
SOLO = [("alex", "IMG_7215", 1.2, 13.0), ("alex", "IMG_7216", 1.0, 14.3), ("alex", "IMG_7217", 1.0, 21.0),
        ("alex", "IMG_7219", 1.0, 8.8), ("alex", "IMG_7220", 1.0, 15.3), ("alex", "IMG_7221", 1.0, 14.3)]
MOM_DUO = [("alex", "IMG_7200", 0.6, 22.2), ("alex", "IMG_7203", 0.6, 14.0)]


@functools.lru_cache(maxsize=None)
def face_file(folder: str, prefix: str) -> Path:
    fs = [p for p in (PX / folder).glob(f"{prefix}*.mp4") if ".part" not in p.name]
    assert len(fs) == 1, (folder, prefix, fs)
    return fs[0]


@functools.lru_cache(maxsize=None)
def dur_of(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def face_pools() -> dict[str, list[tuple]]:
    """Marinna: pt A — в конце ролика вставляет наушник и слушает (последние 3,4 с); pt B — вдвоём с другом."""
    solo, friend = list(SOLO), []
    for p in sorted((PX / "marinna").glob("ptA_*.mp4")):
        if ".part" not in p.name:
            d = dur_of(p)
            solo.append(("marinna", p.stem, max(0.0, d - 3.45), d - 0.15))
    for p in sorted((PX / "marinna").glob("ptB_*.mp4")):
        if ".part" not in p.name:
            friend.append(("marinna", p.stem, 0.5, dur_of(p) - 0.4))
    return {"solo": solo, "mom": MOM_DUO, "friend": friend}


# ---------------- текст: TikTok classic (чёрный на белой плашке, плашки строк сливаются) ----------------
@functools.lru_cache(maxsize=None)
def font(px: int):
    return R._load_font(px)


def tw(s: str, px: int) -> float:
    return A._line_width_mixed(s, font(px), px, 0)


def wrap(text: str, px: int, maxw: float) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and tw(c, px) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = c
    return out + ([cur] if cur else [])


def wrap_bal(text: str, px: int, maxw: float) -> list[str]:
    """То же число строк, что у жадного переноса, но строки ровнее (без «висячих» слов)."""
    n = len(wrap(text, px, maxw))
    lo, hi = maxw * 0.55, maxw
    for _ in range(14):
        mid = (lo + hi) / 2
        if len(wrap(text, px, mid)) <= n:
            hi = mid
        else:
            lo = mid
    return wrap(text, px, hi)


PADX, PADY = 0.40, 0.17       # поля плашки в долях кегля


def block_h(lines: list[str], px: int) -> int:
    lh = round(px * 1.30)
    return lh * len(lines) + round(px * PADY) * 2


def draw_line(img: Image.Image, d: ImageDraw.ImageDraw, x: float, y_top: int, line: str, px: int) -> None:
    f = font(px)
    ascent, _ = f.getmetrics()
    base = y_top + ascent
    cx = x
    e_px = A._emoji_px(px)
    for kind, chunk in A._tokenize_runs(line):
        if not chunk:
            continue
        if kind == "emoji":
            em = A._apple_emoji_rgba(chunk, e_px)
            if em is not None:
                img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
        else:
            d.text((cx, base), chunk, font=f, anchor="ls", fill=(0, 0, 0, 255))
        cx += A._chunk_width(chunk, kind, f, px, 0)


def lines_of(text: str) -> list[str]:
    return HOOK_LINES[HOOKS.index(text)] if text in HOOKS else [text]


def box_layer(text: str, px: int, y_top: int, maxw: float) -> tuple[Image.Image, int]:
    """Слой 1080×1920 с плашками; возвращает слой и низ блока. Строки — ручной перенос по смыслу."""
    lines = lines_of(text)
    assert max(tw(ln, px) for ln in lines) <= maxw + 0.5, (text[:30], px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh, px_pad, py_pad = round(px * 1.30), round(px * PADX), round(px * PADY)
    r = round(px * 0.42)
    y = y_top + py_pad
    rects = []
    for ln in lines:
        w = tw(ln, px)
        x0 = (W - w) / 2
        rects.append((x0 - px_pad, y - py_pad, x0 + w + px_pad, y + lh + py_pad, x0, ln, y))
        y += lh
    for x0, y0, x1, y1, *_ in rects:                       # плашки строк перекрываются — получается одна форма
        d.rounded_rectangle((round(x0), round(y0), round(x1), round(y1)), radius=r, fill=(255, 255, 255, 255))
    for *_, tx, ln, ty in rects:
        draw_line(img, d, tx, ty + round(px * 0.08), ln, px)
    return img, int(rects[-1][3])


def fit_px(text: str) -> int:
    """Самый крупный кегль, при котором ни одна строка не переносится заново и блок ≤ 600 px."""
    lines = lines_of(text)
    for px in range(52, 33, -1):
        maxw = TEXT_X1 - TEXT_X0 - 2 * round(px * PADX)
        if max(tw(ln, px) for ln in lines) <= maxw and block_h(lines, px) <= 600:
            return px
    raise SystemExit(f"не влезает: {text[:40]}")


def layer(text: str, y_top: int, px: int | None = None) -> tuple[Path, int, int, int]:
    """PNG слоя, обрезанный по содержимому: (путь, x, y, низ блока). Имя по содержимому — одно на всех машинах."""
    px = px or fit_px(text)
    key = hashlib.md5(f"{text}|{y_top}|{px}|v2".encode()).hexdigest()[:12]
    png = LAY / f"t_{key}.png"
    meta = png.with_suffix(".json")
    if png.exists() and meta.exists():
        m = json.loads(meta.read_text())
        return png, m["x"], m["y"], m["bottom"]
    LAY.mkdir(parents=True, exist_ok=True)
    img, bottom = box_layer(text, px, y_top, TEXT_X1 - TEXT_X0 - 2 * round(px * PADX))
    chk = img if y_top >= 200 else img.transform(img.size, Image.AFFINE, (1, 0, 0, 0, 1, -1400))
    if bad := check_overlay(chk):
        raise SystemExit(f"текст вне безопасной зоны: {bad} — {text[:40]}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_suffix(f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        meta.write_text(json.dumps(dict(x=x0, y=y0, bottom=bottom, px=px)))
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0, bottom


# ---------------- раунды игры ----------------
def rounds() -> list[dict]:
    out = []
    for f in sorted((D / "rounds").glob("*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            ok_len = min(r["run"], r["clean"]) >= DUR + 0.2
            if ok_len and not r["banned"] and r["song"].strip():
                out.append(r)
    return out


def lufs(x: np.ndarray, sr: int = 48000) -> float:
    """BS.1770-4 (K-фильтр для 48 кГц), numpy — как в 1991."""
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def gain_for(clip: str, ss: float) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{DUR}", "-i", str(PX / "game" / f"{clip}.mp4"),
                          "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.float32) / 32768
    return float(np.clip(-14.0 - lufs(a), -12, 14))


# ---------------- план ----------------
def plan(seed: int = 2125) -> list[dict]:
    rng = random.Random(seed + (1000 if TOPUP else 0))
    pools = face_pools()
    rr = rounds()
    assert rr, "нет раундов: сначала analyze_2125_rounds.py"
    drums = [r for r in rr if re.fullmatch(r"1\s*Drums", r["row1"].strip(), re.I)]
    rows, rq, rqd, used = [], [], [], {}
    for plat in ("TT", "YT", "IG"):
        hooks = []
        while len(hooks) < COUNTS[plat]:
            hk = list(range(len(HOOKS)))
            rng.shuffle(hk)
            hooks += hk
        for n in range(COUNTS[plat]):
            k = hooks[n]
            if k in MOM:
                pool = pools["mom"] if rng.random() < 0.75 else pools["solo"]
            elif k in FRIEND:
                pool = pools["friend"] if rng.random() < 0.7 else pools["solo"]
            else:
                pool = pools["solo"] if rng.random() < 0.8 else pools["friend"]
            folder, pref, a, b = rng.choice(pool)
            F = rng.choice([2.3, 2.5, 2.7, 3.0])
            fs = round(rng.uniform(a, max(a, b - F - 0.1)), 2)
            zf = rng.choice([1.0, 1.05, 1.1, 1.15])
            if "just the drums" in HOOKS[k].lower() and drums:
                if not rqd:
                    rqd = drums[:]
                    rng.shuffle(rqd)
                r = rqd.pop()
            else:
                if not rq:
                    rq = rr[:]
                    rng.shuffle(rq)
                r = rq.pop()
            lim = min(r["run"], r["clean"]) - DUR - 0.15
            off = round(rng.uniform(0, min(lim, 3.0)), 2)
            used[(r["clip"], r["t0"])] = used.get((r["clip"], r["t0"]), 0) + 1
            rows.append(dict(plat=plat, n=n, k=k, folder=folder, face=pref, fs=fs, F=F, zf=zf,
                             fyf=rng.uniform(0.0, 0.35), fx=rng.random(), mir=rng.random() < 0.5,
                             bri=round(rng.uniform(-0.02, 0.025), 3), sat=round(rng.uniform(0.95, 1.07), 3),
                             clip=r["clip"], t0=r["t0"], off=off, song=r["song"], zg=rng.choice([1.0, 1.04, 1.08]),
                             ty=rng.choice(TEXT_Y)))
    return rows


def out_path(v: dict) -> Path:
    if TOPUP:
        na = v["n"] + BASE[v["plat"]]
        return ROOT / "output" / topup_folder(v["plat"], na) / f"2125_bandle_{v['plat'].lower()}_{na + 1:03d}_1.mp4"
    return ROOT / "output" / FOLDER[v["plat"]] / f"2125_bandle_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    hook_png, hx, hy, hbot = layer(HOOKS[v["k"]], v["ty"])
    btw_png, bx, by0, _ = layer(BTW, 0, px=BTW_PX)
    btw_h = Image.open(btw_png).height
    F = v["F"]
    nff = round(F * FPS)
    ngf = NF - nff
    # лицо: кроп-зум в распаковщике (cuvid), ближе к верху кадра (лицо)
    z = v["zf"]
    fw, fh = G._even(W / z), G._even(H / z)
    fx, fy = G._even((W - fw) * v["fx"]), G._even((H - fh) * v["fyf"])
    face = face_file(v["folder"], v["face"])
    fin = ["-c:v", "h264_cuvid"]
    if z > 1:
        fin += ["-crop", f"{fy}x{H - fy - fh}x{fx}x{W - fx - fw}", "-resize", f"{W}x{H}"]
    fin += ["-ss", f"{v['fs']:.3f}", "-t", f"{F + 0.5:.2f}", "-i", str(face)]
    # игра: срез статус-бара + зум в распаковщике; ряд 1 — сразу под стеной текста
    zg = v["zg"]
    cw = G._even(GW / zg)
    cx = G._even((GW - cw) / 2)
    gh_out = G._even((GH - G_TOP) * W / cw)
    gin = ["-c:v", "h264_cuvid", "-crop", f"{G_TOP}x0x{cx}x{GW - cx - cw}", "-resize", f"{W}x{gh_out}"]
    gt = v["t0"] + v["off"]
    gin += ["-ss", f"{gt + F:.3f}", "-t", f"{DUR - F + 0.5:.2f}", "-i", str(PX / "game" / f"{v['clip']}.mp4")]
    sc = W / cw
    hh = G._even(HEAD_H * sc)
    head_y = v["ty"] - 14 - hh                              # шапка игры над стеной текста
    rcut = G._even((RCUT - G_TOP) * sc)
    row1_top = hbot + 26
    gap = G._even(row1_top - (ROW1 - RCUT) * sc - (head_y + hh))
    assert head_y >= 0 and gap >= 0, (head_y, gap)
    gfit = (f"split=2[ga][gb];[ga]crop={W}:{hh}:0:0,pad={W}:{head_y + hh}:0:{head_y}:color={NAVY}[hd];"
            f"[gb]crop={W}:ih-{rcut}:0:{rcut},pad={W}:ih+{gap}:0:{gap}:color={NAVY}[rw];"
            f"[hd][rw]vstack=2,crop={W}:{H}:0:0")
    by = None
    for k in (5, 4, 3):                                     # просвет под рядом k: центр плашки — центр просвета
        gc = row1_top + ((k - 1) * ROW_STEP + ROW_H + (ROW_STEP - ROW_H) / 2) * sc
        y = int(round(gc - btw_h / 2)) // 2 * 2
        if y + btw_h <= 1536:
            by = y
            break
    assert by is not None and by >= 900, by
    gain = v.get("gain")
    if gain is None:
        gain = gain_for(v["clip"], gt)
    hf = ",hflip" if v["mir"] else ""
    cut = nff / FPS
    fc = (f"[0:v]settb=1/{FPS},setpts=N,setsar=1{hf},eq=brightness={v['bri']}:saturation={v['sat']},"
          f"tpad=stop_mode=clone:stop_duration=0.3,trim=end_frame={nff},setpts=PTS-STARTPTS,format=yuv420p[f];"
          f"[1:v]settb=1/{FPS},setpts=N,setsar=1,{gfit},tpad=stop_mode=clone:stop_duration=0.3,"
          f"trim=end_frame={ngf},setpts=PTS-STARTPTS,format=yuv420p[g];"
          f"[f][g]concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N[bg];"
          f"[bg][3:v]overlay={hx}:{hy}[o1];"
          f"[o1][4:v]overlay={bx}:{by}:enable='gte(t,{cut + 0.35:.3f})',format=yuv420p[v];"
          f"[2:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,volume={gain:.2f}dB,afade=t=in:d=0.02,"
          f"afade=t=out:st={DUR - 0.25}:d=0.25,alimiter=limit=0.84:level=0,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *fin, *gin,
           "-vn", "-ss", f"{gt:.3f}", "-t", f"{DUR + 0.3:.2f}", "-i", str(PX / "game" / f"{v['clip']}.mp4"),
           "-i", str(hook_png), "-i", str(btw_png),
           "-filter_complex", fc, "-map", "[v]", "-map", "[aud]",
           "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


def prep_layers() -> None:
    for t in HOOKS:
        for y in TEXT_Y:
            layer(t, y)
    layer(BTW, 0, px=BTW_PX)


def sheet(files: list[Path], times: tuple, dest: Path) -> None:
    ins, fl = [], []
    for d in files:
        for t in times:
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=216:384[x{len(fl)}]")
    n, cols = len(fl), len(times)
    lay = "|".join(f"{(i % cols) * 216}_{(i // cols) * 384}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(dest)], check=True)


def test(n: int = 6) -> int:
    rows = plan()
    prep_layers()
    pick, seen_k, seen_face, seen_clip = [], set(), set(), set()
    for v in rows:                                         # разные хуки, лица и записи (эпохи)
        if v["k"] in seen_k or v["face"] in seen_face or v["clip"] in seen_clip:
            continue
        if pick and v["folder"] == pick[-1]["folder"]:        # Alex и Marinna по очереди
            continue
        pick.append(v)
        seen_k.add(v["k"]), seen_face.add(v["face"]), seen_clip.add(v["clip"])
        if len(pick) == n:
            break
    if 0 not in seen_k:                                    # главный хук ТЗ — обязательно в тестах
        v0 = next(v for v in rows if v["k"] == 0)
        pick[0] = v0
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.mp4"):
        old.unlink()
    jobs = [(v, out / f"2125_t{i + 1}_hook{v['k']}_{v['folder']}_{v['clip']}_{v['plat'].lower()}.mp4")
            for i, v in enumerate(pick)]
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    print(f"{len(jobs)} тестов за {time.time() - t0:.1f} с")
    sheet([d for _, d in jobs], (0.5, 2.0, 2.9, 3.6, 5.5), out / "test_sheet.jpg")
    for v, d in jobs:
        print(d.name, "| песня:", v["song"], "| bad:", G.bad_frames(d))
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    prep_layers()
    cl = Claims(WORK / ("claims_2171" if TOPUP else "claims"))
    prog = Progress("build_2125_bandle.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
            bad = G.bad_frames(dest)
            if bad:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"плохие кадры {bad[:8]}")
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2125 Bandle: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--topup", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
