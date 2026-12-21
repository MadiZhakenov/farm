#!/usr/bin/env python3
"""POST-2312 Inspoy — история-текстволл: концепт карусели @riley.and.vance (история слайдами + Inspoy) в формате видео.

ТЗ 11.12: «копируем концепт но на новый формат»; первая часть — лицо нашего креатора, вторая — запись Inspoy
в телефоне; музыка драматичная; 500 TT + 50 YT + 20 IG.
  * 9 историй ТЗ дословно (в списке ТЗ 26 пунктов, но это 9 текстов с повторами; assert на каждое слово);
  * переносы по смыслу (| — фразы можно склеить в строку, || — конец предложения: строки не склеиваем, тут можно
    сменить экран, ^ — запасной перенос, только если фраза не влезает); кегль ОДИН на все истории режима;
  * режим 1 (юзер 11.12: «всего 7 секунд: 3 сек реакция и 4 сек показываем приложуху») — вся история одним экраном
    на все 7 с: лицо 3 с (2 куска с наездом) → Inspoy в руке 4 с; режимы 2/3 (14–15 с) отклонены как слишком длинные;
  * режим 2 — 2 экрана по 7 с: лицо (первая половина истории) → Inspoy в руке (вторая половина), 14 с;
    режим 3 — 3 экрана по 5 с: лицо (завязка) → Inspoy → Inspoy, 15 с;
  * текст — белый с тонкой чёрной обводкой (одобрен в 2190), запись Inspoy притемнена, чтобы текст читался;
  * лицо — «наши от Влада» (downloads/1781/pool, src=vlad): 2 куска одного человека в одной одежде, наезд на склейке;
  * Inspoy — записи «телефон в руке» из 2133 (downloads/inspoy_what/px), моменты «тап → результат» про одежду;
  * звук — драматичные треки без Content ID, громкость −14 LUFS по замеру куска.
Уникализация не включена.

  python build_2312_inspoy_story.py --test                → output/_work/2312/test (9 историй, оба режима)
  python build_2312_inspoy_story.py --batch --mode 2      → output/2312_inspoy_TT_200_p1… + YT_50 + IG_20
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
PT = {1: 7.0, 2: 7.0, 3: 5.0}                                   # секунд на экран
FACE_T = {1: 3.0, 2: 7.0, 3: 5.0}                               # секунд лица в начале (остальное — Inspoy)
POOL = ROOT / "downloads" / "1781" / "pool"
META = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))
APPDIR = ROOT / "downloads" / "inspoy_what" / "px"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["drama_491632.mp3", "sadpiano_575883.mp3", "piano_508963.mp3", "trailer_576568.mp3", "trailer_627555.mp3"]
WORK = ROOT / "output" / "_work" / "2312"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
TX0, TX1 = 150, 930
ZMAX = 1.35
LH = 1.20
COUNTS = {"TT": 500, "YT": 50, "IG": 20}

# Inspoy в руке (из 2133): (прокси, начало «тап → результат», зум, центр y доли) — только одежда, без анализа лица
APP = [
    ("o4", 1.90, 1.12, 0.52),    # фото обуви → «Start» → похожие пары
    ("o4b", 4.60, 1.10, 0.50),   # свитер из гардероба → образы с ним
    ("o6", 7.50, 1.12, 0.50),    # джинсы → тап → готовые образы
    ("o7", 7.60, 1.18, 0.52),    # сумка → «Start searching» → похожие сумки
    ("o8", 9.80, 1.05, 0.50),    # туфли → «How to style» → образы
    ("o8b", 8.60, 1.25, 0.52),   # сапоги → поиск → результаты
    ("o9", 8.00, 1.12, 0.52),    # рубашка → поиск → результаты, палец листает
    ("o3b", 18.90, 1.35, 0.50),  # гардероб → куртка → «How to style» → образы
    ("o1b", 21.40, 1.35, 0.50),  # образы появляются, палец листает
    ("o2b", 21.00, 1.35, 0.50),  # «How to style» → образы с футболкой
    ("o2", 48.90, 1.35, 0.55),   # поиск по фото футболки → результаты, палец листает
]

T = [
    "my boyfriend just texted “can you wear something less you tonight” and now i’m sitting on the edge of my bed in one boot. it’s my first dinner with his friends, so i open Inspoy and send him two other looks. he goes “the second one. i already told them you’re super low-key.” i ask what that’s supposed to mean and he says “i just don’t want you to feel out of place.” then one of his friends texts me separately. “please tell me you’re wearing those boots. i’ve been scared to wear mine.” do i show up in the boots or tell him why i’m suddenly not in the mood for dinner?",
    "my boyfriend sent me a screenshot to help me pick an outfit and accidentally left his group chat open at the top. i’d sent him two looks from Inspoy because we were going to his friend’s birthday. right above my pictures, he’d written “which one makes her look like she actually wants to be there?” so i read the replies. i’m expecting the worst and his friend goes “she asked me last week if she could help with the cake. why do you keep telling us she hates us?” i’ve been skipping stuff for months because my boyfriend says they don’t really invite me. do i ask him what’s going on or reply directly to his friend?",
    "the guy i’ve been seeing for three months just told me i can come to his birthday, but i have to introduce myself as his friend. i’m on Inspoy looking for something to wear when his sister texts “he finally told you, right?” i say “told me what?” she sends me a screenshot of the family chat. his mom asked if he was bringing his girlfriend and he said “probably, if she’s free.” under that is a picture of ME. so now i’m apparently his girlfriend to his mom and his friend to everyone who’ll actually be there. would you go and let him introduce you or ask why he needs two versions of this?",
    "my boyfriend’s sister just told me to bring a second outfit to their family dinner. i thought there was a dress code nobody told me about, so i open Inspoy and ask her what everyone usually wears. she goes “whatever they want. it’s for when he asks you to change.” i laugh and say he only did that once. she looks at me for a second and goes “do you still have the skirt you wore when we met?” i do. it’s in the back of my closet because he told me she thought it was too much. she just asked if she could borrow it. would you bring that up with him before dinner or wear the skirt and see what he says?",
    "my best friend just asked if she can borrow my dress to go on a date with my ex. she sends me the look we put together on Inspoy last month and goes “i know this sounds bad but please let me finish.” i’m ready for her to tell me they’ve been talking for weeks. instead she says “he asked me yesterday. i said yes because i thought you’d want to know when he started trying.” then she shows me her old messages. his first one is dated two days before we broke up. i just asked her why she still needs the dress and she goes “because i do still want to go.” what would you even say back to that?",
    "my boyfriend told me to delete the picture i posted from dinner. i thought it was because his eyes were closed, so i open Inspoy to find the outfit again and offer to take a solo pic tomorrow. he goes “you can keep it up if you crop the booth.” i zoom in and there’s a woman’s scarf on the seat next to him. i ask if that’s what he means. he says “yeah, my mom was there right before you got there. i told her i was having dinner alone.” i’m about to get mad when he adds “she keeps asking when you’re taking me back. i wanted us to figure that out first.” would that make you feel better or worse?",
    "my boyfriend just asked why i “never dress up for him anymore” while i’m literally getting dressed for our date. i open Inspoy and show him the look i picked out. he goes “no, i mean like you do when you go out with your friends.” so i pull up a photo from last friday. same dress. same earrings. he stares at it and goes “oh. i think you just look happier in that picture.” now we’re sitting on opposite ends of the couch in our shoes and i can’t stop thinking about it because he’s right. i still want to go to dinner. what do you even say first when both of you finally notice it?",
    "my ex asked me to wear the dress from our first date so he’d “know i was giving him a real chance.” i’m on Inspoy figuring out what to wear instead when his sister calls and asks if he’s bringing me as his date to her wedding. i say “what wedding?” she goes “the one tomorrow. you’ve been on the seating chart for months.” turns out the coffee he just asked me to get is at the hotel where everyone’s staying. he hasn’t told his family we broke up. i’d happily have coffee with him. i would NOT have agreed to be in a family photo by 4. do i tell his sister or give him one chance to do it himself?",
    "my boyfriend’s mom just sent me a picture of what she wants me to wear to dinner with them. fine, whatever, until i open Inspoy to find something similar and he goes “wait, she sent you THAT one?” then he shows me a photo from five years ago. same dress, same pose, same restaurant. it’s his ex’s birthday picture. i ask him why his mom would even have that saved and he goes “because it’s the last nice picture she has of me.” then he asks if we can take a new one tonight. i actually understand why she wants the photo now, but wearing the same dress still feels weird. would you tell her you recognized it or just show up in your own outfit?",
]

PH = [
    "my boyfriend just texted | “can you wear ^ something less ^ you tonight” | and now i’m sitting | on the edge of my bed | in one boot. || "
    "it’s my first dinner ^ with his friends, | so i open Inspoy | and send him ^ two other looks. || "
    "he goes “the second one. | i already told them | you’re super low-key.” || "
    "i ask what that’s ^ supposed to mean | and he says | “i just don’t want you | to feel out of place.” || "
    "then one of his friends | texts me separately. || "
    "“please tell me | you’re wearing ^ those boots. | i’ve been scared ^ to wear mine.” || "
    "do i show up ^ in the boots | or tell him why | i’m suddenly not ^ in the mood for dinner?",

    "my boyfriend sent me ^ a screenshot | to help me pick an outfit | and accidentally left ^ his group chat open | at the top. || "
    "i’d sent him two looks ^ from Inspoy | because we were going | to his friend’s birthday. || "
    "right above my pictures, | he’d written | “which one makes her look | like she actually ^ wants to be there?” || "
    "so i read the replies. || "
    "i’m expecting the worst | and his friend goes | “she asked me last week | if she could help ^ with the cake. | "
    "why do you keep ^ telling us | she hates us?” || "
    "i’ve been skipping stuff ^ for months | because ^ my boyfriend says | they don’t really invite me. || "
    "do i ask him ^ what’s going on | or reply directly ^ to his friend?",

    "the guy i’ve been seeing | for three months | just told me | i can come to his birthday, | but i have to ^ introduce myself | "
    "as his friend. || "
    "i’m on Inspoy | looking for something ^ to wear | when his sister texts | “he finally told you, right?” || "
    "i say “told me what?” || "
    "she sends me a screenshot | of the family chat. || "
    "his mom asked | if he was bringing ^ his girlfriend | and he said | “probably, if she’s free.” || "
    "under that ^ is a picture of ME. || "
    "so now i’m apparently | his girlfriend to his mom | and his friend to everyone | who’ll actually be there. || "
    "would you go | and let him introduce you | or ask why he needs | two versions of this?",

    "my boyfriend’s sister | just told me to bring | a second outfit | to their family dinner. || "
    "i thought there was ^ a dress code | nobody told me about, | so i open Inspoy | and ask her | what everyone ^ usually wears. || "
    "she goes ^ “whatever they want. | it’s for when he asks you ^ to change.” || "
    "i laugh and say | he only did that once. || "
    "she looks at me ^ for a second | and goes | “do you still have the skirt | you wore when we met?” || "
    "i do. | it’s in the back ^ of my closet | because he told me | she thought ^ it was too much. || "
    "she just asked | if she could borrow it. || "
    "would you bring that up ^ with him | before dinner | or wear the skirt | and see what he says?",

    "my best friend just asked | if she can borrow my dress | to go on a date ^ with my ex. || "
    "she sends me the look | we put together on Inspoy ^ last month | and goes | “i know this sounds bad | but please let me finish.” || "
    "i’m ready for her ^ to tell me | they’ve been talking ^ for weeks. || "
    "instead she says | “he asked me yesterday. | i said yes | because i thought ^ you’d want to know | when he started trying.” || "
    "then she shows me ^ her old messages. || "
    "his first one is dated | two days before ^ we broke up. || "
    "i just asked her | why she still needs ^ the dress | and she goes | “because i do ^ still want to go.” || "
    "what would you even say ^ back to that?",

    "my boyfriend told me | to delete the picture | i posted from dinner. || "
    "i thought it was because | his eyes were closed, | so i open Inspoy | to find the outfit again | and offer to take ^ a solo pic tomorrow. || "
    "he goes ^ “you can keep it up | if you crop the booth.” || "
    "i zoom in | and there’s ^ a woman’s scarf | on the seat next to him. || "
    "i ask if that’s ^ what he means. || "
    "he says “yeah, | my mom was there | right before you got there. | i told her | i was having dinner alone.” || "
    "i’m about to get mad | when he adds | “she keeps asking | when you’re ^ taking me back. | i wanted us | to figure that out first.” || "
    "would that make you feel | better or worse?",

    "my boyfriend ^ just asked why | i “never dress up ^ for him anymore” | while i’m literally ^ getting dressed | for our date. || "
    "i open Inspoy | and show him the look ^ i picked out. || "
    "he goes “no, i mean | like you do | when you go out ^ with your friends.” || "
    "so i pull up a photo ^ from last friday. || "
    "same dress. | same earrings. || "
    "he stares at it and goes | “oh. | i think ^ you just look happier | in that picture.” || "
    "now we’re sitting | on opposite ends ^ of the couch | in our shoes | and i can’t stop ^ thinking about it | because he’s right. || "
    "i still want ^ to go to dinner. || "
    "what do you even say first | when both of you | finally notice it?",

    "my ex asked me to wear | the dress ^ from our first date | so he’d “know ^ i was giving him ^ a real chance.” || "
    "i’m on Inspoy | figuring out ^ what to wear instead | when his sister calls | and asks ^ if he’s bringing me | as his date ^ to her wedding. || "
    "i say “what wedding?” || "
    "she goes ^ “the one tomorrow. | you’ve been on ^ the seating chart | for months.” || "
    "turns out the coffee | he just asked me to get | is at the hotel | where everyone’s staying. || "
    "he hasn’t told his family | we broke up. || "
    "i’d happily have coffee ^ with him. || "
    "i would NOT have agreed | to be in a family photo ^ by 4. || "
    "do i tell his sister | or give him one chance | to do it himself?",

    "my boyfriend’s mom | just sent me a picture | of what she wants ^ me to wear | to dinner with them. || "
    "fine, whatever, | until i open Inspoy | to find something similar | and he goes | “wait, she sent you ^ THAT one?” || "
    "then he shows me a photo | from five years ago. || "
    "same dress, | same pose, | same restaurant. || "
    "it’s his ex’s ^ birthday picture. || "
    "i ask him why his mom | would even have ^ that saved | and he goes | “because it’s the last ^ nice picture | she has of me.” || "
    "then he asks | if we can take ^ a new one tonight. || "
    "i actually understand | why she wants ^ the photo now, | but wearing ^ the same dress | still feels weird. || "
    "would you tell her | you recognized it | or just show up | in your own outfit?",
]


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in range(len(T)):                                        # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def font(px: int):
    return R._load_font(px)


@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int) -> float:
    return A._line_width_mixed(line, font(px), px, 0)


def stroke(px: int) -> int:
    return max(2, round(px * 0.05))


def adv(px: int) -> int:
    return round(px * LH)


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int) -> tuple[tuple[str, ...], tuple[int, ...]] | None:
    lines, ends = [], []
    mw = (TX1 - TX0) - 2 * stroke(px)
    for s in sentences(k):
        units = []
        for ph in s:
            units += [words(ph)] if line_w(words(ph), px) <= mw else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if line_w(u, px) > mw:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and line_w(cand, px) > mw:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
        ends.append(len(lines))
    return tuple(lines), tuple(ends)


@functools.lru_cache(maxsize=None)
def pages(k: int, px: int, mode: int) -> tuple[tuple[str, ...], ...] | None:
    """mode экранов: режем на концах предложений так, чтобы самый длинный экран был покороче."""
    p = pack(k, px)
    if p is None:
        return None
    lines, ends = p
    best = None
    for cuts in combinations(ends[:-1], mode - 1):
        b = (0, *cuts, len(lines))
        sizes = [b[i + 1] - b[i] for i in range(mode)]
        key = (max(sizes), max(sizes) - min(sizes))
        if best is None or key < best[0]:
            best = (key, b)
    b = best[1]
    out = tuple(lines[b[i]:b[i + 1]] for i in range(mode))
    if max(len(pg) for pg in out) * adv(px) > (Y1 - Y0) - 40:
        return None
    return out


@functools.lru_cache(maxsize=None)
def px_of(mode: int) -> int:
    for px in range(80, 33, -1):
        if all(pages(k, px, mode) for k in range(len(T))):
            return px
    raise SystemExit(f"режим {mode}: не влезает")


def layer(k: int, mode: int, page: int) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_of(mode)
    lines = pages(k, px, mode)[page]
    hid = hashlib.md5(("\n".join(lines) + f"|{px}|{stroke(px)}|v1").encode()).hexdigest()[:12]
    png = LAY / f"L{k}_m{mode}p{page}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    a = adv(px)
    y = int((Y0 + Y1) / 2 - len(lines) * a / 2)
    f = font(px)
    e_px = A._emoji_px(px)
    for ln in lines:
        cx = (W - line_w(ln, px)) / 2
        base = y + f.getmetrics()[0]
        for kind, chunk in A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
            else:
                d.text((cx, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=stroke(px),
                       stroke_fill=(0, 0, 0, 255))
            cx += A._chunk_width(chunk, kind, f, px, 0)
        y += a
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


# ---------------- лицо: наши от Влада ----------------
def person(c: str) -> str:
    import re
    n = int(re.search(r"IMG_(\d+)", c).group(1))
    if 5663 <= n <= 5670:
        return "dark"
    if 5700 <= n <= 5799:
        return "fr2"
    if 8101 <= n <= 8103:
        return "bun_hoodie"
    if 8077 <= n <= 8108:
        return "bun_tank"
    return c.split("_")[1] + f"_{n}"


@functools.lru_cache(maxsize=None)
def people() -> dict:
    out: dict = {}
    for c, m in META.items():
        if m["src"] == "vlad" and (POOL / c).exists() and m["n"] >= 110:
            out.setdefault(person(c), []).append(c)
    return {p: sorted(cs) for p, cs in out.items() if len(cs) >= 2}


def rand_box(rng: random.Random, z: float, cyf: float = 0.5, jit: float = 0.06) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-jit, jit) * W
    cy = H * cyf + rng.uniform(-jit, jit) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


# ---------------- музыка ----------------
@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


@functools.lru_cache(maxsize=None)
def music_starts(name: str, dur: float) -> tuple[float, ...]:
    """Начала окон, где музыка уже играет и не проваливается в тишину (громкость по секундам, без тихих вступлений)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(NOCID / name), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    sec = len(x) // 8000
    db = 20 * np.log10(np.sqrt((x[:sec * 8000].reshape(sec, 8000) ** 2).mean(1)) + 1e-6)
    top = np.percentile(db, 90)
    out = []
    for s in range(1, int(sec - dur - 1)):
        w = db[s:s + int(dur) + 1]
        if w.min() > top - 18 and w.mean() > top - 9:
            out.append(float(s))
    return tuple(out)


def afx(dur: float) -> str:
    return f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.5:.3f}:d=0.5"


def lufs_of(path: Path) -> float:
    o = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(o[o.rindex("I:"):].split()[1])


def audio_wav(track: str, ss: float, dur: float, dest: Path) -> float:
    src = str(NOCID / track)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", src, "-vn",
                        "-af", f"{afx(dur)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    a = dest.with_suffix(".a.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", src, "-vn",
                    "-af", f"{afx(dur)},{ln},aresample=44100", "-ac", "2", str(a)], check=True)
    for _ in range(2):
        d = -14.0 - lufs_of(a)
        if abs(d) <= 0.6:
            break
        b = dest.with_suffix(".b.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-af",
                        f"volume={d:.2f}dB,alimiter=limit=0.84:attack=3:release=60:level=false", str(b)], check=True)
        b.replace(a)
    a.replace(dest)
    return lufs_of(dest)


# ---------------- план ----------------
def dur_of(mode: int) -> float:
    return PT[mode] * mode


def variant(rng: random.Random, plat: str, n: int, k: int, mode: int, use: dict) -> dict:
    pp = people()
    p = min(pp, key=lambda q: use.get(q, 0) / len(pp[q]) + rng.random() * 0.6)
    use[p] = use.get(p, 0) + 1
    cs = sorted(pp[p], key=lambda c: use.get(c, 0) + rng.random() * 2)[:2]
    for c in cs:
        use[c] = use.get(c, 0) + 1
    face_nf = int(round(FACE_T[mode] * FPS))
    nfs = [face_nf // 2, face_nf - face_nf // 2]
    za = rng.uniform(1.0, 1.12)
    zb = min(ZMAX, za + rng.uniform(0.12, 0.2))
    if rng.random() < 0.5:
        za, zb = zb, za
    face = [dict(clip=c, f0=rng.randint(0, max(0, META[c]["n"] - nf - 2)), nf=nf, **rand_box(rng, z))
            for c, nf, z in zip(cs, nfs, (za, zb))]
    app_nf = int(round(dur_of(mode) * FPS)) - face_nf
    ok = [a for a in APP if tlen(str(APPDIR / f"{a[0]}.mp4")) >= app_nf / FPS + 0.4]
    a = min(ok, key=lambda q: use.get(q[0], 0) + rng.random() * 1.5)
    use[a[0]] = use.get(a[0], 0) + 1
    ln = tlen(str(APPDIR / f"{a[0]}.mp4"))
    t0 = max(0.0, min(a[1] - rng.uniform(0.2, 0.8), ln - app_nf / FPS - 0.25))
    za2 = min(ZMAX, a[2] * rng.uniform(0.97, 1.05))
    app = dict(clip=a[0], t0=round(t0, 3), nf=app_nf, **rand_box(rng, za2, a[3], 0.02))
    tr = rng.choice(TRACKS)
    st = music_starts(tr, dur_of(mode))
    v = dict(plat=plat, n=n, k=k, mode=mode, who=p, face=face, app=app, mirror=rng.random() < 0.5,
             bri=round(rng.uniform(-0.06, -0.02), 3), abri=round(rng.uniform(-0.16, -0.12), 3), track=tr,
             ss=rng.choice(st) + round(rng.uniform(0, 0.9), 2))
    assert all(s["z"] <= ZMAX + 1e-6 for s in face) and app["z"] <= ZMAX + 1e-6
    return v


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    mode = v["mode"]
    dur = dur_of(mode)
    nf_all = int(round(dur * FPS))
    lays = [layer(v["k"], mode, i) for i in range(mode)]
    ins, fc = [], []
    for i, s in enumerate(v["face"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        ins += G.gpu_input(POOL / s["clip"], crop=crop, resize=(W, H) if crop else None)
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},setsar=1,format=yuv420p[s{i}]")
    a = v["app"]
    j = len(v["face"])
    ins += ["-ss", f"{a['t0']:.3f}", "-i", str(APPDIR / f"{a['clip']}.mp4")]
    fc.append(f"[{j}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={a['nf']},setpts=PTS-STARTPTS,"
              f"crop={a['w']}:{a['h']}:{a['x0']}:{a['y0']},scale={W}:{H}:flags=lanczos,"
              f"eq=brightness={v['abri']:.3f}:saturation=0.95,setsar=1,format=yuv420p[s{j}]")
    n = j + 1
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={nf_all},setpts=PTS-STARTPTS[bg]")
    cur = "bg"
    for p, (png, tx, ty) in enumerate(lays):
        ins += ["-i", str(png)]
        t1, t2 = p * PT[mode], (p + 1) * PT[mode]
        cond = f"gte(t,{t1 - 0.01:.2f})*lt(t,{t2 - 0.01:.2f})" if 0 < p < mode - 1 else (
            f"lt(t,{t2 - 0.01:.2f})" if p == 0 else f"gte(t,{t1 - 0.01:.2f})")
        out = "v" if p == mode - 1 else f"o{p}"
        en = "" if mode == 1 else f":enable='{cond}'"                # один экран — текст весь ролик
        fc.append(f"[{cur}][{n + p}:v]overlay={tx}:{ty}{en}[{out}]")
        cur = out
    fc.append(f"[{n + mode}:a]anull[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    wav = tmp.with_suffix(".wav")
    lu = audio_wav(v["track"], v["ss"], dur, wav)
    if not -15.5 <= lu <= -12.5:
        wav.unlink(missing_ok=True)
        raise RuntimeError(f"громкость {lu:.1f} LUFS")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav),
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", "-r", str(FPS),
                    *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)],
                   check=True, timeout=300)
    wav.unlink(missing_ok=True)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def plan(mode: int) -> list[dict]:
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 23121, "YT": 23122, "IG": 23123}[plat])
        use: dict = {}
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, i % len(T), mode, use))
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    if pl == "TT":
        i = v["n"] // 200 + 1
        size = min(200, COUNTS["TT"] - (i - 1) * 200)
        return ROOT / "output" / f"2312_inspoy_TT_{size}_p{i}" / f"2312_inspoy_tt_{v['n'] + 1:04d}_1.mp4"
    return ROOT / "output" / f"2312_inspoy_{pl}_{COUNTS[pl]}" / f"2312_inspoy_{pl.lower()}_{v['n'] + 1:03d}_1.mp4"


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    for md in (1,):
        px = px_of(md)
        print(f"режим {md}: {px} px, строк по экранам", [[len(pg) for pg in pages(k, px, md)] for k in range(len(T))],
              flush=True)
    rng = random.Random(2312)
    use: dict = {}
    grid = [(k, 1, ("TT", "YT", "IG")[k % 3]) for k in range(len(T))]
    rows = [variant(rng, plat, i, k, md, use) for i, (k, md, plat) in enumerate(grid)]

    def one(v):
        dest = out / f"2312_t{v['k'] + 1}_{v['mode']}ekr_{v['app']['clip']}_{v['plat'].lower()}_{v['n']}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["who"], v["track"], v["ss"], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool, mode: int) -> int:
    from core.farm_node import Claims, Progress
    rows = plan(mode)
    cl = Claims(WORK / "claims")
    prog = Progress("build_2312_inspoy_story.py")
    for k in range(len(T)):
        for i in range(mode):
            layer(k, mode, i)
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], v["mode"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2312 Inspoy история: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--mode", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.mode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
