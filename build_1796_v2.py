#!/usr/bin/env python3
"""1796 v2 MONDAY Haircare — гайд-слайдшоу ПО ГАЙДУ ЗАКАЗЧИКА (6 слайдов 3:4):
  1 — обложка: заголовок из ТЗ + коллаж ДРУГИХ товаров (крем для рук / бальзам для губ / лосьон / подарки);
  2 — другой товар крупно + подпись (как @xcbadr: курсив с засечками под товаром);
  3 или 4 — MONDAY (тема: набор / шампунь+кондиционер / сухой шампунь / мист) — «одна из рекомендаций»;
  5, 6 — другие товары; последний слайд НИКОГДА не MONDAY.
Средства для волос других брендов не берём; в карусель с Mist Trio других мистов не ставим.
Christmas-заголовки — рождественский фон (как v1). Папки: 1796_monday_v2_christmas_N / 1796_monday_v2_regular_M.

  python build_1796_v2.py --test 6
  python build_1796_v2.py --n 200 [--part 0/2]
"""
from __future__ import annotations

import argparse
import io
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1796_monday as V1  # noqa: E402  (шрифты, заголовки, рождественский фон, wrap/draw_center)

W, H = 1080, 1440
X0, X1, Y0, Y1 = V1.X0, V1.X1, V1.Y0, V1.Y1
CUT_M = ROOT / "downloads" / "1796" / "products" / "cut"
CUT_O = ROOT / "downloads" / "1796" / "others" / "cut"
OTHERS = {                                   # файл → подпись (строчными, как в рефах)
    "lip_laneige_b.png": "laneige lip sleeping mask", "lip_rhode.png": "rhode peptide lip treatment",
    "lip_summerfridays.png": "summer fridays lip butter balm", "lip_burtsbees.png": "burt's bees lip balm",
    "hand_loccitane.png": "l'occitane shea hand cream", "hand_neutrogena.png": "neutrogena hand cream",
    "body_soldejaneiro.png": "sol de janeiro bum bum cream", "body_cerave.png": "cerave moisturizing cream",
    "body_aveeno.png": "aveeno daily moisturizing lotion", "body_bbw.png": "bath & body works body cream",
    "gift_candle.png": "bath & body works candle", "gift_stanley.png": "stanley quencher",
    "gift_ugg.png": "ugg tasman slippers", "gift_sleepmask.png": "slip silk sleep mask", "gift_socks.png": "fuzzy socks",
}
MIST_FREE = {k for k in OTHERS}               # другие мисты не берём вовсе (их нет в библиотеке)
P = lambda n: f"monday_us_{n:02d}.png"  # noqa: E731
WN = lambda n: f"monday_wholeandnatural_{n:02d}.png"  # noqa: E731
HERO = {                                      # тема → (файл MONDAY, подпись)
    "gift": [(WN(3), "monday ultimate moisture gift set"), (WN(1), "monday hair & body mist trio")],
    "hair": [(WN(4), "monday smooth shampoo + conditioner")],
    "gym": [(P(20), "monday dry shampoo"), (WN(5), "monday dry shampoo trio")],
    "cozy": [(P(5), "monday hair & body mist"), (P(6), "monday hair & body mist"), (WN(1), "monday hair & body mist trio")],
}
NOTES = ["obsessed with this", "my holy grail", "the one everyone asks about", "smells sooo good", "worth every penny",
         "i'd gift this to anyone", "comes in the cutest packaging", "a must for winter", "literally use it daily"]
BG_LIGHT = [(255, 255, 255), (252, 248, 246), (250, 244, 244), (246, 246, 250), (252, 250, 244)]
ACCENT = [(196, 88, 112), (178, 76, 100), (150, 96, 124), (170, 98, 80)]


def _open(p: Path) -> Image.Image:
    return Image.open(p).convert("RGBA")


def fit(it, h, wmax):
    s = min(h / it.height, wmax / it.width)
    return it.resize((max(1, int(it.width * s)), max(1, int(it.height * s))), Image.LANCZOS)


def soft_shadow(img, it, x, y, a=0.16):
    sh = Image.new("RGBA", it.size, (60, 40, 30, 0))
    sh.putalpha(it.getchannel("A").point(lambda v: int(v * a)).filter(ImageFilter.GaussianBlur(10)))
    img.alpha_composite(sh, (x + 6, y + 12))
    img.alpha_composite(it, (x, y))


def label(img, text, cy, color, accent, sub: str | None, rng):
    f = V1.font(V1.PLAY_I, rng.choice([44, 48, 52]), 400)
    d = ImageDraw.Draw(img)
    lines = V1.wrap(d, text, f, X1 - X0 - 40)
    top, bot = V1.draw_center(img, lines, f, cy, color, gap=1.12)
    if sub:
        fs = V1.font(V1.PLAY_I, 34, 400)
        V1.draw_center(img, [sub], fs, bot + 34, accent)


def product_slide(rng, item: Path, name: str, bg, xmas: bool, note: bool) -> Image.Image:
    img = V1.make_bg(bg, rng)
    ink = V1.ink(bg)
    accent = rng.choice(ACCENT) if not xmas else (214, 178, 102)
    it = fit(_open(item), rng.randint(560, 700), 760)
    x = (W - it.width) // 2 + rng.randint(-40, 40)
    y = rng.randint(240, 330)
    soft_shadow(img, it, x, y)
    label(img, name, min(y + it.height + 80, Y1 - 60), ink, accent, rng.choice(NOTES) if note else None, rng)
    return img


def cover_slide(rng, title: str, others: list[str], bg, xmas: bool) -> Image.Image:
    """Обложка: заголовок + коллаж 6–8 ДРУГИХ товаров (без MONDAY — по гайду MONDAY не в начале)."""
    img = V1.make_bg(bg, rng)
    ink = V1.ink(bg)
    d = ImageDraw.Draw(img)
    px = rng.choice([84, 92, 100])
    f = V1.font(V1.SERIF, px)
    lines = V1.wrap(d, title, f, X1 - X0)
    while len(lines) * px * 1.08 > 330 and px > 52:
        px -= 6
        f = V1.font(V1.SERIF, px)
        lines = V1.wrap(d, title, f, X1 - X0)
    ty = rng.choice([Y0 + 30 + len(lines) * px // 2, H // 2])
    top, bot = V1.draw_center(img, lines, f, ty, ink)
    boxes = [(X0 - 30, top - 20, X1 + 30, bot + 20)]
    for nm in others:
        it0 = _open(CUT_O / nm)
        for _ in range(200):
            h = rng.randint(200, 330)
            it = fit(it0, h, int(h * 1.6))
            x = rng.randint(14, W - it.width - 14)
            y = rng.randint(20, H - it.height - 20)
            r = (x - 10, y - 10, x + it.width + 10, y + it.height + 10)
            if all(r[2] < b[0] or r[0] > b[2] or r[3] < b[1] or r[1] > b[3] for b in boxes):
                soft_shadow(img, it, x, y, 0.12)
                boxes.append(r)
                break
    return img


def jpeg(img) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=92, optimize=True)
    return b.getvalue()


def carousel(k: int, out_x: Path, out_r: Path, idx: dict) -> None:
    rng = random.Random(1796_200 + k)
    title, theme = V1.TITLES[k % len(V1.TITLES)]
    xmas = any(w in title.lower() for w in V1.XMAS_KEYS)
    rng.xmas = xmas
    pal = V1.XMAS_BGS if xmas else BG_LIGHT
    hero_file, hero_name = rng.choice(HERO[theme])
    others = list(OTHERS)
    rng.shuffle(others)
    cover_items = others[:rng.randint(6, 8)]
    singles = [o for o in others if o not in cover_items][:4] or others[:4]
    if len(singles) < 4:
        singles = (singles + others)[:4]
    pos = rng.choice([2, 3])                          # MONDAY — 3-й или 4-й слайд (индекс 2 или 3)
    bg_c = pal[rng.randrange(len(pal))]
    slides = [cover_slide(rng, title, cover_items, bg_c, xmas)]
    si = 0
    for s in range(1, 6):
        bg = pal[rng.randrange(len(pal))]
        if s == pos:
            slides.append(product_slide(rng, CUT_M / hero_file, hero_name, bg, xmas, True))
        else:
            nm = singles[si % len(singles)]
            si += 1
            slides.append(product_slide(rng, CUT_O / nm, OTHERS[nm], bg, xmas, rng.random() < 0.5))
    out = out_x if xmas else out_r
    n = idx[k]
    for s, im in enumerate(slides, 1):
        (out / f"sort_{s}_{n}_1796.jpg").write_bytes(jpeg(im))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--part", default="")
    ap.add_argument("--jobs", type=int, default=max(4, (os.cpu_count() or 8) - 2))
    a = ap.parse_args()
    n = a.test or a.n
    ks = list(range(n))
    xm = [k for k in ks if any(w in V1.TITLES[k % len(V1.TITLES)][0].lower() for w in V1.XMAS_KEYS)]
    rg = [k for k in ks if k not in xm]
    idx = {k: i + 1 for i, k in enumerate(xm)} | {k: i + 1 for i, k in enumerate(rg)}
    base = ROOT / "output"
    if a.test:
        out_x = out_r = base / "1796_v2_test"
    else:
        out_x, out_r = base / f"1796_monday_v2_christmas_{len(xm)}", base / f"1796_monday_v2_regular_{len(rg)}"
    out_x.mkdir(parents=True, exist_ok=True)
    out_r.mkdir(parents=True, exist_ok=True)
    todo = [k for k in ks if not ((out_x if k in xm else out_r) / f"sort_6_{idx[k]}_1796.jpg").exists()]
    if a.part:
        pi, pk = map(int, a.part.split("/"))
        todo = todo[pi::pk]
    with ProcessPoolExecutor(a.jobs) as ex:
        list(ex.map(partial(carousel, out_x=out_x, out_r=out_r, idx=idx), todo, chunksize=2))
    print("готово:", len(todo), "→", out_x, out_r, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
