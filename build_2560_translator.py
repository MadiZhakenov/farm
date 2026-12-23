#!/usr/bin/env python3
"""POST-2560 Live Translator AI Camera · карусель-история «он сказал по-французски…» — 500 каруселей (23.12, ночь).

ТЗ (Google Doc + Notion «1 · Истории про отношения · Карусель»): из-за языкового барьера реплика звучит как разрыв;
перевод показывает, что он сказал на самом деле. Текст 10 слайдов — дословно из ТЗ (строчные, как у клиента).
Слайды: фото с Pinterest под смысл каждого слайда (пулы downloads/2560/s*), белый текст с обводкой и тенью внутри
рамки 3:4 (x 180–900, y 6–78 %). Слайд 7 «вставила его текст в переводчик» — экран приложения (наш рендер в стиле
настоящего «AI Translator» со скрина App Store: French ⇄ English, je ne veux plus te voir partir. → перевод) поверх
фото гейта. Слайд 11 — страница приложения в App Store (настоящий снимок, downloads/translator_app) = призыв.
Сборка на видеокарте (core.carousel_gpu), потом PUB + метаданные.

  python build_2560_translator.py --test        # 2 карусели → output/_work/2560/test
  python build_2560_translator.py --batch 500   # → output/2560_translator_carousel_500 (sort_<слайд>_<n>_2560.jpg)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.carousel_gpu import Slides  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

ID = "2560"
W, H = 1080, 1440
D = ROOT / "downloads" / ID
WORK = ROOT / "output" / "_work" / ID
APP = ROOT / "downloads" / "translator_app"
TTF = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
INTER = ROOT / "fonts" / "inter"
PICKS = WORK / "picks.json"            # {слот: [файлы]} — отобранные глазами фото

# дословно из ТЗ; абзацы — как в документе
STORY = [
    ["my boyfriend looked me dead in the eye and said “i don’t want to see you anymore.”",
     "two hours before my flight home."],
    ["we’d been long-distance for a year. he always drove me to the airport. that morning he asked for my seat number "
     "twice, and when i came out of the bedroom, his suitcase was by the door too."],
    ["i asked where he was going. he answered in french, which i mostly know from menus and his mom telling me to eat "
     "more.", "but “i don’t want to see you anymore”? that part i understood."],
    ["he reached for my carry-on. i thought he was trying to get me out the door faster. i put his key on the counter "
     "and said “you don’t have to pretend you’re okay.”", "i made it all the way to the uber before i started crying."],
    ["i texted my best friend “he dumped me. can you be awake when i land?”",
     "she said “i knew it” in six seconds. this is the same woman who’s been calling him “the good one” for a year."],
    ["then he sent me a line in french and texted “please read the whole thing.”",
     "i flipped my phone over. getting dumped once felt like enough for the ride."],
    ["at my gate i finally pasted his text into the translator. figured i might as well get dumped in writing too.",
     "je ne veux plus te voir partir."],
    ["“i don’t want to watch you leave anymore.”",
     "one word. he was still saying the last word when i put his key down."],
    ["i look up and he’s walking toward my gate with his suitcase and the jacket i left on his chair.",
     "he holds up his boarding pass. 19b.", "i’m in 19a. that’s why he kept asking."],
    ["he put the key back in my hand while we were waiting to board. i put it back on my key ring and texted my best "
     "friend again.", "“update. he’s in 19b. tell the group chat to stand down.”"],
]
# слот фото для каждого слайда (1..10); 8 — гейт/окно аэропорта, как 7
SLOT = {1: "s1", 2: "s2", 3: "s3", 4: "s4", 5: "s5", 6: "s6", 7: "s7", 8: "s7", 9: "s9", 10: "s10"}
SRC_TXT, DST_TXT = "je ne veux plus te voir partir.", "I don't want to watch you leave anymore."


# ---------------- текст ----------------
def tfont(px: int, w: str = "SemiBold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(TTF / f"TikTokSans16pt-{w}.ttf"), px)


def wrap(par: str, f: ImageFont.FreeTypeFont, maxw: int) -> list[str]:
    """Перенос по словам; строку не заканчиваем коротким служебным словом (логичнее читать)."""
    words, lines, cur = par.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    out = []
    for k, ln in enumerate(lines):                       # «висящие» короткие слова — на следующую строку
        ws = ln.split()
        if k < len(lines) - 1 and len(ws) > 2 and ws[-1].lower() in {"a", "the", "i", "to", "and", "my", "of", "in", "on",
                                                                      "at", "for", "he", "she", "his", "me"}:
            nxt = ws[-1] + " " + lines[k + 1]
            if f.getlength(nxt) <= maxw:
                lines[k + 1] = nxt
                ln = " ".join(ws[:-1])
        out.append(ln)
    return out


STYLE = {"outline": dict(w="SemiBold", stroke=0.075, shadow=0.45), "soft": dict(w="Bold", stroke=0.035, shadow=0.85)}


def layout_text(pars: list[str], px: int, style: str, maxw: int = 700) -> tuple[list, int]:
    """→ ([(строка или None для пустой между абзацами)], px) — подбираем кегль, чтобы блок ≤ 860 px по высоте."""
    st = STYLE[style]
    while True:
        f = tfont(px, st["w"])
        lines = []
        for k, p in enumerate(pars):
            if k:
                lines.append(None)
            lines += wrap(p, f, maxw)
        hgt = sum(round(px * (0.55 if ln is None else 1.24)) for ln in lines)
        if hgt <= 860 or px <= 34:
            return lines, px
        px -= 2


def text_layer_factory(style: str):
    st = STYLE[style]

    def text_layer(lines: list, px: int, cx: int, top: int) -> Image.Image:
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        f = tfont(px, st["w"])
        sw = max(2, round(px * st["stroke"]))
        y = top
        for ln in lines:
            if isinstance(ln, str) and ln.startswith("§"):     # метка стиля (ключ кэша слоёв), не рисуется
                continue
            if ln is None or ln == "":
                y += round(px * 0.55)
                continue
            d.text((cx, y), ln, font=f, fill="white", anchor="ma", stroke_width=sw, stroke_fill=(0, 0, 0, 255))
            y += round(px * 1.24)
        return lay
    return text_layer


def shadow(lay: Image.Image, **kw) -> Image.Image:
    return add_shadow(lay, **kw)


# ---------------- экран приложения ----------------
def ifont(px: int, w: str = "Regular") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(INTER / f"Inter-{w}.ttf"), px)


def app_screen(dark_bg: bool = False) -> Image.Image:
    """Экран «AI Translator» как на скрине App Store (shot_4): серый фон, белые карточки, French ⇄ English,
    вход — фраза из истории, выход — перевод. 1179 px (iPhone @3x), обрезан до верхней части (без клавиатуры)."""
    S = 1179
    Ht = 1215
    navy, grey, blue = (20, 27, 52), (244, 245, 249), (61, 99, 245)
    im = Image.new("RGB", (S, Ht), grey)
    d = ImageDraw.Draw(im)
    d.text((150, 92), "9:41", font=ifont(50, "SemiBold"), fill=navy, anchor="mm")
    # статус-бар справа: связь, wifi, батарея (простые формы)
    x = 930
    for k in range(4):
        hh = 14 + k * 8
        d.rounded_rectangle((x + k * 17, 106 - hh, x + k * 17 + 11, 106), 3, fill=navy)
    d.pieslice((1010, 70, 1060, 120), 225, 315, fill=navy)
    d.pieslice((1020, 80, 1050, 110), 225, 315, fill=grey)
    d.pieslice((1027, 88, 1043, 104), 225, 315, fill=navy)
    d.rounded_rectangle((1075, 78, 1135, 106), 8, outline=navy, width=3)
    d.rounded_rectangle((1080, 83, 1122, 101), 5, fill=navy)
    d.rounded_rectangle((1137, 87, 1141, 97), 2, fill=navy)
    # шапка
    d.ellipse((60, 180, 170, 290), fill="white")
    cx, cy = 115, 235
    for a in range(0, 360, 45):
        import math
        r0 = 30
        d.line((cx + 18 * math.cos(math.radians(a)), cy + 18 * math.sin(math.radians(a)),
                cx + r0 * math.cos(math.radians(a)), cy + r0 * math.sin(math.radians(a))), fill=navy, width=12)
    d.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), fill=navy)
    d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill="white")
    d.text((S / 2, 235), "AI Translator", font=ifont(54, "SemiBold"), fill=navy, anchor="mm")
    # карточка языков + вход
    d.rounded_rectangle((60, 330, S - 60, 800), 48, fill="white")
    d.rounded_rectangle((90, 360, 560, 470), 30, fill=(241, 243, 247))
    d.rounded_rectangle((S - 560, 360, S - 90, 470), 30, fill=(241, 243, 247))
    d.text((325, 415), "French", font=ifont(46, "Medium"), fill=navy, anchor="mm")
    d.text((S - 325, 415), "English", font=ifont(46, "Medium"), fill=navy, anchor="mm")
    # ⇄
    ax, ay = S / 2, 415
    d.line((ax - 30, ay - 13, ax + 30, ay - 13), fill=blue, width=7)
    d.polygon([(ax + 32, ay - 13), (ax + 16, ay - 27), (ax + 16, ay + 1)], fill=blue)
    d.line((ax - 30, ay + 13, ax + 30, ay + 13), fill=blue, width=7)
    d.polygon([(ax - 32, ay + 13), (ax - 16, ay - 1), (ax - 16, ay + 27)], fill=blue)
    d.line((60, 500, S - 60, 500), fill=(236, 238, 243), width=3)
    f_in = ifont(62)
    lines = wrap(SRC_TXT, f_in, 860)
    for k, ln in enumerate(lines):
        d.text((110, 560 + k * 82), ln, font=f_in, fill=navy, anchor="lt")
    d.line((1030, 570, 1080, 620), fill=navy, width=7)
    d.line((1080, 570, 1030, 620), fill=navy, width=7)
    spk = lambda x0, y0: (d.polygon([(x0, y0 + 14), (x0 + 16, y0 + 14), (x0 + 36, y0), (x0 + 36, y0 + 52),
                                     (x0 + 16, y0 + 38), (x0, y0 + 38)], fill=navy),
                          d.arc((x0 + 30, y0 + 6, x0 + 62, y0 + 46), 300, 60, fill=navy, width=6))
    spk(110, 720)
    # выход
    d.rounded_rectangle((60, 830, S - 60, 1185), 48, fill="white")
    f_out = ifont(62)
    for k, ln in enumerate(wrap(DST_TXT, f_out, 900)):
        d.text((110, 890 + k * 82), ln, font=f_out, fill=navy, anchor="lt")
    spk(110, 1095)
    d.rounded_rectangle((1040, 1090, 1080, 1140), 8, fill=navy)
    d.rounded_rectangle((1028, 1078, 1068, 1128), 8, outline=navy, width=6)
    return im


def rounded(im: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    out = im.convert("RGBA")
    out.putalpha(m)
    return out


def card_with_shadow(im: Image.Image, width: int, r: int = 40) -> Image.Image:
    im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
    c = rounded(im, r)
    pad = 60
    lay = Image.new("RGBA", (c.width + 2 * pad, c.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 14, pad + c.width, pad + c.height + 14), r, fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(22))
    lay.alpha_composite(sh)
    lay.alpha_composite(c, (pad, pad))
    return lay


def store_card() -> Image.Image:
    st = Image.open(APP / "store_top_light.png").convert("RGB")
    return st.crop((0, 0, st.width, round(st.width * 1.3)))


# ---------------- сборка ----------------
_CARDS: dict = {}


def overlay(S: Slides, t: torch.Tensor, lay: Image.Image, x: int, y: int) -> None:
    key = id(lay)
    if key not in _CARDS:
        _CARDS[key] = torch.from_numpy(np.asarray(lay).copy()).permute(2, 0, 1).float().to(S.dev)
    a = _CARDS[key]
    _, h, w = a.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    sub = a[:, y0 - y:y1 - y, x0 - x:x1 - x]
    al = sub[3:4] / 255.0
    t[:, y0:y1, x0:x1] = t[:, y0:y1, x0:x1] * (1 - al) + sub[:3] * al


def dim(t: torch.Tensor, k: float) -> None:
    t.mul_(k)


def plan(total: int, picks: dict, seed: int) -> list[dict]:
    out, used = [], set()
    for n in range(total):
        rng = random.Random(seed * 1000 + n)
        for _ in range(200):
            ph = {}
            for s in range(1, 11):
                pool = picks[SLOT[s]]
                ph[s] = rng.choice(pool)
            if ph[7] == ph[8]:
                continue
            key = tuple(ph[s] for s in range(1, 11))
            if key in used:
                continue
            used.add(key)
            out.append({"ph": ph, "style": "outline" if n % 2 == 0 else "soft", "seed": seed * 1000 + n,
                        "card_w": rng.choice([600, 630, 660]), "zoom": (1.0, 1.12)})
            break
    return out


def build_one(S: Slides, p: dict, dest_dir: Path, n: int, cards: dict) -> list[Path]:
    rng = random.Random(p["seed"])
    files = []
    style = p["style"]
    S._text_layer = text_layer_factory(style)
    st = STYLE[style]
    S._add_shadow = lambda lay, **kw: shadow(lay, blur=6, opacity=st["shadow"], offset=(0, 3), grow=2, pad=0)
    for s in range(1, 12):
        if s == 11:                                     # призыв: страница в App Store поверх размытого последнего фото
            t = S.photo(p["ph"][10], cy=0.5, rng=rng, zoom=(1.15, 1.3))
            t = torch.nn.functional.avg_pool2d(t[None], 31, stride=1, padding=15)[0]
            dim(t, 0.72)
            card = cards[("store", p["card_w"])]
            overlay(S, t, card, (W - card.width) // 2, (H - card.height) // 2 - 40)
        else:
            t = S.photo(p["ph"][s], cy=rng.uniform(0.35, 0.6), rng=rng, zoom=p["zoom"])
            pars = STORY[s - 1]
            if s == 7:
                dim(t, 0.8)
                lines, px = layout_text(pars, 44, style)
                card = cards[("app", p["card_w"])]
                b = S.text(t, [f"§{style}"] + lines, px, W // 2, 96)
                y = min(b[3] - 20, round(H * 0.79) - card.height + 60)
                overlay(S, t, card, (W - card.width) // 2, y)
            else:
                dim(t, 0.9)
                base = 62 if s == 1 else 46
                lines, px = layout_text(pars, base, style)
                hgt = sum(round(px * (0.55 if ln is None else 1.24)) for ln in lines)
                top = max(110, round(600 - hgt / 2))
                S.text(t, [f"§{style}"] + lines, px, W // 2, top)
        dest = dest_dir / f"sort_{s}_{n}_{ID}.jpg"
        S.save(t, dest, quality=93, grain=2.0, seed=p["seed"] + s)
        files.append(dest)
    return files


def load_picks() -> dict:
    if PICKS.exists():
        pk = json.loads(PICKS.read_text(encoding="utf-8"))
    else:                                               # без ручного отбора — все скачанные
        pk = {}
    for s in set(SLOT.values()):
        if s not in pk:
            pk[s] = [str(f) for f in sorted((D / s).glob("*.jpg"))]
    return pk


def progress(stage: str, done: int, total: int) -> None:
    q = ROOT / "output" / "_work" / "_qa_progress"
    q.mkdir(parents=True, exist_ok=True)
    (q / f"{os.getpid()}.json").write_text(json.dumps({"stage": f"2560 {stage}", "done": done, "total": total},
                                                       ensure_ascii=False), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--part", default="0/1", help="k/n — эта копия собирает карусели с номером n %% n == k")
    a = ap.parse_args()
    picks = load_picks()
    print({k: len(v) for k, v in picks.items()}, flush=True)
    S = Slides(W=W, H=H, safe=(184, 896, 90, 0.78))
    # без preload: кэш фото чистим после каждой карусели (видеопамять не растёт)
    scr = app_screen()
    (WORK).mkdir(parents=True, exist_ok=True)
    scr.save(WORK / "app_screen.png")
    cards = {}
    for cw in (600, 630, 660):
        cards[("app", cw)] = card_with_shadow(scr, cw, 44)
        cards[("store", cw)] = card_with_shadow(store_card(), cw + 60, 44)
    total = a.batch or 2
    pl = plan(total, picks, 2560)
    out = WORK / "test_build" if a.test else ROOT / "output" / f"{ID}_translator_carousel_{total}"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    k, parts = map(int, a.part.split("/"))
    for n, p in enumerate(pl, 1):
        if n % parts != k:
            continue
        if all((out / f"sort_{s}_{n}_{ID}.jpg").exists() for s in range(1, 12)):
            continue
        build_one(S, p, out, n, cards)
        S._photos.clear()
        if n % 10 == 0:
            progress("сборка", n, total)
    progress("сборка", total, total)
    print(f"готово {total} каруселей × 11 слайдов за {time.time() - t0:.0f} с → {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
