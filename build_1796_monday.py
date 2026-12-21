#!/usr/bin/env python3
"""1796 MONDAY Haircare — гайды-коллажи (как Instagram-рефы: однотонный фон, заголовок с засечками, вырезанные
предметы с мелкими подписями). Карусель 3:4, 4 слайда:
  1 — коллаж-обложка: заголовок + главный продукт темы крупно у центра + остальная линейка MONDAY вокруг;
  2 — главный продукт крупно + короткая подпись (тема/зачем);
  3 — второй коллаж (вся линейка, без заголовка-обложки — подзаголовок);
  4 — последний: текст без продукта (по ТЗ на последний слайд продукт не ставим).
Темы по ТЗ: Gift Set / Shampoo + Conditioner / Dry Shampoo / Hair & Body Mist. Средств других брендов нет.

  python build_1796_monday.py --test 5
  python build_1796_monday.py --n 200
"""
from __future__ import annotations

import argparse
import io
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
W, H = 1080, 1440
CUT = ROOT / "downloads" / "1796" / "products" / "cut"
F = ROOT / "fonts"
SERIF = F / "instrument" / "InstrumentSerif-Regular.ttf"
PLAY = F / "playfair" / "PlayfairDisplay[wght].ttf"
PLAY_I = F / "playfair" / "PlayfairDisplay-Italic[wght].ttf"
SANS = F / "inter" / "Inter-Medium.ttf"
SANS_B = F / "inter" / "Inter-SemiBold.ttf"
X0, X1, Y0, Y1 = 180, 900, int(H * 0.06), int(H * 0.78)      # безопасная зона текста карусели 3:4

P = lambda n: f"monday_us_{n:02d}.png"  # noqa: E731
WN = lambda n: f"monday_wholeandnatural_{n:02d}.png"  # noqa: E731
ITEMS = {                                 # файл → подпись (как мелкие подписи в рефах)
    P(1): "MONDAY Smooth Shampoo", P(3): "MONDAY Volume Shampoo", P(4): "MONDAY Repair Shampoo",
    P(5): "MONDAY Hair & Body Mist\nVanilla Glaze", P(6): "MONDAY Hair & Body Mist\nPeaches & Cream",
    P(7): "MONDAY Hair & Body Mist\nFresh Gardenia", P(8): "MONDAY Body Wash", P(9): "MONDAY Vanilla Glaze\nBody Wash",
    P(10): "MONDAY Peaches & Cream\nBody Wash", P(12): "MONDAY Fresh Gardenia\nBody Wash",
    P(14): "MONDAY Vanilla Glaze\nBody Scrub", P(15): "MONDAY Peaches & Cream\nBody Scrub",
    P(16): "MONDAY Fresh Gardenia\nBody Scrub", P(17): "MONDAY Heat Protectant", P(18): "MONDAY Volume Mousse",
    P(19): "MONDAY Sleek Hold Hairspray", P(20): "MONDAY Dry Shampoo", P(23): "MONDAY Curl Restore\nHair Mask",
    P(24): "MONDAY Anti-Frizz\nHair Mask", P(25): "MONDAY Deep Moisture\nHair Mask", P(26): "MONDAY Repair Hair Oil",
    P(28): "MONDAY Repair Leave-In", P(29): "MONDAY Moisture Shampoo\n(travel)", P(31): "MONDAY Smooth Shampoo\n(travel)",
    P(32): "MONDAY Hair Gummies",
    WN(1): "MONDAY Hair & Body\nMist Trio", WN(3): "MONDAY Ultimate Moisture\nGift Set",
    WN(4): "MONDAY Smooth Shampoo\n+ Conditioner", WN(5): "MONDAY Original\nDry Shampoo Trio",
    WN(6): "MONDAY Deep Moisture\nHair Mask Duo",
}
# темы ТЗ: главный продукт + текст 2-го слайда
THEMES = {
    "gift": dict(hero=[WN(3), WN(1)], line="the gift set she'll actually use", sub="everything in one box"),
    "hair": dict(hero=[WN(4)], line="shampoo + conditioner, sorted", sub="salon hair, every single day"),
    "gym": dict(hero=[P(20), WN(5)], line="the dry shampoo for on-the-go days", sub="gym bag essential"),
    "cozy": dict(hero=[P(5), P(6), P(7), WN(1)], line="the hair & body mist", sub="smells like a cosy night in"),
}
TITLES = [  # заголовок обложки → тема
    ("the gift guide for the girl who has everything", "gift"),
    ("saving this for when someone asks what I want for Christmas", "gift"),
    ("sending this to my boyfriend immediately", "gift"),
    ("your Christmas wishlist, sorted", "gift"),
    ("gifts she'll actually use (not just say she likes)", "gift"),
    ("the only gift guide you need this year", "gift"),
    ("screenshot this and send it to the group chat", "gift"),
    ("Secret Santa panic? I've got you", "gym"),
    ("wellness girly approved gift ideas", "cozy"),
    ("for the homebody who never wants to leave the house", "cozy"),
    ("sleepy girl gift guide for the ultimate night in", "cozy"),
    ("gifts for the girly girl in your life", "gift"),
    ("the cosiest gift guide of the season", "cozy"),
    ("everything on my wishlist this year, no notes", "hair"),
    ("stocking stuffers that don't feel like an afterthought", "gym"),
    ("Christmas time wishlist inspo, part 1", "gift"),
    ("a gift guide for all the cutesy girlies: haircare edition", "hair"),
    ("haircare non negotiables", "hair"),
    ("haircare products that are worth the hype", "hair"),
    ("drugstore haircare products on my wishlist", "gym"),
    ("best haircare finds of the year", "hair"),
    ("gym bag essentials for the it girl", "gym"),
    ("on-the-go finds I can't live without", "gym"),
    ("cozy self-care gifts for her", "cozy"),
]
LAST = ["save this for later", "which one would you pick?", "send this to someone who needs a hint",
        "screenshot for your wishlist", "tell me your favourite below", "happy gifting"]
BGS = [(233, 225, 216), (246, 220, 220), (170, 189, 203), (247, 240, 230), (243, 211, 214), (217, 223, 208),
       (238, 230, 245), (250, 236, 226), (222, 210, 196), (205, 216, 226)]



XMAS_KEYS = ("christmas", "santa", "stocking", "season")
XMAS_BGS = [(122, 24, 34), (28, 64, 46), (246, 238, 226), (92, 18, 30), (36, 52, 40), (240, 228, 214)]
XMAS_LAST = ["merry Christmas & happy gifting", "add this to your Christmas list", "send this to Santa (aka your boyfriend)",
             "save this for Christmas morning", "which one goes under your tree?"]


def ink(bg) -> tuple:
    """Цвет текста: светлый кремовый на тёмном фоне, тёмный — на светлом."""
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    if lum < 120:
        return (246, 236, 214)
    return (70, 52, 44) if sum(bg) > 600 else (40, 44, 60)


def make_bg(bg, rng) -> Image.Image:
    img = Image.new("RGBA", (W, H), bg + (255,))
    if not getattr(rng, "xmas", False):                       # флаг на генераторе карусели (потоки не мешают друг другу)
        return img
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    dark_bg = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2] < 120
    snow = (255, 255, 255, 150) if dark_bg else (176, 34, 46, 120)
    gold = (214, 178, 102, 200)
    import math
    for _ in range(rng.randint(26, 40)):                      # снежинки
        x, y, r = rng.randint(0, W), rng.randint(0, H), rng.randint(8, 22)
        for a in range(6):
            ang = math.pi / 3 * a
            d.line([(x, y), (x + r * math.cos(ang), y + r * math.sin(ang))], fill=snow, width=2)
    for _ in range(rng.randint(18, 30)):                      # золотые звёздочки-искры
        x, y, r = rng.randint(0, W), rng.randint(0, H), rng.randint(5, 12)
        d.polygon([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y), (x + r * 0.28, y + r * 0.28), (x, y + r),
                   (x - r * 0.28, y + r * 0.28), (x - r, y), (x - r * 0.28, y - r * 0.28)], fill=gold)
    for _ in range(rng.randint(60, 90)):                      # мелкий снег
        x, y, r = rng.randint(0, W), rng.randint(0, H), rng.randint(2, 4)
        d.ellipse([x - r, y - r, x + r, y + r], fill=snow)
    m = 26                                                    # тонкая золотая рамка
    d.rectangle([m, m, W - m, H - m], outline=gold, width=3)
    img.alpha_composite(lay)
    return img


def font(path: Path, px: int, wght: int | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(path), px)
    if wght is not None:
        try:
            f.set_variation_by_axes([wght])
        except Exception:  # noqa: BLE001
            pass
    return f


_IMG: dict = {}


def item(name: str) -> Image.Image:
    if name not in _IMG:
        _IMG[name] = Image.open(CUT / name).convert("RGBA")
    return _IMG[name]


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and d.textlength(c, font=f) > width:
            out.append(cur)
            cur = w
        else:
            cur = c
    if cur:
        out.append(cur)
    return out


def draw_center(img: Image.Image, lines: list[str], f, cy: int, color, gap: float = 1.08) -> tuple[int, int]:
    d = ImageDraw.Draw(img)
    lh = int(f.size * gap)
    y = int(cy - lh * len(lines) / 2)
    top = y
    for ln in lines:
        w = d.textlength(ln, font=f)
        d.text(((W - w) / 2, y), ln, font=f, fill=color)
        y += lh
    return top, y


LBL = 19


def label_box(text: str, cx: float, y: float, maxw: float):
    """Подпись под предметом: перенос по ширине (≤ maxw), блок по центру предмета, не выходит за кадр."""
    f = font(SANS, LBL)
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = []
    for part in text.splitlines():
        lines += wrap(d, part, f, maxw)
    bw = max(d.textlength(s, font=f) for s in lines)
    x = min(max(cx - bw / 2, 10), W - 10 - bw)
    return lines, x, y, bw, len(lines) * (LBL + 4)


def label(img: Image.Image, text: str, cx: float, y: float, color, maxw: float = 200) -> tuple:
    lines, x, y, bw, h = label_box(text, cx, y, maxw)
    f = font(SANS, LBL)
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        w = d.textlength(ln, font=f)
        d.text((x + (bw - w) / 2, y + i * (LBL + 4)), ln, font=f, fill=color)
    return (x, y, x + bw, y + h)


def shadow_paste(img: Image.Image, it: Image.Image, x: int, y: int) -> None:
    a = it.getchannel("A")
    sh = Image.new("RGBA", it.size, (60, 40, 30, 0))
    sh.putalpha(a.point(lambda v: int(v * 0.22)).filter(ImageFilter.GaussianBlur(9)))
    img.alpha_composite(sh, (x + 6, y + 10))
    img.alpha_composite(it, (x, y))


def fit(it: Image.Image, h: int, wmax: int) -> Image.Image:
    s = min(h / it.height, wmax / it.width)
    return it.resize((max(1, int(it.width * s)), max(1, int(it.height * s))), Image.LANCZOS)


def place_ring(img, rng, names, boxes, hmin, hmax, color, labels=True):
    """Предметы вокруг (без наложения на занятые прямоугольники), с подписями под ними."""
    for nm in names:
        it0 = item(nm)
        for _ in range(160):
            h = rng.randint(hmin, hmax)
            it = fit(it0, h, int(h * 1.5))
            x = rng.randint(10, W - it.width - 10)
            y = rng.randint(30, H - it.height - 70)
            maxw = max(150, min(230, it.width + 40))
            lines, lx, ly, bw, lh = label_box(ITEMS[nm], x + it.width / 2, y + it.height + 8, maxw) if labels else ([], x, y, 0, 0)
            r = (min(x, lx) - 12, y - 10, max(x + it.width, lx + bw) + 12, y + it.height + 8 + lh + 10)
            if r[0] >= 0 and r[2] <= W and r[3] <= H - 8 and all(r[2] < b[0] or r[0] > b[2] or r[3] < b[1] or r[1] > b[3] for b in boxes):
                shadow_paste(img, it, x, y)
                if labels:
                    label(img, ITEMS[nm], x + it.width / 2, y + it.height + 8, color, maxw)
                boxes.append(r)
                break


def slide_cover(rng, title: str, theme: str, bg, hero: str) -> Image.Image:
    img = make_bg(bg, rng)
    dark = ink(bg)
    d = ImageDraw.Draw(img)
    style = rng.choice(["instrument", "playfair", "mix"])
    px = rng.choice([88, 96, 104])
    f = font(SERIF if style != "playfair" else PLAY, px, 500 if style == "playfair" else None)
    lines = wrap(d, title, f, X1 - X0)
    while len(lines) * px * 1.08 > 330 and px > 52:
        px -= 6
        f = font(SERIF if style != "playfair" else PLAY, px, 500 if style == "playfair" else None)
        lines = wrap(d, title, f, X1 - X0)
    # главный продукт — у центра, крупно; заголовок — сверху или снизу от него
    hero_it = fit(item(hero), rng.randint(470, 560), 560)
    title_top = rng.random() < 0.5
    th = int(len(lines) * px * 1.08)
    if title_top:
        ty = Y0 + 40 + th // 2
        hy = min(ty + th // 2 + 40, H - hero_it.height - 120)
    else:
        hy = rng.randint(150, 220)
        ty = min(hy + hero_it.height + 60 + th // 2, Y1 - th // 2)
    hx = (W - hero_it.width) // 2 + rng.randint(-60, 60)
    shadow_paste(img, hero_it, hx, hy)
    hl = label(img, ITEMS[hero], hx + hero_it.width / 2, hy + hero_it.height + 10, dark, 320)
    top, bot = draw_center(img, lines, f, ty, dark)
    if style == "mix" and rng.random() < 0.7:                  # маленькая приписка курсивом (как «for all the»)
        fi = font(PLAY_I, 34, 400)
        sub = rng.choice(["(MONDAY edition)", "haircare edition", "— the MONDAY edit", "(save this)"])
        sw = d.textlength(sub, font=fi)
        d.text(((W - sw) / 2, bot + 6), sub, font=fi, fill=dark)
        bot += 48
    boxes = [(min(hx, hl[0]) - 20, hy - 10, max(hx + hero_it.width, hl[2]) + 20, hl[3] + 14), (X0 - 30, top - 20, X1 + 30, bot + 10)]
    others = [n for n in ITEMS if n != hero and not n.startswith("monday_wholeandnatural")]
    rng.shuffle(others)
    place_ring(img, rng, others[:rng.randint(10, 14)], boxes, 190, 300, dark)
    return img


def slide_hero(rng, theme: str, bg, hero: str) -> Image.Image:
    img = make_bg(bg, rng)
    dark = ink(bg)
    t = THEMES[theme]
    it = fit(item(hero), rng.randint(720, 820), 860)
    x, y = (W - it.width) // 2, rng.randint(260, 330)
    shadow_paste(img, it, x, y)
    f = font(SERIF, rng.choice([64, 70, 76]))
    d = ImageDraw.Draw(img)
    draw_center(img, wrap(d, t["line"], f, X1 - X0), f, Y0 + 70, dark)
    fs = font(SANS_B, 30)
    nm = ITEMS[hero].replace("\n", " ")
    draw_center(img, [nm], fs, min(y + it.height + 50, Y1 - 60), dark)
    fi = font(PLAY_I, 34, 400)
    draw_center(img, [t["sub"]], fi, min(y + it.height + 100, Y1 - 10), dark)
    return img


def slide_range(rng, bg, hero: str) -> Image.Image:
    img = make_bg(bg, rng)
    dark = ink(bg)
    f = font(SERIF, 66)
    sub = rng.choice(["the full MONDAY edit", "the rest of my wishlist", "complete the routine", "add to cart energy"])
    top, bot = draw_center(img, [sub], f, rng.randint(Y0 + 60, Y0 + 120), dark)
    boxes = [(X0 - 40, top - 20, X1 + 40, bot + 20)]
    names = [n for n in ITEMS if n != hero]
    rng.shuffle(names)
    place_ring(img, rng, names[:rng.randint(11, 15)], boxes, 230, 340, dark)
    return img


def slide_last(rng, bg) -> Image.Image:
    img = make_bg(bg, rng)
    dark = ink(bg)
    f = font(SERIF, rng.choice([84, 92]))
    d = ImageDraw.Draw(img)
    draw_center(img, wrap(d, rng.choice(XMAS_LAST if getattr(rng, "xmas", False) else LAST), f, X1 - X0), f, rng.randint(560, 760), dark)
    return img


def jpeg(img: Image.Image) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=92, optimize=True)        # без метаданных
    return b.getvalue()


def carousel(k: int, out: Path) -> None:
    rng = random.Random(1796_000 + k)
    title, theme = TITLES[k % len(TITLES)]
    hero = rng.choice(THEMES[theme]["hero"])
    xmas = any(w in title.lower() for w in XMAS_KEYS)
    rng.xmas = xmas
    pal = XMAS_BGS if xmas else BGS
    bg = pal[rng.randrange(len(pal))]
    bg2 = pal[rng.randrange(len(pal))]
    slides = [slide_cover(rng, title, theme, bg, hero), slide_hero(rng, theme, bg2, hero), slide_range(rng, bg, hero),
              slide_last(rng, bg2)]
    for s, im in enumerate(slides, 1):
        (out / f"sort_{s}_{k + 1}_1796.jpg").write_bytes(jpeg(im))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--n", type=int, default=200)
    a = ap.parse_args()
    out = ROOT / "output" / ("1796_monday_test" if a.test else f"1796_monday_carousel_{a.n}")
    out.mkdir(parents=True, exist_ok=True)
    n = a.test or a.n
    import os
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial
    todo = [k for k in range(n) if not (out / f"sort_4_{k + 1}_1796.jpg").exists()]
    with ProcessPoolExecutor(max(4, (os.cpu_count() or 8) - 2)) as ex:          # процессы: PIL упирается в GIL на потоках
        list(ex.map(partial(carousel, out=out), todo, chunksize=4))
    print("готово:", n, "→", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
