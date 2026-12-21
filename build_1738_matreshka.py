#!/usr/bin/env python3
"""1738 «Жизнь в Матрёшке» + 1739 «Путь с нуля: день N» — Matreshka RP (ночь 22→23.11, юзер спит).

ТЗ (общее): быстрый темп, крупные субтитры, нативный 9:16 (герой/машина в кадре), сильный хук в первые 3 с, всё
по-русски; голоса — ТОЛЬКО живые голоса игроков из записей (без ИИ); смешная музыка фоном (Pixabay без Content ID);
промокод перебивкой в СЕРЕДИНЕ ролика (плашка поверх идущей сцены, клиент 18.11: без паузы, не фиолетовым).
  1738: ≥10 с; смешная сцена с войсом + субтитры + хук сверху (20 хуков ТЗ дословно) + «OTDUSHI / Промокод в описании 👇».
  1739: ≥15 с; кэпшн «день N: …» (14 кэпшнов ТЗ, строчными) + геймплей с голосами + субтитры + СЧЁТЧИК ДЕНЕГ +
        «NEWLIFE / промокод в описании 👇».
Формат — как примеры клиента (Final.zip, Концепт 1/2): игра на весь кадр 9:16 (кроп по герою), хук на белой плашке,
субтитры по словам (whisper-large-v3-turbo, кэш output/_work/1738/words_*.json).

Рецепт видеокарты (CLAUDE.md): распаковка h264_cuvid с crop/resize в распаковщике → кадры в памяти → обычные overlay
→ NVENC; одна распаковка готового ролика на все проверки (bad_frames + покадровая сверка + отпечатки); банк отпечатков
на видеокарте (half); приёмка ≤ 1 % общих кадров (порог 40 бит, обе стороны); две машины — заявки Claims + общий банк.

  python build_1738_matreshka.py --plan                 # варианты кропа по моментам (видеокарта) → variants.json
  python build_1738_matreshka.py --test                 # 6 + 6 тестов + листы QA → output/_work/1738/test
  python build_1738_matreshka.py --batch --proj 1738 --jobs 4 [--reverse]
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

os.environ.setdefault("GPU_VRAM_MAX_MB", "5500")     # ночь 22.11 п.18: новая сборка при видеопамяти < 5500 МБ
os.environ.setdefault("GPU_STAGGER", "3")              # п.18: не чаще раза в 3 с
from core import gpu_ffmpeg as G
from core import farm_node as NODE
from core.safe_zones import check_box, draw_overlay

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work" / "1738"
D = ROOT / "downloads" / "matryoshka"
R3 = ROOT / "downloads" / "night_1122" / "1738_mat" / "raw3"
SRC = {
    "g1": D / "src" / "gta_video_1.mp4",                   # RAW #2: два друга в войсе (2346×1080, 30 к/с)
    **{f"f{i}": R3 / f"f{i}.mp4" for i in range(1, 7)},   # RAW #3: креатор Эльшан (2532×1170, 50 к/с)
}
WORDS = {"g1": WORK / "words_g1.json", **{f"f{i}": WORK / f"words_f{i}.json" for i in range(1, 7)}}
MUSIC = D / "music_funny"                                  # Pixabay без Content ID (проверено 20.11)
TRACKS = ["quirky_616896.mp3", "humor_634990.mp3", "comedy_625697.mp3", "bouncy_578469.mp3",
          "turnitup_195069.mp3", "dustytrail_315882.mp3"]
SFXD = ROOT / "downloads" / "drops_beats" / "sfx"
WHOOSH = [SFXD / "whoosh" / "swing_487667.mp3", SFXD / "whoosh" / "simple_382724.mp3"]
POP = [SFXD / "pop" / "pop_402323.mp3", SFXD / "pop" / "pop_402324.mp3"]
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
F_XB = FONTS / "TikTokSans12pt-ExtraBold.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"

W, H = 1080, 1920
STRIP = (580, 1250)                                        # полоса отпечатков/сверки: игра между плашками и субтитрами
PROMO_LEN = 1.6
DEC_SEM = threading.BoundedSemaphore(int(os.environ.get("MR_DEC", "3")))   # ≤ 4 распаковок на сборщик (п.18)


def vram_wait(limit: int = int(os.environ.get("MR_VRAM", "5500"))) -> None:
    """Перед тяжёлым шагом на видеокарте: занято > limit МБ — ждать (п.14/17)."""
    from core import hw
    if not hw.nvidia():
        return
    while True:
        try:
            v = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=10).stdout.split()[0])
        except Exception:  # noqa: BLE001
            return
        if v <= limit:
            return
        time.sleep(10)
THR = 40
ACC_FRAC = float(os.environ.get("MR_ACC", "0.008"))       # приёмка: общих кадров ≤ 0.8 % (MR_ACC=0.01 — ровно 1 %)

PROJ = {
    "1738": dict(code="OTDUSHI", sub2="Промокод в описании", dur=(10.6, 13.4), name="matreshka"),
    "1739": dict(code="NEWLIFE", sub2="промокод в описании", dur=(15.2, 18.5), name="matreshka"),
}

# 1738 — хуки ТЗ дословно (по кругу), переносы по смыслу; «Звоню…» строчными (ТЗ: подпись строчными)
HOOKS = {
    "hleb": ["когда вышел из дома", "за хлебом"],
    "money": ["когда решил посчитать", "сколько денег ушло", "а месяц только начался"],
    "drug": ["ты с тем самым другом:"],
    "psih": ["как ощущается общение", "с тем самым другом", "который «никогда не психует»:"],
    "kopy": ["твои мысли каждый раз", "когда видишь копов", "(ты ниче не сделал)"],
    "rabota": ["вы с бро когда устроились", "на одну работу"],
    "mozg": ["тот самый бро", "с кем делишь один мозг на двоих"],
    "zumer": ["зумеры в первый день", "на работе"],
    "ment": ["звоню менту", "у которого получил права"],
    "taxi": ["базовая поездка в такси", "be like"],
    "taxi3": ["тот самый разговор", "с таксистом в 3 ночи"],
    "batya": ["когда батя сказал", "быть мужиком"],
    "poreshayu": ["когда друг сказал", "«я всё порешаю»"],
    "avito": ["когда у обоих права", "куплены на авито"],
    "zvuk": ["звук включи, это жесть"],
    "potracheno": ["друг в игре первый раз.", "ПОТРАЧЕНО: нервы"],
    "chat": ["любой пацанский чат", "буквально:"],
    "pov_chat": ["пов: зашел", "в любой пацанский чат"],
    "doverie": ["мы с бро если бы работали", "в службе доверия"],
    "prava_den": ["тот самый день", "после получения прав"],
}
# 1739 — кэпшны ТЗ дословно, строчными; «/» в ТЗ = перенос строки. money: (было, стало, подпись чипа)
CAPS = {
    "zepka": (["день 3: зепка капнула", "не хватило даже на шаурму 😭"], (0, 350, "зп")),
    "shagi": (["день 7: хожу 20 000 шагов", "в игре"], (1500, 1500, None)),
    "vybesit5": (["день 5: чек как быстро", "я смогу выбесить своего бро"], (3200, 3200, None)),
    "vybesit8": (["день 8: пытаюсь", "выбесить друга"], (4100, 4100, None)),
    "svoboda": (["день 14: тестирую свободу", "своих действий"], (12000, 12000, None)),
    "dorogo": (["день 2: а че все так дорого э"], (2000, 500, None)),
    "benz": (["день 3: купил тачку", "а денег на бенз нет 🤡"], (7000, 0, "тачка")),
    "nish": (["день 13: не бедный,", "а нишевый"], (150, 150, None)),
    "kupit": (["день 4: купить ли тачку?", "че думаете?"], (25000, 25000, None)),
    "ustal": (["день 1: начал новую жизнь,", "уже устал"], (1000, 1000, None)),
    "zpzp": (["день 9: от зп до зп"], (900, 900, None)),
    "vozduh": (["день 3: питаюсь воздухом"], (0, 0, None)),
    "temki": (["день 9: миллион за месяц", "на темках"], (30000, 30000, None)),
    "bezrab": (["день 1: уже не тот", "безработный, что раньше"], (0, 500, "первая зп")),
}

# сильный мат в субтитрах → звёздочки (звук — живая речь, не трогаем)
MAT = [(r"\bбляд\w*", "б***"), (r"\bблять\b", "б***"), (r"\bбля\b", "б***"), (r"\bнах(уй|ер)\b", "на***"),
       (r"\bпизд\w*", "п***"), (r"\bхуй\w*", "х***"), (r"\bхуе\w*", "х***"), (r"\bохуе\w*", "о***"),
       (r"\bохуи\w*", "о***"), (r"\bу[её]б\w*", "у***"), (r"\bза[её]б\w*", "за***"), (r"\bотъ[её]б\w*", "отъ***"),
       (r"\bд?ь?[её]б\w*", "е***"), (r"\bпидор\w*", "п***"), (r"\bних[уе][яй]\w*", "ни***"),
       (r"\bсук[аи]\b", "с***"), (r"\bмудак\w*", "м***")]


# ---------------- моменты ----------------
# id → dict(src, a, b — окно исходника (с), k0, k1 — ударная реплика + реакция (плашка промо их не закрывает),
#           hooks — ключи HOOKS (1738) или caps — ключи CAPS (1739), hx/hy — герой в долях кадра исходника,
#           fix — правки распознавания [(было, стало)], ev — время события денег (1739), note)
MOMENTS: dict[str, dict] = {}


def mom(mid: str, src: str, a: float, b: float, k0: float, k1: float, proj: str, keys: list[str],
        hx: float = 0.5, hy: float = 0.58, fix=None, ev: float | None = None, note: str = "", drop=None) -> None:
    MOMENTS[mid] = dict(id=mid, src=src, a=a, b=b, k0=k0, k1=k1, proj=proj, keys=keys, hx=hx, hy=hy,
                        fix=fix or [], ev=ev, note=note, drop=drop or [])


def mmss(s: str) -> float:
    m, sec = s.split(":")
    return int(m) * 60 + float(sec)


# ---------------- шрифты, текст, эмодзи ----------------
_FC: dict = {}


def font(px: int, path: Path = F_BLACK) -> ImageFont.FreeTypeFont:
    k = (px, str(path))
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(path), px)
    return _FC[k]


EMO = {"😭": "1f62d", "🤡": "1f921", "👇": "1f447", "💰": "1f4b0"}


def split_emoji(s: str) -> list[tuple[str, str]]:
    out, cur = [], ""
    for ch in s:
        if ch in EMO:
            if cur:
                out.append(("t", cur))
                cur = ""
            out.append(("e", ch))
        elif ch == "️":
            continue
        else:
            cur += ch
    if cur:
        out.append(("t", cur))
    return out


def line_w(s: str, f: ImageFont.FreeTypeFont, px: int) -> float:
    return sum(f.getlength(t) if k == "t" else px * 1.08 for k, t in split_emoji(s))


def draw_line(img: Image.Image, cx: float, base: float, s: str, f, px: int, fill, stroke=0, stroke_fill=None) -> None:
    d = ImageDraw.Draw(img)
    x = cx - line_w(s, f, px) / 2
    for k, t in split_emoji(s):
        if k == "t":
            d.text((x, base), t, font=f, anchor="ls", fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            x += f.getlength(t)
        else:
            e = Image.open(EMOJI / f"{EMO[t]}.png").convert("RGBA").resize((round(px * 0.98),) * 2, Image.LANCZOS)
            img.alpha_composite(e, (round(x + px * 0.05), round(base - px * 0.86)))
            x += px * 1.08


def plate(lines: list[str], top: int, px: int = 62) -> tuple[Image.Image, tuple]:
    """Белая плашка с тёмным текстом (одобренный хук Матрёшки 18.11), по центру x=540. → (слой W×H, рамка)."""
    f = font(px, F_XB)
    while px > 40 and max(line_w(s, f, px) for s in lines) > 728:
        px -= 2
        f = font(px, F_XB)
    asc, desc = f.getmetrics()
    adv = round(px * 1.2)
    tw = max(line_w(s, f, px) for s in lines)
    padx, pady = 32, 20
    box = (round(W / 2 - tw / 2 - padx), top, round(W / 2 + tw / 2 + padx),
           top + adv * (len(lines) - 1) + asc + desc + 2 * pady)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 7, box[2], box[3] + 7), radius=24, fill=(0, 0, 0, 85))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(9)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=24, fill=(255, 255, 255, 250))
    for i, s in enumerate(lines):
        draw_line(img, W / 2, top + pady + i * adv + asc, s, f, px, (20, 20, 20, 255))
    return img, box


def fmt_money(v: int) -> str:
    return f"{v:,}".replace(",", " ") + " ₽"


def money_pill(v: int, top: int, px: int = 60) -> tuple[Image.Image, tuple]:
    """Тёмная плашка-счётчик «💰 12 400 ₽» (как «ДЕНЬ 5 · 💰 4 975 ₽» в примере клиента), по центру."""
    f = font(px, F_BLACK)
    s = "💰 " + fmt_money(v)
    tw = line_w(s, f, px)
    padx, pady = 30, 14
    asc, desc = f.getmetrics()
    box = (round(W / 2 - tw / 2 - padx), top, round(W / 2 + tw / 2 + padx), top + asc + desc + 2 * pady - 6)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 6, box[2], box[3] + 6), radius=(box[3] - box[1]) // 2,
                                         fill=(0, 0, 0, 90))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=(22, 22, 26, 238))
    draw_line(img, W / 2, top + pady + asc - 3, s, f, px, (255, 212, 38, 255))
    return img, box


def chip(txt: str, plus: bool, top: int, px: int = 40) -> tuple[Image.Image, tuple]:
    f = font(px, F_BLACK)
    tw = f.getlength(txt)
    asc, desc = f.getmetrics()
    box = (round(W / 2 - tw / 2 - 24), top, round(W / 2 + tw / 2 + 24), top + asc + desc + 16)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    col = (34, 170, 74, 245) if plus else (222, 46, 46, 245)
    ImageDraw.Draw(img).rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=col)
    ImageDraw.Draw(img).text((W / 2, top + 8 + asc), txt, font=f, anchor="ms", fill=(255, 255, 255, 255))
    return img, box


def sub_img(txt: str, cy: int, px: int) -> tuple[Image.Image, tuple]:
    """Крупный субтитр: белый, чёрная обводка + мягкая тень, 1–2 строки по смыслу, по центру x=540."""
    f = font(px)
    st = max(4, round(px * 0.1))
    lines = [txt]
    if f.getlength(txt) + 2 * st > 740:
        ws = txt.split(" ")
        k = min(range(1, len(ws)), key=lambda i: abs(f.getlength(" ".join(ws[:i])) - f.getlength(" ".join(ws[i:]))))
        lines = [" ".join(ws[:k]), " ".join(ws[k:])]
        while px > 54 and max(f.getlength(s) for s in lines) + 2 * st > 740:
            px -= 2
            f = font(px)
            st = max(4, round(px * 0.1))
    asc, desc = f.getmetrics()
    adv = round(px * 1.1)
    top = cy - (adv * (len(lines) - 1) + asc) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for i, s in enumerate(lines):
        ds.text((W / 2, top + i * adv + asc + 5), s, font=f, anchor="ms", fill=(0, 0, 0, 150), stroke_width=st,
                stroke_fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    d = ImageDraw.Draw(img)
    for i, s in enumerate(lines):
        d.text((W / 2, top + i * adv + asc), s, font=f, anchor="ms", fill=(255, 255, 255, 255), stroke_width=st,
               stroke_fill=(0, 0, 0, 255))
    return img, img.getbbox()


def promo_plate(proj: str) -> Image.Image:
    """Жёлто-оранжевая плашка «OTDUSHI / Промокод в описании 👇» (как DVIJ 1647, примеры клиента — жёлтая)."""
    code, s2 = PROJ[proj]["code"], PROJ[proj]["sub2"]
    pw, ph, m = 760, 300, 30
    img = Image.new("RGBA", (pw + 2 * m, ph + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m + 6, m + 12, m + pw + 6, m + ph + 12), radius=46, fill=(0, 0, 0, 130))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(12)))
    g = np.linspace(0, 1, ph, dtype=np.float32)[:, None]
    col = (np.array([255, 216, 20], np.float32) * (1 - g) + np.array([255, 146, 0], np.float32) * g)[:, None, :].repeat(pw, 1)
    pl = Image.fromarray(np.dstack([col, np.full(col.shape[:2], 255, np.float32)]).astype(np.uint8), "RGBA")
    mk = Image.new("L", pl.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=46, fill=255)
    img.paste(pl, (m, m), mk)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((m, m, m + pw, m + ph), radius=46, outline=(255, 255, 255, 255), width=5)
    cx = img.width / 2
    fpx = 140
    while font(fpx).getlength(code) > pw - 80:
        fpx -= 4
    d.text((cx, m + 158), code, font=font(fpx), anchor="ms", fill=(255, 255, 255, 255), stroke_width=7,
           stroke_fill=(120, 45, 0, 255))
    draw_line(img, cx, m + 246, s2 + " 👇", font(48, F_XB), 48, (70, 30, 0, 255))
    return img


def promo_frames(dest: Path, proj: str, fps: int, rot: float, scale: float, cy: int) -> tuple[int, int]:
    """Кадры «выпрыгивания» плашки (0.6 → 1.08 → 1.0, в конце гаснет). → (x, y) слоя. Готовые — переиспользуются."""
    ok = dest / "ok.json"
    if ok.exists():
        return tuple(json.loads(ok.read_text(encoding="utf-8")))
    base = promo_plate(proj)
    if scale != 1.0:
        base = base.resize((round(base.width * scale), round(base.height * scale)), Image.LANCZOS)
    if rot:
        base = base.rotate(rot, resample=Image.BICUBIC, expand=True)
    n = round(PROMO_LEN * fps)
    big = (round(base.width * 1.1) // 2 * 2, round(base.height * 1.1) // 2 * 2)
    pop = [0.6, 0.85, 1.04, 1.08, 1.03, 1.0]
    tmp = dest.with_name(dest.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    tmp.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        k, a = 1.0, 1.0
        if i < len(pop):
            k = pop[i]
        elif i >= n - 4:
            j = i - (n - 4) + 1
            k, a = 1.0 - 0.04 * j, 1.0 - 0.25 * j
        fr = Image.new("RGBA", big, (0, 0, 0, 0))
        im = base.resize((max(2, round(base.width * k)), max(2, round(base.height * k))), Image.BILINEAR)
        if a < 1:
            im.putalpha(im.getchannel("A").point(lambda v: round(v * a)))
        fr.alpha_composite(im, ((big[0] - im.width) // 2, (big[1] - im.height) // 2))
        fr.save(tmp / f"p_{i:03d}.png", compress_level=1)
    x, y = (W - big[0]) // 2 // 2 * 2, (cy - big[1] // 2) // 2 * 2
    pw, ph = 760 * scale, 300 * scale
    box = (round(W / 2 - pw / 2), round(cy - ph / 2), round(W / 2 + pw / 2), round(cy + ph / 2))
    assert not check_box(W, H, box), ("промо вне зоны", check_box(W, H, box))
    (tmp / "ok.json").write_text(json.dumps([x, y]), encoding="utf-8")
    try:
        os.replace(tmp, dest)
    except OSError:                                        # соседний поток успел первым
        shutil.rmtree(tmp, ignore_errors=True)
    return tuple(json.loads(ok.read_text(encoding="utf-8")))


def jload(p: Path, default=None):
    """json, который может как раз переписываться соседним процессом — несколько попыток."""
    for i in range(20):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if not p.exists() and default is not None:
                return default
            time.sleep(0.3)
    raise RuntimeError(f"не читается {p}")


# ---------------- исходники ----------------
_PROBE: dict = {}


def src_info(key: str) -> tuple[int, int, float]:
    """(ширина, высота, к/с) исходника."""
    if key not in _PROBE:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(SRC[key])],
                             capture_output=True, text=True).stdout.strip().split(",")
        a, b = out[2].split("/")
        _PROBE[key] = (int(out[0]), int(out[1]), float(a) / float(b))
    return _PROBE[key]


def out_fps(key: str) -> int:
    """50 к/с (RAW #3, iPhone) → 25 ровно через кадр (без дёрганья 50→30); 30 к/с → 30."""
    return 25 if round(src_info(key)[2]) == 50 else 30


def snap(t: float, key: str) -> float:
    sf = src_info(key)[2]
    return (round(t * sf) - 0.25) / sf


# ---------------- субтитры ----------------
_WC: dict = {}
JUNK = re.compile(r"(субтитр|продолжение следует|dimatorzok|семкин|егорова|редактор)", re.I)


def words(key: str) -> list:
    if key not in _WC:
        p = WORDS[key]
        _WC[key] = natural_pace(jload(p, []) if p.exists() else [])
    return _WC[key]


def natural_pace(ws: list) -> list:
    """Тайминг фраз whisper: конец фразы часто тянется до начала следующей, и слова, разложенные по доле знаков,
    «размазаны» (2 слова на 6 с). Фраза восстанавливается по равномерной раскладке (зазор = 8 % длины слова), и если
    она длиннее живой речи (~0.075 с на знак + 0.25 с), слова сжимаются к её началу в темпе речи."""
    out, seg = [], []

    def flush():
        if not seg:
            return
        chars = sum(len(w[2]) + 1 for w in seg)
        nat = (0.075 * chars + 0.25) * 1.3
        span = seg[-1][1] - seg[0][0]
        if span > nat * 1.25:
            k = nat / max(span, 1e-6)
            t0 = seg[0][0]
            for w in seg:
                out.append([round(t0 + (w[0] - t0) * k, 3), round(t0 + (w[1] - t0) * k, 3), w[2]])
        else:
            out.extend(seg)
        seg.clear()
    for w in ws:
        if seg:
            pw = seg[-1]
            d = pw[1] - pw[0]
            if abs((w[0] - pw[1]) - d * 0.087) > 0.03 or w[0] < pw[1]:
                flush()
        seg.append(list(w))
    flush()
    return out


def clean_sub(s: str, fix: list) -> str:
    for a, b in fix:
        s = re.sub(a, b, s, flags=re.I)
    for a, b in MAT:
        s = re.sub(a, b, s, flags=re.I)
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[.…]+\s*", "", s)
    s = re.sub(r"\.\.\.$", "…", s)
    s = re.sub(r"[.,;:]+$", "", s)
    s = re.sub(r"(\d) (\d{3})", lambda m_: m_.group(1) + " " + m_.group(2), s)   # «4 500» — неразрывный пробел
    return s


def subs_for(m: dict, S: float, Dv: float) -> list[tuple[float, float, str]]:
    """Слова войса в [S, S+Dv] → куски 2–6 слов (пауза > 0.45 с, конец фразы, ≤ 34 знаков), строчными, мат — ***.
    Показ — с первого слова (не раньше голоса) до начала следующего куска / конца слова + 0.5 с."""
    def manual(lines):
        out_ = []
        for a_, b_, txt_ in lines:
            tk = txt_.split()
            tot = sum(len(w) + 1 for w in tk)
            x_ = a_
            for w in tk:
                d_ = (b_ - a_) * (len(w) + 1) / tot
                out_.append([x_, x_ + d_ * 0.95, w])
                x_ += d_
        return out_
    if m.get("lines"):                                     # фразы вручную (распознавание плохое): (t0, t1, текст)
        ws = []
        for a_, b_, txt_ in m["lines"]:
            tk = txt_.split()
            tot = sum(len(w) + 1 for w in tk)
            x_ = a_
            for w in tk:
                d_ = (b_ - a_) * (len(w) + 1) / tot
                ws.append([x_, x_ + d_ * 0.95, w])
                x_ += d_
        ws = [w for w in ws if S - 0.05 <= w[0] < S + Dv - 0.25]
    else:
        ws = [w for w in words(m["src"]) if S - 0.05 <= w[0] < S + Dv - 0.25 and not JUNK.search(w[2])]
    for d in m["drop"]:                                    # явные ошибки распознавания (интервалы исходника)
        ws = [w for w in ws if not (d[0] <= w[0] < d[1])]
    if m.get("extra"):                                     # реплика клиента, которую распознавание пропустило
        ws = sorted(ws + [w for w in manual(m["extra"]) if S - 0.05 <= w[0] < S + Dv - 0.25])
    chunks, cur = [], []
    for w in ws:
        newph = w[2][:1].isupper() and cur and cur[-1][2][-1:] not in ",-"
        if cur and (w[0] - cur[-1][1] > 0.45 or len(cur) >= 6 or len(" ".join(x[2] for x in cur + [w])) > 34
                    or (newph and len(cur) >= 1)):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= 2 and w[2][-1:] in ".?!…":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    out = []
    for i, c in enumerate(chunks):
        txt = clean_sub(" ".join(x[2] for x in c), m["fix"])
        if not txt or not re.search(r"\w", txt):
            continue
        a = max(0.0, c[0][0] - S)
        nb = chunks[i + 1][0][0] - S if i + 1 < len(chunks) else Dv
        b = min(max(c[-1][1] - S + 0.5, a + 0.7), nb, Dv)
        if b - a > 0.2:
            out.append((round(a, 3), round(b, 3), txt))
    return out


# ===== моменты (22.11): RAW #3 — оценки клиента telegra.ph (Эльшан), gta_video_1 — минутные отрезки ТЗ =====
# Только живые голоса; хук/кэпшн — по смыслу сцены. Не берём: трава/12 шагов, обезболивающее, драму про таблетки.
# Окна шире отрезка клиента на 3–5 с (разные старты = уникальность), удар [k0, k1] — по словам распознавания (q).
_M = [
    # --- 1738: смешная сцена + хук ---
    # (id, src, окно a–b, цитата-удар q, проект, ключи, вес, hy)
    ("f1_ueb", "f1", "03:08", "03:40", "уебок", "1738", ["psih", "zvuk"], 1.6, 0.64),
    ("f1_maski", "f1", "04:50", "05:28", "в больницу", "1738", ["hleb", "zvuk"], 1.3, 0.64),
    ("f3_tekstury", "f3", "01:14", "01:44", "текстурах", "1738", ["kopy", "potracheno", "hleb"], 1.3, 0.64),
    ("f3_perevod", "f3", "05:38", "06:12", "не то нажимаю", "1738", ["mozg", "potracheno"], 1.1, 0.64),
    ("f3_alisher", "f3", "07:16", "07:48", "бесплатно", "1738", ["taxi", "doverie", "taxi3"], 1.5, 0.64),
    ("f3_netprav", "f3", "09:02", "09:34", "права получать", "1738", ["poreshayu"], 1.5, 0.64),
    ("f4_4500", "f4", "00:50", "01:16", "ничего не сделали", "1738", ["money"], 1.6, 0.64),
    ("f4_ugonshik", "f4", "05:44", "06:10", "по-братски", "1738", ["taxi"], 1.2, 0.64),
    ("f4_podratsya", "f4", "10:46", "11:06", "подраться", "1738", ["batya"], 1.1, 0.64),
    ("f5_blok", "f5", "06:00", "06:28", "как я сейчас вожу", "1738", ["avito", "ment", "prava_den"], 1.5, 0.64),
    ("f5_ekzamen", "f5", "09:02", "09:34", "надо было купить", "1738", ["ment", "avito"], 1.3, 0.64),
    ("f5_sdal", "f5", "10:10", "11:04", "а где я", "1738", ["prava_den", "potracheno"], 1.3, 0.64),
    ("f6_habib", "f6", "02:05", "02:42", "со спины", "1738", ["batya"], 1.6, 0.64),
    ("f6_mest", "f6", "04:06", "04:40", "мест нет", "1738", ["taxi3", "chat"], 1.5, 0.64),
    ("g_slesh", "g1", "07:58", "08:26", "какая палочка", "1738", ["mozg", "potracheno", "drug", "chat"], 1.4, 0.58),
    ("g_prav", "g1", "08:58", "09:24", "водительских прав", "1738", ["poreshayu"], 1.2, 0.58),
    ("g_stolen", "g1", "09:27", "09:48", "кореш", "1738", ["poreshayu"], 1.0, 0.58),
    ("g_look", "g1", "49:57", "50:16", "браток", "1738", ["taxi", "poreshayu"], 1.0, 0.58),
    ("g_avtoshkola", "g1", "16:34", "17:04", "давай сразу", "1738", ["avito", "ment"], 1.3, 0.58),
    ("g_ogurcy", "g1", "32:28", "33:02", "в туалет", "1738", ["zumer", "rabota", "drug"], 1.5, 0.58),
    ("g_posidet", "g1", "33:28", "34:02", "посидеть с тобой", "1738", ["rabota", "drug", "zumer", "doverie"], 1.5, 0.58),
    ("g_cirk", "g1", "53:58", "54:32", "цирк", "1738", ["chat", "pov_chat", "kopy"], 1.2, 0.58),
    ("g_draka", "g1", "54:30", "55:00", "подраться", "1738", ["batya", "kopy", "pov_chat", "chat"], 1.3, 0.58),
    ("g_zakryli", "g1", "55:48", "56:12", "закрыли", "1738", ["kopy"], 1.3, 0.58),
    # --- 1739: «день N» + счётчик денег ---
    ("f1_dorogo", "f1", "00:50", "01:16", "совесть", "1739", ["dorogo"], 1.5, 0.64),
    ("f1_cvety", "f1", "01:14", "01:38", "могилку", "1739", ["svoboda"], 1.2, 0.64),
    ("f3_bochka", "f3", "04:02", "04:28", "угонять", "1739", ["kupit"], 1.6, 0.64),
    ("f3_drift", "f3", "10:26", "10:48", "надо платить", "1739", ["dorogo"], 1.0, 0.64),
    ("f3_babki", "f3", "11:28", "11:56", "бабки", "1739", ["temki"], 1.2, 0.64),
    ("f3_biznes", "f3", "12:10", "12:40", "столяр", "1739", ["bezrab", "nish"], 1.3, 0.64),
    ("f4_motden", "f4", "06:10", "06:38", "не могу на нём", "1739", ["benz", "kupit"], 1.5, 0.64),
    ("f4_trek", "f4", "10:08", "10:44", "ага, щас", "1739", ["dorogo"], 1.2, 0.64),
    ("f5_avtoshkola", "f5", "00:00", "00:27", "автошкола", "1739", ["shagi"], 1.0, 0.64),
    ("f5_babushka", "f5", "03:46", "04:18", "бабушкой", "1739", ["nish"], 1.4, 0.64),
    ("f5_srat", "f5", "05:02", "05:24", "далеко не уедем", "1739", ["nish"], 1.2, 0.64),
    ("f6_beg", "f6", "05:34", "06:12", "балабанова", "1739", ["shagi", "svoboda", "ustal"], 1.2, 0.64),
    ("f6_dm", "f6", "13:48", "14:26", "за что", "1739", ["svoboda"], 1.2, 0.64),
    ("f6_klub", "f6", "12:44", "13:20", "носков", "1739", ["vozduh", "zepka"], 1.2, 0.64),
    ("g_kuplyu", "g1", "06:25", "07:00", "тупишь", "1739", ["vybesit5"], 1.4, 0.58),
    ("g_stena", "g1", "21:58", "22:30", "в твою стену", "1739", ["vybesit8", "svoboda"], 1.3, 0.58),
    ("g_vedesh", "g1", "44:10", "44:32", "ты ведешь", "1739", ["vybesit8", "vybesit5", "ustal"], 1.3, 0.58),
    ("g_25k", "g1", "17:58", "18:30", "25 тысяч", "1739", ["temki", "zpzp", "kupit"], 1.2, 0.58),
    ("g_4500", "g1", "29:28", "29:56", "4 500", "1739", ["dorogo"], 1.0, 0.58),
    ("g_hatu", "g1", "33:58", "34:24", "хату", "1739", ["zpzp", "zepka", "bezrab", "ustal"], 1.2, 0.58),
    ("g_lv", "g1", "45:28", "46:00", "виттон", "1739", ["kupit", "temki"], 1.0, 0.58),
]


def _norm(s: str) -> str:
    return re.sub(r"[^\wё ]", "", s.lower().replace("ё", "е"))


def find_quote(src: str, a: float, b: float, q: str):
    """Цитата-удар в словах окна → (начало первого слова, конец последнего) или None."""
    ws = [w for w in words(src) if a <= w[0] < b]
    qn = _norm(q).split()
    nw = [_norm(w[2]) for w in ws]
    for i in range(len(ws)):
        j, k = i, 0
        while j < len(ws) and k < len(qn) and (qn[k] in nw[j] or nw[j] in qn[k] and len(nw[j]) > 2):
            j += 1
            k += 1
        if k == len(qn):
            return ws[i][0], ws[j - 1][1]
    return None


def load_moments() -> None:
    for mid, src, sa, sb, q, proj, keys, wgt, hy in _M:
        a, b = mmss(sa), mmss(sb)
        hit = find_quote(src, a, b, q) if WORDS[src].exists() else None
        if hit:
            k0, k1 = hit[0], hit[1] + 1.0
        else:
            k0, k1 = b - 6.0, b - 3.0
        mom(mid, src, a, b, k0, min(k1, b - 0.3), proj, keys, hy=hy, note=q)
        MOMENTS[mid]["w"] = wgt
        MOMENTS[mid]["qhit"] = bool(hit)
    for fx in (FIX, FIX2):
        for mid, d in fx.items():
            if mid in MOMENTS:
                MOMENTS[mid].update(d)


FIX: dict = {        # правки после просмотра распознавания (22.11, по цитатам клиента telegra.ph)
    "f1_ueb": dict(k0=200.8, k1=204.0, fix=[(r"я тебя взял", "б***, да")]),
    "f1_maski": dict(k0=323.8, k1=326.4, lines=[(309.0, 310.6, "Лох, лох!"), (312.5, 316.2, "Добей его, добей его, бей, бей!"),
                            (317.0, 318.2, "Ой, е***!"), (324.2, 326.2, "Всё, в больницу")]),
    "f3_tekstury": dict(fix=[(r"^ламбратан", "лан, братан")]),
    "f3_alisher": dict(k0=450.0, k1=455.5, a=445.0, b=467.0, fix=[(r"алиссер", "алишер")]),
    "f3_sbila": dict(a=764.0, b=795.0, k0=775.5, k1=779.5, pz=781.5, dur=(16.0, 17.6), fix=[(r"^работа блин, а я так ты", "я")]),
    "f1_dorogo": dict(b=80.0, drop=[(65.3, 71.6)], fix=[(r"почему что такое", "почему всё такое")],
                      money=(7000, 2000, "вход"), ev=60.5),
    "f1_cvety": dict(money=(12000, 11000, "цветы")),
    "f3_bochka": dict(k0=256.0, k1=261.0, fix=[(r"4 секунды стоит", "400 тысяч стоит"), (r"а угадать можно тут", "а угонять тут можно")]),
    "f3_drift": dict(drop=[(645.0, 648.5)], fix=[(r"^ну 283 ", ""), (r"что дрифтовать", "чтобы дрифтовать")]),
    "f3_babki": dict(drop=[(706.5, 717.0)]),
    "f3_biznes": dict(drop=[(732.0, 734.9)], keys=["nish", "bezrab", "vozduh", "zepka"], money=(80, 80, None),
                      fix=[(r"80, клятся", "80"), (r"личная работа", "отличная работа"), (r"спавнить", "заспавнить")]),
    "f3_smert": dict(a=806.0, fix=[(r"сдать направо", "сдать на права"), (r"алиссор", "алишер")]),
    "f4_4500": dict(a=54.0, k0=63.1, k1=71.2, pz=60.4, dur=(13.6, 15.4), lines=[(56.7, 60.0, "Нихера себе! 4 500? Вы о***?"),
                                                     (63.2, 66.5, "А за что 4 500 сняли?"),
                                                     (68.2, 71.0, "Вы же мне ничего не сделали!")]),
    "f4_ugonshik": dict(drop=[(343.0, 349.5)], fix=[(r"отведите", "отвезите")]),
    "f4_podratsya": dict(drop=[(663.5, 667.0)]),
    "f4_motden": dict(drop=[(380.0, 383.4)], money=(6500, 0, "мотик"), ev=383.6),
    "f4_trek": dict(drop=[(617.5, 622.5), (626.0, 645.0)], money=(7000, 2000, "трек"), ev=635.2, k0=635.0, k1=640.0,
                    fix=[(r"паштехника", "паши техника"), (r"пустою", "пусто")],
                    extra=[(635.0, 639.0, "Пять тысяч рублей за трек. Ага, щас")]),
    "f5_sbila": dict(k0=200.0, k1=206.2, dur=(12.6, 15.0), drop=[(187.5, 189.0), (193.8, 196.5)]),
    "f5_blok": dict(drop=[(359.0, 376.0)], fix=[(r"не видит", "не видят"), (r"ахуй", "а***")]),
    "f5_ekzamen": dict(k0=559.5, k1=564.5, extra=[(562.2, 564.2, "что надо было купить")], drop=[(567.5, 575.0)]),
    "f5_sdal": dict(a=626.0, b=650.0, lines=[(636.5, 639.0, "А я сдал или не сдал?"), (640.0, 641.2, "А где я?")],
                    k0=636.5, k1=642.0),
    "f5_babushka": dict(fix=[(r"гоняет внуку", "гоняет к внуку")]),
    "f5_srat": dict(fix=[(r"он выглядит он выглядит", "он выглядит"), (r"как будто как будто", "как будто")]),
    "f5_avtoshkola": dict(k0=7.4, k1=10.5),
    "f6_habib": dict(k0=150.5, k1=156.5, a=136.0, b=162.0, dur=(10.0, 15.5), lines=[(142.0, 144.0, "Давай, давай!"),
                                              (147.0, 150.5, "Так, так, я прям как Хабиб Нурмагомедов"),
                                              (151.0, 153.0, "Какой ты на*** Хабиб?"),
                                              (153.5, 156.0, "Тоже со спины люблю нападать")], ),
    "f6_mest": dict(k0=260.0, k1=265.5, a=248.0, drop=[(245.0, 250.5)]),
    "f6_dm": dict(fix=[(r"за кто", "кто")], k0=857.5, k1=861.5),
    "f6_klub": dict(drop=[(793.5, 801.0)], fix=[(r"редбула", "редбулл")]),
    "f6_beg": dict(k0=341.0, k1=346.0),
    "g_zakryli": dict(k0=3365.0, k1=3368.0, lines=[
        (3351.8, 3354.2, "Я от этих ментов уже в шоке просто"), (3354.4, 3355.6, "А где мой друг?"),
        (3356.6, 3357.5, "Опачки,"), (3357.7, 3359.3, "походу его приняли"),
        (3359.7, 3362.6, "Присаживаемся, присаживаемся,"), (3362.8, 3364.6, "ребятки, присаживаемся"),
        (3365.2, 3366.2, "Меня закрыли, братан!"), (3366.4, 3367.2, "Да ладно!"), (3367.5, 3369.6, "Братик, меня закрыли!")]),
    "g_cirk": dict(k0=3258.6, k1=3263.5, lines=[
        (3253.1, 3254.2, "Это у вас полиция?"), (3255.0, 3256.4, "Тут серьёзные дяди, конечно"),
        (3256.8, 3258.4, "Давайте, до свидания"), (3258.6, 3259.7, "Ёлки-палки,"), (3260.0, 3261.2, "это цирк,"),
        (3262.2, 3263.2, "это цирк"), (3264.9, 3266.6, "Так, куда дальше пойдём?"),
        (3267.4, 3269.5, "А давай проникнем куда-нибудь…")]),
    "g_draka": dict(k0=3285.2, k1=3289.0, lines=[
        (3275.2, 3276.1, "Я хочу подраться"), (3276.5, 3277.2, "Я захожу"), (3278.2, 3280.0, "Разрешите обратиться"),
        (3280.9, 3282.8, "Разрешите обратиться, товарищ"), (3285.2, 3286.3, "Слышь, ты что, глухой?"),
        (3286.4, 3287.4, "К тебе обращаемся"), (3287.9, 3288.8, "Подойди сюда"),
        (3289.0, 3289.6, "Сейчас мы разберёмся"), (3291.6, 3292.6, "Он убегает!"), (3294.9, 3295.8, "Давай-давай"),
        (3296.2, 3297.3, "Давай-ка поговорим"), (3297.6, 3298.9, "Иди сюда, говори")]),
    "g_look": dict(k0=3008.1, k1=3011.0, lines=[
        (2998.4, 3000.2, "Она закрыта, ты её открой"), (3000.4, 3003.1, "Открыть транспортное средство"),
        (3003.5, 3004.0, "Всё"), (3005.2, 3006.8, "Ну ты, конечно же, сел"),
        (3008.1, 3010.3, "Слышь, алё, ты не перепутал, браток?"), (3011.5, 3013.2, "Давай-ка, давай-ка")]),
    "g_stolen": dict(k0=571.0, k1=586.0, lines=[
        (569.4, 570.4, "Ты не можешь продать эту тачку"), (571.1, 572.0, "Он в неё сел!"), (573.3, 573.8, "Вот"),
        (576.8, 577.9, "ты допрыгался,"), (579.4, 580.1, "дружок"), (582.1, 583.6, "Тебе кореш тачку купил,"),
        (583.8, 584.9, "а ты её просто…"), (585.0, 585.6, "ВААА!")]),
    "g_slesh": dict(fix=[(r"соберись", "доберись")], k0=489.0, k1=499.5),
    "g_prav": dict(drop=[(537.0, 540.3), (559.5, 563.0)], k0=554.0, k1=558.0),
    "g_avtoshkola": dict(a=995.3, drop=[(993.0, 995.3)], k0=1004.0, k1=1008.5),
    "g_ogurcy": dict(k0=1972.0, k1=1976.0, drop=[(1977.5, 1983.0)], fix=[(r"бурзовой", "грузовой"), (r"брот", "брат")], ),
    "g_posidet": dict(k0=2029.6, k1=2033.0, fix=[(r"свэкбой", "свэг бой"), (r"посетить", "посидеть")], ),
    "g_kuplyu": dict(a=390.0, b=420.0, k0=398.3, k1=402.0, lines=[
        (394.9, 397.6, "Давай я тебе куплю машину, дай я тебе куплю машину"), (397.8, 398.3, "Давай, давай"),
        (398.3, 401.6, "Я не могу смотреть, как ты тупишь, б***"),
        (402.3, 407.8, "Смотри, ты заходишь, транспорт, премиум, дай я тебе куплю тачку"),
        (410.8, 413.5, "Сейчас у нас Артём будет ездить"), (415.2, 417.0, "Вот он такой будет")]),
    "g_stena": dict(k0=1338.0, k1=1342.5, lines=[
        (1322.0, 1324.5, "Еду как хочу!"), (1328.3, 1329.8, "У меня права!"),
        (1332.5, 1335.5, "У меня штраф 145 рублей!"), (1338.0, 1340.0, "Брат, я врезался в твою стену!"),
        (1340.5, 1341.8, "Ты где? Ты за мной?"), (1342.0, 1343.5, "Я не знаю, брат!"),
        (1344.0, 1346.0, "Мы потерялись, я на эстакаде какой-то!"), (1346.2, 1347.6, "Едь просто жёстко!")]),
    "g_vedesh": dict(k0=2665.5, k1=2669.5, a=2645.0, drop=[(2640.0, 2657.9)], ),
    "g_25k": dict(k0=1084.0, k1=1088.5, drop=[(1099.5, 1100.75)], fix=[(r"забрать награда", "забрать награду"), (r"смега", "свэг")],
                  money=(5000, 30000, "награда"), ev=1084.0, ),
    "g_4500": dict(money=(9000, 4500, "больница"), ev=1786.0, k0=1786.0, k1=1792.0),
    "g_hatu": dict(k0=2056.8, k1=2059.5, lines=[
        (2043.5, 2045.6, "Всё, работа идёт, бабки, бро"), (2046.5, 2048.9, "Свэг Бой едет со мной, отдыхаем"),
        (2049.5, 2052.8, "Ё, бро, давай, если чё, я там огурцы разгружу по пути, как надо"),
        (2052.9, 2053.9, "Давай, давай, окей"), (2054.0, 2057.3, "Аккуратнее, братан, везём товары, у нас денег мало,"),
        (2057.4, 2059.0, "надо хату оплачивать")], fix=[(r"твэгбой", "свэг бой")], ),
    "g_lv": dict(k0=2751.5, k1=2755.0, lines=[(2734.0, 2739.5, "Да, у нас куча бабла, можем делать любые машины"),
                                            (2740.5, 2743.0, "Да, отлично"), (2746.0, 2748.0, "Наклейка…"),
                                            (2752.0, 2754.0, "Это Луи Виттон")]),
    "f3_netprav": dict(k0=562.9, k1=566.5),
    "f3_perevod": dict(k0=361.0, k1=364.0),
}

# 22.11 ~21:35 (координатор: старт сразу с реплики, тишина ≤ 1.5 с) — допуски окна у моментов с неточным таймингом фраз
FIX2: dict = {
    "f1_maski": dict(gate=dict(gap=3.0), k0=312.5, k1=318.2, pz=319.0, dur=(14.0, 18.5)),
    "f3_bochka": dict(b=270.0, dur=(15.2, 19.5)),
    "f3_babki": dict(gate=dict(gap=2.2)),
    "g_lv": dict(gate=dict(gap=2.2)),
    "f6_klub": dict(gate=dict(tail=2.2)),
    "f5_srat": dict(gate=dict(gap=2.2, tail=2.0)),
}

# ---------------- план ролика ----------------
def speech(m: dict) -> list[tuple[float, float]]:
    """Где в окне момента звучит речь: слова распознавания (вкл. выброшенные из субтитров — голос там есть) +
    ручные реплики. → слитые интервалы (зазор < 0.35 с склеивается)."""
    if "_sp" in m:
        return m["_sp"]
    iv = [(w[0], w[1]) for w in words(m["src"]) if m["a"] - 1 <= w[0] <= m["b"] + 1 and not JUNK.search(w[2])]
    for key in ("lines", "extra"):
        iv += [(a_, b_) for a_, b_, _ in m.get(key) or []]
    iv.sort()
    out: list = []
    for a_, b_ in iv:
        if out and a_ - out[-1][1] < 0.35:
            out[-1] = (out[-1][0], max(out[-1][1], b_))
        else:
            out.append((a_, b_))
    m["_sp"] = out
    return out


def window_score(m: dict, S: float, Dv: float, P0: float) -> tuple[float, dict]:
    """Штраф окна (меньше — лучше) по ТЗ и замечаниям координатора 22.11:
    старт за 0.2–0.5 с до первой фразы (≤ 0.5 с тишины в начале), тишина внутри ≤ 1.5 с, хвост после последней
    реплики ≤ 1.2 с, промо не на ударе и после первого смешного момента, ближе к середине."""
    E = S + Dv
    sp = [(max(a_, S), min(b_, E)) for a_, b_ in speech(m) if b_ > S and a_ < E]
    if not sp:
        return 1e9, {}
    lead = sp[0][0] - S
    tail = E - sp[-1][1]
    gaps = [sp[k + 1][0] - sp[k][1] for k in range(len(sp) - 1)]
    mg = max(gaps) if gaps else 0.0
    ov = max(0.0, min(P0 + PROMO_LEN, m["k1"] - S + 0.3) - max(P0, m["k0"] - S - 0.3))
    before = 1.0 if P0 + 0.3 < m["k1"] - S else 0.0
    sc = (ov * 10 + max(0.0, mg - 1.5) * 4 + max(0.0, lead - 0.5) * 6 + max(0.0, 0.15 - lead) * 6
          + max(0.0, tail - 1.2) * 2 + before * 1.5 + abs(P0 + PROMO_LEN / 2 - Dv / 2) * 0.25)
    return sc, dict(lead=round(lead, 2), gap=round(mg, 2), tail=round(tail, 2), ov=round(ov, 2), before=before)


def phrase_starts(m: dict) -> list[float]:
    """Начала фраз: слово после паузы ≥ 0.25 с, после конца предложения или с заглавной (новая фраза whisper)."""
    ws = sorted([w for w in words(m["src"]) if m["a"] <= w[0] <= m["b"] and not JUNK.search(w[2])])
    ws += [[a_, b_, t_] for a_, b_, t_ in (m.get("lines") or []) + (m.get("extra") or [])]
    ws.sort()
    out = []
    for k, w in enumerate(ws):
        if k == 0 or w[0] - ws[k - 1][1] >= 0.25 or ws[k - 1][2][-1:] in ".?!…" or w[2][:1].isupper():
            out.append(w[0])
    return out


def choose_window(m: dict, proj: str, rng: random.Random) -> tuple[float, float, float]:
    """(S, Dv, P0): начало в исходнике, длина ролика, начало промо (в секундах ролика).
    Старт — за 0.2–0.5 с до начала фразы, конец — через 0.3–0.9 с после реплики; удар [k0, k1] целиком в ролике;
    тишина внутри ≤ 1.5 с; промо в 35–65 % длины, после удара и не на нём (ТЗ + координатор 22.11 + HUMOR п.9/15/16)."""
    lo_d, hi_d = m.get("dur") or PROJ[proj]["dur"]
    fps = out_fps(m["src"])
    sp = speech(m)
    ends = [b_ for a_, b_ in sp]
    starts = [t for t in phrase_starts(m) if m["a"] + 0.5 <= t <= m["k0"] + 0.05] or [m["k0"]]
    best = None
    for _ in range(600):
        S = rng.choice(starts) - rng.uniform(0.2, 0.5)
        es = [e + rng.uniform(0.3, 0.9) for e in ends if lo_d <= e + 0.6 - S <= hi_d and e >= m["k1"] - 0.4]
        E = rng.choice(es) if es and rng.random() < 0.85 else S + rng.uniform(lo_d, hi_d)
        E = min(E, m["b"])
        Dv = E - S
        if Dv < lo_d - 1e-6 or Dv > hi_d + 1.0 or E < m["k1"] + 0.5:
            continue
        Dv = round(Dv * fps) / fps
        if m.get("pz") is not None:
            P0 = min(max(m["pz"] - S, 0.30 * Dv), 0.70 * Dv)
        elif rng.random() < 0.75:
            P0 = rng.uniform(max(0.35 * Dv, m["k1"] - S + 0.1), max(0.65 * Dv, m["k1"] - S + 0.2))
        else:
            P0 = rng.uniform(0.35, 0.65) * Dv
        P0 = max(0.25 * Dv, min(P0, Dv - PROMO_LEN - 0.4))
        sc, info = window_score(m, S, Dv, P0)
        sc += rng.random() * 0.15
        if best is None or sc < best[0]:
            best = (sc, S, Dv, P0, info)
    if best is None:                                   # окно короче минимума — берём всё окно
        S, Dv = m["a"], round((m["b"] - m["a"]) * fps) / fps
        best = (99.0, S, Dv, 0.45 * Dv, {})
    _, S, Dv, P0, info = best
    return snap(S, m["src"]), Dv, round(P0 * fps) / fps


GATE = dict(lead=0.6, gap=2.5, tail=2.5, ov=0.2)


def gate_ok(info: dict, m: dict | None = None) -> bool:
    g = dict(GATE)
    if m and m.get("proj") == "1739":                     # 1739 по ТЗ ≥ 15 с: хвост геймплея со счётчиком до 4.5 с
        g["tail"] = 4.5
    g.update((m or {}).get("gate") or {})                 # свой допуск у момента (тайминг фраз ± 0.5 с)
    return bool(info) and all(info[k] <= v for k, v in g.items())


def pick_window(m: dict, proj: str, seed: int, tries: int = 12):
    """Окно ролика, прошедшее правила (GATE); не вышло за tries — лучшее по штрафу."""
    best = None
    for t in range(tries):
        S, Dv, P0 = choose_window(m, proj, random.Random(seed * 7 + t * 1009))
        sc, info = window_score(m, S, Dv, P0)
        if gate_ok(info, m):
            return S, Dv, P0, info
        if best is None or sc < best[0]:
            best = (sc, S, Dv, P0, info)
    return best[1], best[2], best[3], best[4]


def good_window(m: dict, proj: str) -> bool:
    """В партию — только моменты, где окно по правилам находится почти всегда (≥ 5 из 6 сидов)."""
    ok = sum(gate_ok(pick_window(m, proj, 1000 + k, tries=6)[3], m) for k in range(6))
    return ok >= 5


def money_plan(m: dict, cap: str, S: float, Dv: float) -> dict:
    v0, v1, lab = m.get("money") or CAPS[cap][1]
    if v0 == v1:
        return dict(v0=v0, v1=v1, t=None, chip=None, plus=True)
    t = (m["ev"] - S) if m.get("ev") is not None and 1.0 < m["ev"] - S < Dv - 2 else 1.6
    d = v1 - v0
    txt = ("+" if d > 0 else "−") + fmt_money(abs(d)) + (f" {lab}" if lab else "")
    return dict(v0=v0, v1=v1, t=round(t, 3), chip=txt, plus=d > 0)


# ---------------- громкость без loudnorm (22.11: loudnorm = 11 с процессора на ролик при занятом ПК) ----------------
_MG: dict = {}
_MG_LOCK = threading.Lock()


def gated_rms_db(path: Path, ss: float | None = None, t: float | None = None) -> float:
    """Громкость кусков с речью/звуком: RMS по 100 мс, только куски громче −50 дБ, среднее по энергии."""
    args = ["ffmpeg", "-v", "error"] + (["-ss", f"{ss:.3f}"] if ss is not None else []) +            (["-t", f"{t:.3f}"] if t is not None else []) + ["-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
                                                             "-f", "f32le", "-"]
    a = np.frombuffer(subprocess.run(args, capture_output=True).stdout, np.float32)
    if len(a) < 1600:
        return -30.0
    fr = a[: len(a) // 1600 * 1600].reshape(-1, 1600)
    e = (fr ** 2).mean(1)
    db = 10 * np.log10(e + 1e-12)
    keep = e[db > -50]
    if len(keep) == 0:
        return -50.0
    return float(10 * np.log10(keep.mean() + 1e-12))


def game_gain(v: dict) -> float:
    """Усиление звука игры/голосов до ~ −17 дБ RMS (≈ −15 LUFS), не больше +15 / −10 дБ."""
    g = -17.0 - gated_rms_db(SRC[v["src"]], v["S"], v["N"] / v["fps"])
    return round(min(15.0, max(-10.0, g)), 2)


def music_gain(track: str, target: float) -> float:
    with _MG_LOCK:
        if track not in _MG:
            _MG[track] = gated_rms_db(MUSIC / track)
    return round(target - _MG[track], 2)


# ---------------- мягкая светотень (память feedback-batch-uniqueness: «signed soft shading» 17 % → 0 % совпадений) ----
def shade_field(seed: int) -> np.ndarray:
    """Плавное поле света/тени ролика (−A…+A, A 0.07–0.12), 1080×1920: 3–4 размытых пятна случайного знака."""
    rng = np.random.default_rng(seed)
    gy, gx = np.mgrid[0:48, 0:27].astype(np.float32)
    f = np.zeros((48, 27), np.float32)
    strong = os.environ.get("MR_SHADE") == "2"            # 23:50: ёмкость 1738 на исходе — узор плотнее и сильнее
    for _ in range(rng.integers(5, 8) if strong else rng.integers(3, 5)):
        cx, cy = rng.uniform(-3, 30), rng.uniform(-4, 52)
        sx, sy = (rng.uniform(3.5, 8), rng.uniform(5, 13)) if strong else (rng.uniform(5, 12), rng.uniform(8, 20))
        f += rng.choice([-1.0, 1.0]) * np.exp(-((gx - cx) ** 2 / (2 * sx * sx) + (gy - cy) ** 2 / (2 * sy * sy)))
    f /= max(1e-6, float(np.abs(f).max()))
    f *= rng.uniform(0.10, 0.15) if strong else rng.uniform(0.07, 0.12)
    return np.asarray(Image.fromarray(f, "F").resize((W, H), Image.BICUBIC), np.float32)


def shade_img(seed: int) -> Image.Image:
    f = shade_field(seed)
    a = np.clip(np.abs(f) * 255, 0, 255).astype(np.uint8)
    rgb = np.where(f[..., None] > 0, 255, 0).astype(np.uint8).repeat(3, axis=2)
    return Image.fromarray(np.dstack([rgb, a]), "RGBA")


def shade_strip(seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Поле на полосе сверки 64×40: эталон' = эталон·a + c (смесь с белым/чёрным)."""
    f = shade_field(seed)[SY0:SY1]
    fs = np.asarray(Image.fromarray(f, "F").resize((GW_, GH_), Image.BOX), np.float32)
    return 1.0 - np.abs(fs), 255.0 * np.maximum(fs, 0)


# ---------------- сборка ----------------
def layers(v: dict, work: Path) -> tuple[list, list]:
    """PNG-слои ролика → (входы ffmpeg, наложения [(вход, x, y, t0, t1 | None)]). Всё в безопасной рамке."""
    work.mkdir(parents=True, exist_ok=True)
    ins, ovs = [], []

    def add(img: Image.Image, box, name: str, t0=None, t1=None):
        assert not check_box(W, H, box), (name, check_box(W, H, box))
        bb = img.getbbox()
        x, y = bb[0] // 2 * 2, bb[1] // 2 * 2
        p = work / f"{name}.png"
        img.crop((x, y, bb[2], bb[3])).save(p, compress_level=1)
        ins.append(p)
        ovs.append((len(ins) - 1, x, y, t0, t1))

    if v.get("shade") is not None:                     # светотень — под всеми надписями
        p_ = work / "shade.png"
        shade_img(v["shade"]).save(p_, compress_level=1)
        ins.append(p_)
        ovs.append((len(ins) - 1, 0, 0, None, None))
    ty = v["ty"]
    if v["proj"] == "1738":
        img, box = plate(HOOKS[v["key"]], ty)
        add(img, box, "hook")
    else:
        img, box = plate(CAPS[v["key"]][0], ty)
        add(img, box, "cap")
        mp = v["money"]
        cy = box[3] + 14
        intro = 0.8                                        # счётчик «набегает» с нуля в начале ролика (стиль игры)
        for k in range(1, 7):
            im, bx = money_pill(round(mp["v0"] * k / 7 / 10) * 10, cy)
            add(im, bx, f"mi{k}", (k - 1) * intro / 6, k * intro / 6)
        if mp["t"] is None:
            im, bx = money_pill(mp["v0"], cy)
            add(im, bx, "m0", intro, None)
        else:
            t = mp["t"]
            im, bx = money_pill(mp["v0"], cy)
            add(im, bx, "m0", intro, t)
            steps = 6
            for k in range(1, steps):                       # счёт крутится 0.5 с
                val = round(mp["v0"] + (mp["v1"] - mp["v0"]) * k / steps)
                im, bx = money_pill(val, cy)
                add(im, bx, f"m{k}", t + (k - 1) * 0.5 / (steps - 1), t + k * 0.5 / (steps - 1))
            im, bx = money_pill(mp["v1"], cy)
            add(im, bx, "m9", t + 0.5, None)
            im, bx = chip(mp["chip"], mp["plus"], bx[3] + 10)
            add(im, bx, "chip", t, t + 1.8)
    for i, (a, b, txt) in enumerate(v["subs"]):
        im, bx = sub_img(txt, v["sub_y"], v["sub_px"])
        add(im, bx, f"s{i:02d}", a, b)
    return ins, ovs


def render(v: dict, dest: Path, work: Path, pdir: Path) -> None:
    fps, N = v["fps"], v["N"]
    Dv = N / fps
    x, y, cw, ch = v["crop"]
    ins, ovs = layers(v, work)
    pxy = promo_frames(pdir, v["proj"], fps, *v["promo"])
    P0 = v["P0"]
    fc = (f"[0:v]fps={fps},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
          f"drawbox=x=0:y=0:w={W}:h={H}:color=black@0.30:t=fill:"
          f"enable='between(t,{P0:.3f},{P0 + PROMO_LEN - 0.02:.3f})'[b0];")
    last = "b0"
    for j, (k, ox, oy, t0, t1) in enumerate(ovs):
        en = ""
        if t0 is not None:
            hi = Dv if t1 is None else t1
            en = f":enable='between(t,{t0:.3f},{hi - 0.001:.3f})'"
        fc += f"[{last}][{k + 1}:v]overlay={ox}:{oy}{en}[o{j}];"
        last = f"o{j}"
    pi = len(ins) + 1
    fc += f"[{pi}:v]setpts=PTS-STARTPTS+{P0:.3f}/TB[pr];[{last}][pr]overlay={pxy[0]}:{pxy[1]}:eof_action=pass[v];"
    mi = pi + 1

    def ms(t_: float) -> int:
        return max(0, round(t_ * 1000))
    gg = game_gain(v)
    mg = music_gain(v["track"], v["mus_lufs"] - 3.0)
    fc += (f"[0:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{Dv:.3f},asetpts=PTS-STARTPTS,"
           f"volume={gg}dB,alimiter=limit=0.9:attack=5:release=60,asplit[gn][gk];"
           f"[{mi}:a]aresample=48000,volume={mg}dB,"
           f"equalizer=f=1700:t=q:w=1.1:g=-7,equalizer=f=450:t=q:w=1.2:g=-3,bass=g=2.5:f=110,treble=g=2:f=7500,"
           f"atrim=0:{Dv:.3f},afade=t=in:d=0.25,afade=t=out:st={Dv - 0.6:.3f}:d=0.6[mu0];"
           f"[mu0][gk]sidechaincompress=threshold=0.08:ratio=2.5:attack=15:release=250[mu];"
           f"[{mi + 1}:a]atrim=0:0.9,adelay={ms(P0 - 0.22)}|{ms(P0 - 0.22)},volume=0.42[wh];"
           f"[{mi + 2}:a]atrim=0:0.5,adelay={ms(P0)}|{ms(P0)},volume=0.55[pp];"
           f"[gn][mu][wh][pp]amix=inputs=4:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]")
    fcf = work / "fc.txt"
    fcf.write_text(fc, encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{Dv + 0.4:.3f}",
           *G.gpu_input(SRC[v["src"]], crop=(x, y, cw, ch), resize=(W, H))]
    for p in ins:
        cmd += ["-i", str(p)]
    cmd += ["-framerate", str(fps), "-i", str(pdir / "p_%03d.png"),
            "-ss", f"{v['m_ss']:.2f}", "-t", f"{Dv + 1:.2f}", "-i", str(MUSIC / v["track"]),
            "-i", str(WHOOSH[v["wi"]]), "-i", str(POP[v["wi"]]),
            "-filter_complex_script", str(fcf), "-map", "[v]", "-map", "[a]", "-t", f"{Dv:.4f}", "-r", str(fps),
            *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError("ffmpeg: " + r.stderr[-600:])


# ---------------- проверки (одна распаковка готового ролика) ----------------
SY0, SY1 = STRIP
GW_, GH_ = 64, 40


def decode_checks(path: Path, keep: Path):
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    sc = f"crop=iw:{SY1 - SY0}:0:{SY0}"
    with DEC_SEM:                                          # видеодекодер (≤ 2 на сборщик): процессор занят соседями
        _dc_run(path, g, r, h)
    return (np.fromfile(g, np.uint8).reshape(-1, GH_, GW_).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def _dc_run(path: Path, g: Path, r: Path, h: Path) -> None:
    sc = f"crop=iw:{SY1 - SY0}:0:{SY0}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]{sc},scale={GW_}:{GH_}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]{sc},scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)


def ref_strip(v: dict) -> np.ndarray:
    """Эталон сверки: те же кадры исходника (тот же кроп), полоса STRIP 64×40 серым."""
    fps, N = v["fps"], v["N"]
    with DEC_SEM:
        raw = _ref_run(v)
    return np.frombuffer(raw, np.uint8).reshape(-1, GH_, GW_).astype(np.float32)


def _ref_run(v: dict) -> bytes:
    """Видеокарта распаковывает и сразу уменьшает кроп в 5 раз (216×384) — в память идёт 1/25 кадра (было 16–20 с)."""
    fps, N = v["fps"], v["N"]
    q = 5
    y0, y1 = SY0 // q, SY1 // q
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{v['S']:.4f}", "-t", f"{N / fps + 0.4:.3f}",
                           *G.gpu_input(SRC[v["src"]], crop=tuple(v["crop"]), resize=(W // q, H // q)),
                           "-vf", f"fps={fps},setpts=PTS-STARTPTS,trim=end_frame={N},crop=iw:{y1 - y0}:0:{y0},"
                                  f"scale={GW_}:{GH_}:flags=area,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True).stdout


def frame_check(out: np.ndarray, exp: np.ndarray, v: dict, margin: float = 0.8, junk: float = 14.0) -> list:
    """КАЖДЫЙ кадр = кадр исходника по плану (ближе свой, чем соседние ±3); промо (затемнение+плашка) — пропуск."""
    N, fps = v["N"], v["fps"]
    if len(out) != N or len(exp) < N:
        return [("кадров", len(out), len(exp), N)]
    p0, p1 = int(v["P0"] * fps) - 1, int((v["P0"] + PROMO_LEN) * fps) + 2
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = exp - exp.mean(axis=(1, 2), keepdims=True)
    flags = []
    for f in range(N):
        if p0 <= f <= p1:
            continue
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < len(e)}
        best = min(d, key=d.get)
        if d[best] > junk:
            flags.append((f, "мусор", round(d[best], 1)))
        elif best != 0 and d[0] - d[best] > margin:
            flags.append((f, best, round(d[0] - d[best], 2)))
    return flags


def bad_check(R: np.ndarray, exp: np.ndarray) -> list:
    """Пустые/зелёные/чёрные кадры — всегда брак; одиночный повтор посреди движения — брак, только если в
    исходнике на этом месте повтора нет (gta_video_1 сам повторяет кадры: игра ~45 к/с записана в 30)."""
    m = R.astype(np.int16).mean(axis=(1, 2))
    hard = [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    rep = [i for i in G.bad_frames_arr(R) if i not in hard]
    src_rep = {i for i in range(1, min(len(exp), len(R))) if np.abs(exp[i] - exp[i - 1]).mean() < 0.8}
    return hard + [i for i in rep if i not in src_rep]


# ---------------- варианты кропа (видеокарта): заметно разные окна одного момента ----------------
_TORCH_INIT = []


def _torch():
    import torch
    from core import hw
    dev = hw.device()
    if dev == "cuda" and not _TORCH_INIT:
        torch.cuda.set_per_process_memory_fraction(0.10)      # п.19: ≤ 0.10
        _TORCH_INIT.append(1)
    return torch, dev


def plan_frames(m: dict, fps: float = 10.0):
    torch, dev = _torch()
    sw, sh, _ = src_info(m["src"])
    qw, qh = sw // 4 // 2 * 2, sh // 4 // 2 * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m['a']:.3f}", "-t", f"{m['b'] - m['a']:.3f}",
                          *G.gpu_input(SRC[m["src"]], resize=(qw, qh)), "-vf", f"fps={fps},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, qh, qw)
    dt = torch.float16 if dev in ("cuda", "xpu") else torch.float32
    return torch.tensor(a, device=dev, dtype=dt)[:, None], sw / qw


def crop_cand(m: dict, rng: random.Random) -> tuple[int, int, int, int]:
    """Кроп 9:16: высота 80–100 % исходника, герой по центру ±12 % ширины окна и на 45–64 % высоты кадра."""
    sw, sh, _ = src_info(m["src"])
    h = int(rng.uniform(0.80, 1.0) * sh) // 2 * 2
    w = round(h * 9 / 16) // 2 * 2
    cx = m["hx"] * sw + rng.uniform(-0.12, 0.12) * w
    x0 = int(min(max(cx - w / 2, 0), sw - w)) // 2 * 2
    hy = m["hy"] * sh
    lo, hi = max(0.0, hy - 0.64 * h), min(sh - h, hy - 0.45 * h)
    y0 = int(rng.uniform(lo, hi) if hi >= lo else min(max(hy - 0.55 * h, 0), sh - h)) // 2 * 2
    return x0, y0, w, h


def pred_bits(fr, k: float, c: tuple):
    """Прогноз отпечатков полосы STRIP для кропа c по кадрам 1/4: (прямые ±1, зеркальные ±1)."""
    torch, _ = _torch()
    import torch.nn.functional as F
    x0, y0, w, h = c
    r0 = y0 + h * SY0 / H
    r1 = y0 + h * SY1 / H
    sub = fr[:, :, int(r0 / k):int(r1 / k), int(x0 / k):int((x0 + w) / k)].float()
    g = F.adaptive_avg_pool2d(sub, (16, 17))[:, 0]
    d = (g[:, :, 1:] > g[:, :, :-1]).reshape(len(fr), -1)
    gm = g.flip(-1)
    dm = (gm[:, :, 1:] > gm[:, :, :-1]).reshape(len(fr), -1)
    return d.to(fr.dtype) * 2 - 1, dm.to(fr.dtype) * 2 - 1


def plan_variants(only: list[str], cap: int = 24, cands: int = 700, thr: int = 44, maxf: int = 1) -> None:
    """Для каждого момента — до cap заметно разных кропов: ни один кадр (10 к/с, прогноз отпечатка полосы) одного
    окна не узнаётся (≤ thr бит, + зеркало) в другом окне больше maxf раз (в обе стороны). Сохраняется по ходу."""
    torch, dev = _torch()
    vp = WORK / "variants.json"
    out = json.loads(vp.read_text(encoding="utf-8")) if vp.exists() else {}
    for mid, m in MOMENTS.items():
        if only and mid not in only and m["proj"] not in only:
            continue
        if not only and out.get(mid):
            continue
        if not SRC[m["src"]].exists():
            print("нет исходника", mid, flush=True)
            continue
        t_ = time.time()
        vram_wait()
        with DEC_SEM:
            fr, k = plan_frames(m)
        T = len(fr)
        rng = random.Random(sum(map(ord, mid)) * 7919)
        cs = [crop_cand(m, rng) for _ in range(cands)]
        cs.sort(key=lambda c: -c[3] * rng.uniform(0.8, 1.0))  # крупнее окно (меньше растяжение) — раньше
        sel = []
        B = torch.empty((cap * T, 256), dtype=fr.dtype, device=fr.device)
        BM = torch.empty((cap * T, 256), dtype=fr.dtype, device=fr.device)
        with torch.no_grad():
            for c in cs:
                ha, hm = pred_bits(fr, k, c)
                n = len(sel)
                if n:
                    d = torch.minimum((256 - ha @ B[:n * T].T) / 2, (256 - ha @ BM[:n * T].T) / 2)
                    near = (d <= thr).reshape(T, n, T)
                    if int(near.any(2).sum(0).max()) > maxf or int(near.any(0).sum(1).max()) > maxf:
                        continue
                B[n * T:(n + 1) * T] = ha
                BM[n * T:(n + 1) * T] = hm
                sel.append(list(c))
                if len(sel) >= cap:
                    break
        out[mid] = sel
        vp.write_text(json.dumps(out), encoding="utf-8")
        print(f"{mid}: окон {len(sel)} (кадров плана {T}), высота {min(c[3] for c in sel)}–{max(c[3] for c in sel)}"
              f", {time.time() - t_:.0f} с", flush=True)
        del fr, B, BM
        if dev == "cuda":
            torch.cuda.empty_cache()


# ---------------- банк отпечатков (видеокарта, half, место выделяется один раз) ----------------
class Bank:
    CH = 131072

    def __init__(self, cap: int = 200000):
        torch, dev = _torch()
        self.torch, self.dev = torch, dev
        self.dt = torch.float16 if dev in ("cuda", "xpu") else torch.float32
        self.buf = torch.empty((cap, 256), dtype=self.dt, device=dev)
        self.n = 0
        self.loaded: set[str] = set()

    @property
    def t(self):
        return self.buf[:self.n]

    def add(self, h01: np.ndarray) -> None:
        torch = self.torch
        k = len(h01)
        if self.n + k > len(self.buf):
            nb = torch.empty((int((self.n + k) * 1.3), 256), dtype=self.dt, device=self.dev)
            nb[:self.n] = self.buf[:self.n]
            self.buf = nb
        c = torch.from_numpy(h01.astype(np.float32) * 2 - 1).to(self.dev).to(self.dt)
        self.buf[self.n:self.n + k] = c
        self.n += k

    def sync(self, acc: Path) -> None:
        """Новые отпечатки из общей папки; ключ — имя + время файла (ролик, пересобранный под тем же именем, тоже
        подгружается — 23.11: без этого пересобранные ролики не попадали в банк соседних процессов)."""
        arrs = []
        for f in acc.glob("*.npy"):
            try:
                key = f"{f.name}@{f.stat().st_mtime_ns}"
            except OSError:
                continue
            if key not in self.loaded:
                try:
                    arrs.append(np.unpackbits(np.load(f), axis=1)[:, :256])
                    self.loaded.add(key)
                except (OSError, ValueError):
                    pass
        if arrs:
            self.add(np.concatenate(arrs))

    def near(self, cells: np.ndarray, thr: int = THR) -> int:
        """Кадров кандидата рядом с банком и кадров банка рядом с кандидатом — максимум (обе стороны)."""
        torch = self.torch
        if self.n == 0:
            return 0
        c = torch.from_numpy(cells.astype(np.float32)).to(self.dev)
        h = (c[:, :, 1:] > c[:, :, :-1]).reshape(len(c), -1)
        fl = c.flip(2)
        mm = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(c), -1)
        q = torch.cat([h, mm]).to(self.dt) * 2 - 1
        n = len(c)
        hit = torch.zeros(n, dtype=torch.bool, device=self.dev)
        rev = 0
        with torch.no_grad():
            for i in range(0, self.n, 65536):
                b = self.buf[i:min(i + 65536, self.n)]
                mt = (q @ b.T) >= 256 - 2 * thr
                hit |= mt[:n].any(1) | mt[n:].any(1)
                rev += int(mt.any(0).sum())
        return int(hit.sum()) + rev                     # 23.11: сумма обеих сторон — как пара в check_uniq_allframes
                                                        # (max пропускал пары 2+2…3+3 = 1,0–1,3 %)


def hash01(cells: np.ndarray) -> np.ndarray:
    return (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)


# ---------------- план партии ----------------
def out_path(proj: str, plat: str, n: int) -> Path:
    return ROOT / "output" / f"{proj}_matreshka_{plat}_150" / f"matreshka_{plat.lower()}_{n + 1:04d}_{proj}.mp4"


def batch_rows(proj: str, n_tt: int = 150, n_yt: int = 150, seed: int = 0) -> list[dict]:
    var = jload(WORK / "variants.json")
    ms = [m for m in MOMENTS.values() if m["proj"] == proj and var.get(m["id"]) and good_window(m, proj)]
    total = n_tt + n_yt
    caps = {m["id"]: len(var[m["id"]]) for m in ms}
    wt = {m["id"]: m.get("w", 1.0) for m in ms}
    quota = {k: 0 for k in caps}
    for _ in range(total):                                 # поровну по весу, не больше ёмкости момента
        free = [k for k in caps if quota[k] < caps[k] - 2]
        if not free:
            free = [k for k in caps if quota[k] < caps[k]]
        k = min(free, key=lambda k_: (quota[k_] + 1) / wt[k_])
        quota[k] += 1
    rng = random.Random(17380 + int(proj) + seed)
    rows = []
    use_key: dict = {}
    for mid, q in quota.items():
        vs = list(range(len(var[mid])))
        rng.shuffle(vs)
        for i in range(q):
            rows.append(dict(mid=mid, vi=vs[i]))
    rng.shuffle(rows)
    for j, r in enumerate(rows):
        m = MOMENTS[r["mid"]]
        key = min(m["keys"], key=lambda k_: (use_key.get(k_, 0), rng.random()))   # хуки/кэпшны по кругу
        use_key[key] = use_key.get(key, 0) + 1
        r.update(j=j, key=key, plat="TT" if j % 2 == 0 else "YT", n=j // 2, seed=rng.randrange(1 << 30))
    return rows


def make_video(row: dict, proj: str, att: int, crop=None) -> dict:
    m = MOMENTS[row["mid"]]
    rng = random.Random(row["seed"] * 31 + att)
    S, Dv, P0, _info = pick_window(m, proj, row["seed"] * 31 + att)
    fps = out_fps(m["src"])
    N = round(Dv * fps)
    v = dict(proj=proj, mid=m["id"], src=m["src"], key=row["key"], fps=fps, N=N, S=round(S, 4), P0=P0,
             crop=list(crop), ty=rng.choice([212, 224, 236]), sub_y=rng.randrange(1296, 1366, 2),
             sub_px=rng.choice([76, 80, 84]), promo=[rng.choice([-3.0, 0.0, 3.0]), rng.choice([0.92, 1.0]),
                                                      rng.choice([780, 820, 860])],
             track=rng.choice(TRACKS), wi=rng.randrange(2), mus_lufs=rng.choice([-23.0, -22.0, -24.0]))
    v["m_ss"] = round(rng.uniform(2.0, 40.0), 2)
    v["shade"] = rng.randrange(1 << 30)
    v["subs"] = subs_for(m, S, N / fps)
    if proj == "1739":
        v["money"] = money_plan(m, row["key"], S, N / fps)
    return v


# ---------------- одна сборка + проверки + приёмка ----------------
BANK_LOCK = threading.Lock()


_USED: dict = {}


def used_crops(proj: str) -> dict:
    """Кропы, уже занятые принятыми роликами (по планам в общей папке; обновление раз в 20 с) — чтобы не брать окно,
    которое точно отклонит банк (22.11: после пересборок номера вариантов в плане партии разошлись с готовыми)."""
    t, d = _USED.get(proj, (0.0, None))
    if d is None or time.time() - t > 20:
        d = {}
        for f in (WORK / "plans").glob(f"matreshka_*_{proj}.json"):
            try:
                v = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            d.setdefault(v["mid"], set()).add(tuple(v["crop"]))
        _USED[proj] = (time.time(), d)
    return d


_PF: dict = {}
_PF_LOCK = threading.Lock()
_PB: dict = {}
_PENDING: dict = {}


def _frames_cached(m: dict):
    """Кадры окна момента (1/8, 10 к/с): один раз на диск (общая папка, обе машины), в процессе — до 8 моментов на
    видеокарте (half, ~25 МБ на момент)."""
    torch, dev = _torch()
    with _PF_LOCK:
        if m["id"] in _PF:
            return _PF[m["id"]]
    f = WORK / "pf" / f"{m['id']}_{m['a']:.1f}_{m['b']:.1f}.npy"
    a = None
    if f.exists():
        try:
            a = np.load(f)
        except (OSError, ValueError):
            a = None
    sw, sh, _ = src_info(m["src"])
    qw, qh = sw // 8 // 2 * 2, sh // 8 // 2 * 2
    if a is None:
        with DEC_SEM:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m['a']:.3f}", "-t", f"{m['b'] - m['a']:.3f}",
                                  *G.gpu_input(SRC[m["src"]], resize=(qw, qh)), "-vf", "fps=10,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, qh, qw)
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            NODE.save_atomic(f, lambda t_: _save_npy(t_, a))
        except OSError:
            pass
    dt = torch.float16 if dev in ("cuda", "xpu") else torch.float32
    fr = torch.tensor(np.ascontiguousarray(a), device=dev, dtype=dt)[:, None]
    with _PF_LOCK:
        while len(_PF) >= 8:
            old = next(iter(_PF))
            _PF.pop(old)
            for key in [x for x in _PB if x[0] == old]:
                _PB.pop(key)
        _PF[m["id"]] = (fr, sw / qw)
        return _PF[m["id"]]


def _bits(m: dict, c: tuple):
    key = (m["id"], tuple(c))
    if key not in _PB:
        fr, k = _frames_cached(m)
        _PB[key] = pred_bits(fr, k, tuple(c))
    return _PB[key]


def _close(c1, c2) -> bool:
    """Кропы почти одинаковые по геометрии (центр ±10 % ширины/высоты, высота ±8 %) — прогноз 1/8 их не различает."""
    x1, y1, w1, h1 = c1
    x2, y2, w2, h2 = c2
    return (abs((x1 + w1 / 2) - (x2 + w2 / 2)) < 0.10 * w1 and abs((y1 + h1 / 2) - (y2 + h2 / 2)) < 0.10 * h1
            and abs(h1 - h2) < 0.08 * h1)


def pick_crop(m: dict, proj: str, rng: random.Random, prefer=None, thr: int = 46, maxf: int = 0):
    """Окно, не похожее (прогноз отпечатков, как в плане) ни на одно окно принятых роликов этого момента и ни на одно
    окно, которое сейчас собирается в этом процессе. Сначала свободные варианты плана, потом случайные."""
    torch, _ = _torch()
    var = jload(WORK / "variants.json")[m["id"]]
    used = [tuple(c) for c in used_crops(proj).get(m["id"], set())]
    with _PF_LOCK:
        busy = list(_PENDING.get(m["id"], set()))
    taken = used + busy
    cands = ([tuple(prefer)] if prefer else []) + [tuple(c) for c in var if tuple(c) not in taken]
    rng.shuffle(cands[1 if prefer else 0:])
    cands += [crop_cand(m, rng) for _ in range(250)]
    with torch.no_grad():
        tb = [_bits(m, c) for c in taken]
        if tb:
            B_ = torch.cat([b[0] for b in tb])
            BM_ = torch.cat([b[1] for b in tb])
        fr_, k_ = _frames_cached(m)
        for c in cands:
            if c in taken:
                continue
            ha, hm = pred_bits(fr_, k_, tuple(c))          # кандидат — без кэша (видеопамять, п.19)
            if tb:
                T = len(ha)
                d = torch.minimum((256 - ha @ B_.T) / 2, (256 - ha @ BM_.T) / 2)
                near = (d <= thr).reshape(T, len(tb), T)
                if int(near.any(2).sum(0).max()) > maxf or int(near.any(0).sum(1).max()) > maxf:
                    continue
            with _PF_LOCK:
                _PENDING.setdefault(m["id"], set()).add(c)
            return list(c)
    return list(cands[0])


def release_crop(m: dict, c) -> None:
    with _PF_LOCK:
        _PENDING.get(m["id"], set()).discard(tuple(c))


def build_one(row: dict, proj: str, bank: Bank, acc: Path, dest: Path, keep_root: Path, pdir_root: Path,
              stat: dict, test: bool = False) -> str:
    from core.gpu_slots import gpu_slot
    var = jload(WORK / "variants.json")[row["mid"]]
    m = MOMENTS[row["mid"]]
    keep = keep_root / f"{proj}_{row['plat']}_{row['n']:04d}"
    for att in range(8):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        if test:
            crop = var[row["vi"]] if att == 0 else crop_cand(m, random.Random(row["seed"] * 7 + att))
        else:                                              # окно, не похожее на принятые (прогноз на видеокарте)
            _USED.pop(proj, None) if att else None
            try:
                crop = pick_crop(m, proj, random.Random(row["seed"] * 13 + att), prefer=var[row["vi"]] if att == 0 else None)
            except Exception as e:  # noqa: BLE001 — нет видеопамяти и т.п.: окно без прогноза, решит банк
                print(f"  {keep.name}: выбор окна без прогноза ({str(e)[:80]})", flush=True)
                with _PF_LOCK:
                    _PF.clear()
                    _PB.clear()
                _torch()[0].cuda.empty_cache() if _torch()[1] == "cuda" else None
                crop = var[random.Random(row["seed"] + att).randrange(len(var))] if att % 2 == 0 else                     crop_cand(m, random.Random(row["seed"] * 7 + att))
        v = make_video(row, proj, att, crop)
        _crop_now = list(crop)
        tmp = keep / "out.mp4"
        pdir = pdir_root / f"promo_{proj}_{v['fps']}_{v['promo'][0]:+.0f}_{v['promo'][1]:.2f}_{v['promo'][2]}"
        try:
            t0_ = time.time()
            vram_wait()
            with DEC_SEM, gpu_slot():
                t1_ = time.time()
                render(v, tmp, keep / "l", pdir)
            t2_ = time.time()
            G_, R_, H_ = decode_checks(tmp, keep)
            t3_ = time.time()
            exp = ref_strip(v)
            t4_ = time.time()
            tm = f"ждал {t1_ - t0_:.0f} с, сборка {t2_ - t1_:.0f} с, проверка {t3_ - t2_:.0f} с, эталон {t4_ - t3_:.0f} с"
        except Exception as e:  # noqa: BLE001
            stat["err"] = stat.get("err", 0) + 1
            print(f"  {keep.name} попытка {att}: ошибка {str(e)[-300:]}", flush=True)
            release_crop(m, _crop_now)
            continue
        if v.get("shade") is not None and len(exp):
            a_, c_ = shade_strip(v["shade"])
            exp = exp * a_ + c_
        bad = bad_check(R_, exp)
        fr = frame_check(G_, exp, v)
        if bad or fr:
            stat["bad"] = stat.get("bad", 0) + 1
            print(f"  {keep.name} попытка {att}: брак {bad[:5]} сверка {fr[:5]}", flush=True)
            release_crop(m, _crop_now)
            continue
        h01 = hash01(H_)
        lim = max(1, int(ACC_FRAC * v["N"]))
        with BANK_LOCK, (contextlib.nullcontext() if test else NODE.shared_lock(acc / ".bank.lock", timeout=900.0)):
            if not test:
                bank.sync(acc)
            nn = bank.near(H_)
            if nn > lim:
                stat["sim"] = stat.get("sim", 0) + 1
                print(f"  {keep.name} попытка {att}: похож на принятые ({nn} кадров)", flush=True)
                continue                                   # окно остаётся «занятым» в этом процессе
            bank.add(h01)
            if not test:                                   # отпечаток — раньше файла: прерванный процесс не оставит
                acc.mkdir(parents=True, exist_ok=True)     # ролик без отпечатка (23.11: так прошли похожие пары)
                NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: _save_npy(t_, np.packbits(h01, axis=1)))
                bank.loaded.add(f"{dest.name}.npy@{(acc / f'{dest.name}.npy').stat().st_mtime_ns}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp), str(dest))
            v.update(file=dest.name, att=att, near=nn, host=NODE.HOST)
            (WORK / "plans").mkdir(parents=True, exist_ok=True)
            (WORK / "plans" / f"{dest.stem}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
            _USED.get(proj, (0, {}))[1].setdefault(m["id"], set()).add(tuple(_crop_now)) if _USED.get(proj) else None
        release_crop(m, _crop_now)
        shutil.rmtree(keep, ignore_errors=True)
        return f"{dest.name} ({m['id']}, попытка {att}, похожих кадров {nn}; {tm})"
    raise RuntimeError(f"{keep.name}: попытки кончились")


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def batch(proj: str, jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    pj = WORK / f"batch_{proj}.json"
    if not pj.exists():
        pj.write_text(json.dumps(batch_rows(proj), ensure_ascii=False), encoding="utf-8")
    rows = json.loads(pj.read_text(encoding="utf-8"))
    cl = NODE.Claims(WORK / "claims" / proj)
    prog = NODE.Progress("build_1738_matreshka.py")
    acc = WORK / f"acc_{proj}"
    acc.mkdir(parents=True, exist_ok=True)
    bank = Bank()
    with NODE.shared_lock(acc / ".bank.lock"):
        bank.sync(acc)
    keep_root = NODE.local_dir(WORK / "jobs")
    pdir_root = NODE.local_dir(WORK / "promo")
    stat: dict = {}
    made = [0]
    t0 = time.time()

    def one(r):
        key = f"{r['plat']}_{r['n']:04d}"
        dest = out_path(proj, r["plat"], r["n"])
        if dest.exists() or not cl.take(key):
            return
        try:
            msg = build_one(r, proj, bank, acc, dest, keep_root, pdir_root, stat)
        except Exception as e:  # noqa: BLE001
            try:
                cl.drop(key)
            except OSError:
                pass
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        try:                                               # п.19: освобождать видеопамять после каждого ролика
            torch_, dev_ = _torch()
            if dev_ == "cuda":
                torch_.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
        made[0] += 1
        done_all = len(list(cl.d.glob("*.done")))
        rate = made[0] / max(1e-6, (time.time() - t0) / 60)
        print(f"{msg} | эта машина {made[0]} ({rate:.1f}/мин) | всего {done_all}/{len(rows)} | {stat}", flush=True)
        prog(f"{proj} Matreshka: сборка + сверка + уникальность ({rate:.1f}/мин)", done_all, len(rows))

    order = rows[::-1] if reverse else rows
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, order))
    prog.close()
    print("эта машина собрала", made[0], "| всего готово:", len(list(cl.d.glob("*.done"))), "из", len(rows), stat,
          flush=True)
    return 0


# ---------------- QA ----------------
def grab(path: Path, t: float) -> Image.Image:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return Image.frombytes("RGB", (W, H), raw)


def qa_sheet(files: list[Path], out: Path, plans: list[dict]) -> None:
    """Лист QA: 0.3 с, перед ударом, удар, промо, конец — с безопасной рамкой."""
    rows = []
    for f, v in zip(files, plans):
        m = MOMENTS[v["mid"]]
        Dv = v["N"] / v["fps"]
        ts = [0.3, max(0.5, m["k0"] - v["S"] - 0.5), min(Dv - 0.3, m["k0"] - v["S"] + 0.6), v["P0"] + 0.6, Dv - 0.3]
        ims = [draw_overlay(grab(f, t)).resize((270, 480), Image.BOX) for t in ts]
        row = Image.new("RGB", (270 * len(ims), 480))
        for k, im in enumerate(ims):
            row.paste(im, (k * 270, 0))
        rows.append(row)
    sheet = Image.new("RGB", (rows[0].width, 480 * len(rows)), "white")
    for i, r in enumerate(rows):
        sheet.paste(r, (0, i * 480))
    sheet.save(out, quality=88)


def strip_sheet(f: Path, out: Path, every: float = 0.5) -> None:
    """Весь ролик кадрами каждые 0.5 с (маленькие) — посмотреть сцену целиком."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-vf", f"fps={1 / every},scale=180:320,tile=12x3",
                    "-frames:v", "1", str(out)], check=True)


def test(proj_list: list[str], n: int, only: list[str]) -> None:
    from concurrent.futures import ThreadPoolExecutor
    var = jload(WORK / "variants.json")
    for proj in proj_list:
        ms = [m for m in MOMENTS.values() if m["proj"] == proj and var.get(m["id"])
              and (not only or m["id"] in only)]
        ms = ms[:n] if only else sorted(ms, key=lambda m: -m.get("w", 1))[:n]
        out = WORK / "test" / proj
        out.mkdir(parents=True, exist_ok=True)
        bank = Bank(20000)
        stat: dict = {}
        rows = [dict(mid=m["id"], vi=0, key=m["keys"][i % len(m["keys"])], plat="TT", n=i,
                     seed=random.Random(i * 7 + int(proj)).randrange(1 << 30)) for i, m in enumerate(ms)]

        def one(r):
            dest = out / f"test_{proj}_{r['n'] + 1:02d}_{r['mid']}.mp4"
            dest.unlink(missing_ok=True)
            try:
                return build_one(r, proj, bank, WORK / "acc_test", dest, WORK / "jobs_test", WORK / "promo", stat,
                                 test=True)
            except Exception as e:  # noqa: BLE001
                return f"ОШИБКА {r['mid']}: {e}"
        with ThreadPoolExecutor(3) as ex:
            for msg in ex.map(one, rows):
                print(msg, flush=True)
        files = sorted(out.glob("test_*.mp4"))
        plans = [json.loads((WORK / "plans" / f"{f.stem}.json").read_text(encoding="utf-8")) for f in files]
        if files:
            qa_sheet(files, WORK / "test" / f"qa_{proj}.jpg", plans)
            for f in files:
                strip_sheet(f, out / f"{f.stem}_strip.jpg")
        print(proj, "тесты:", len(files), stat, flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", nargs="*", default=None, help="варианты кропа (моменты или проекты; пусто — все)")
    ap.add_argument("--test", nargs="*", default=None, help="тесты: проекты 1738/1739 (пусто — оба)")
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--proj", default="1738")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--subs", nargs="*", default=None, help="показать субтитры моментов")
    a = ap.parse_args()
    load_moments()
    if a.subs is not None:
        for mid, m in MOMENTS.items():
            if a.subs and mid not in a.subs:
                continue
            print(f"--- {mid} [{m['src']} {m['a']:.1f}–{m['b']:.1f}] {m['note']}")
            for s_ in subs_for(m, m["a"], m["b"] - m["a"]):
                print(f"   {s_[0] + m['a']:7.2f} {s_[2]}")
        return 0
    if a.plan is not None:
        plan_variants(a.plan)
        return 0
    if a.test is not None:
        test(a.test or ["1738", "1739"], a.n, a.only)
        return 0
    if a.batch:                                            # --proj 1738,1739 — проекты по очереди
        for pj in a.proj.split(","):
            batch(pj, a.jobs, a.reverse)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
