"""POST-2381 Trade Alpha «Options are too complicated» — карусель 5 слайдов 3:4 (1080×1440).

s1 зеркальное селфи + хук, s2 ноутбук с графиком, s3 парень на диване, s4 скрин NVDA с обведёнными Short/Long,
s5 список Trending + лого alpha + промокод OPTIONS.
Карина 15.12: без «×» на скринах (core/strip_x.py) и в тексте, без «столько денег за столько времени».
  python build_2381_trade_alpha.py --test           → output/2381_test/<k>/1..5.jpg + лист
"""
from __future__ import annotations

import argparse
import functools
import math
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.strip_x import strip  # noqa: E402

W, H = 1080, 1440
X0, X1 = 180, 900                      # безопасная рамка 3:4
Y0, Y1 = int(H * 0.06), int(H * 0.78)
FONT = str(ROOT / "fonts" / "TikTokSans-SemiBold.ttf")
FLOW = ROOT / "downloads" / "flow_1648"
SHOT = ROOT / "downloads" / "2381" / "shot" / "x"
LOGO = ROOT / "assets" / "trade_icons" / "alpha_blue.png"
CODE = "OPTIONS"

T1 = ("LEARN HOW\nTO TRADE — DAY 1", "How to actually\ntrade options")
T2 = "Find a stock that keeps\nbouncing off the same price.\nThink it'll bounce again?\nThat's an idea for a call —\nan option for a move up"
T3 = "Then decide:\n- What is your time horizon\n- What are your price targets\n- How much decay you want\nBut honestly…."
T4 = "Trading with leverage\nis so much simpler\n- Think it’s going up? Long\n- Think it’s going down? Short"
T5 = ("With leverage, a small deposit\nopens a bigger trade.", f"Try it yourself on Trade Alpha.\nUse code {CODE}\nto get started")


def frames(key: str) -> list[Path]:
    return sorted(FLOW.glob(f"{key}*.jpg"))


def cover(im: Image.Image, zoom: float = 1.0, cx: float = 0.5, cy: float = 0.5) -> Image.Image:
    im = im.convert("RGB")
    s = max(W / im.width, H / im.height) * zoom
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x = int((im.width - W) * cx)
    y = int((im.height - H) * cy)
    return im.crop((x, y, x + W, y + H))


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, px)


def fit(lines: list[str], px: int, maxw: int = X1 - X0) -> int:
    while px > 30 and max(font(px).getlength(t) for t in lines) > maxw:
        px -= 2
    return px


def stroke_text(im: Image.Image, blocks: list[tuple[str, int]], cy: int, gap: int = 26) -> tuple[int, int]:
    """Белый текст с чёрной обводкой (классика TikTok), по центру, блоки один под другим; центр блока — cy."""
    sized = []
    for txt, px in blocks:
        ls = txt.split("\n")
        sized.append((ls, fit(ls, px)))
    hs = [len(ls) * int(px * 1.18) for ls, px in sized]
    tot = sum(hs) + gap * (len(sized) - 1)
    y = cy - tot // 2
    top = y
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for (ls, px), h in zip(sized, hs):
        f = font(px)
        for i, t in enumerate(ls):
            d.text((W // 2, y + i * int(px * 1.18)), t, font=f, fill="white", anchor="ma",
                   stroke_width=max(3, px // 14), stroke_fill="black")
        y += h + gap
    sh = lay.getchannel("A").filter(ImageFilter.GaussianBlur(6)).point(lambda v: int(v * 0.45))
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow.putalpha(sh)
    im.alpha_composite(shadow, (0, 3))
    im.alpha_composite(lay)
    assert Y0 <= top and top + tot <= Y1, (top, top + tot)
    return top, top + tot


def box_text(im: Image.Image, blocks: list[tuple[str, int]], cy: int, gap: int = 30) -> None:
    """Текст на тёмной полупрозрачной плашке (стиль TikTok «фон»), по центру."""
    sized = []
    for txt, px in blocks:
        ls = txt.split("\n")
        sized.append((ls, fit(ls, px, X1 - X0 - 70)))
    hs = [len(ls) * int(px * 1.2) for ls, px in sized]
    tw = max(font(px).getlength(t) for ls, px in sized for t in ls)
    tot = sum(hs) + gap * (len(sized) - 1)
    pad_x, pad_y = 34, 26
    bx0, bx1 = W // 2 - tw / 2 - pad_x, W // 2 + tw / 2 + pad_x
    by0 = cy - tot // 2 - pad_y
    by1 = by0 + tot + 2 * pad_y
    assert X0 - 10 <= bx0 and bx1 <= X1 + 10 and Y0 <= by0 and by1 <= Y1, (bx0, bx1, by0, by1)
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=30, fill=(38, 38, 38, 215))
    y = by0 + pad_y
    for (ls, px), h in zip(sized, hs):
        f = font(px)
        for i, t in enumerate(ls):
            d.text((W // 2, y + i * int(px * 1.2)), t, font=f, fill="white", anchor="ma")
        y += h + gap
    im.alpha_composite(lay)


SHOTS = {"Nvidia asset page": ("Nvidia asset page.png", "Nvidia asset page_dark.png"),
         "Tesla asset page": ("Tesla asset.png", "Tesla asset page_dark.png"),
         "Trending assets": ("Trending assets.png", "Trending assets_dark.png")}


@functools.lru_cache(maxsize=None)
def shot(name: str, dark: bool) -> Image.Image:
    im, _ = strip(Image.open(SHOT / SHOTS[name][dark]))
    return im.convert("RGB")


def s4(dark: bool, rng: random.Random, asset: str = "Nvidia asset page") -> Image.Image:
    im = shot(asset, dark)
    s = W / im.width
    im = im.resize((W, round(im.height * s)), Image.LANCZOS)
    a = np.array(im)
    blue = (np.abs(a.astype(np.int16) - [31, 103, 247]).max(2) < 30)
    ys, xs = np.where(blue[int(a.shape[0] * 0.8):])
    ys = ys + int(a.shape[0] * 0.8)
    lx0, lx1, ly0, ly1 = xs.min(), xs.max(), ys.min(), ys.max()
    bottom = min(im.height, ly1 + rng.randint(70, 110))
    im = im.crop((0, bottom - H, W, bottom))
    ly0, ly1 = ly0 - (bottom - H), ly1 - (bottom - H)
    sx0, sx1 = W - lx1, W - lx0                               # Short — зеркально Long
    out = im.convert("RGBA")
    d = ImageDraw.Draw(out)
    for x0, x1 in ((sx0, sx1), (lx0, lx1)):
        d.ellipse((x0 - 16, ly0 - 22, x1 + 16, ly1 + 22), outline=(226, 28, 28), width=9)
    box_text(out, [(T4, 50)], cy=int(H * rng.uniform(0.44, 0.52)))
    return out


def s5(dark: bool, rng: random.Random) -> Image.Image:
    im = shot("Trending assets", dark)
    s = W / im.width
    im = im.resize((W, round(im.height * s)), Image.LANCZOS)
    y = rng.randint(int(im.height * 0.035), int(im.height * 0.06))
    out = im.crop((0, y, W, y + H)).convert("RGBA")
    logo = Image.open(LOGO).convert("RGBA").resize((210, 210), Image.LANCZOS)
    out.alpha_composite(logo, (W - 210 - 22, 140))
    box_text(out, [(T5[0], 46), (T5[1], 46)], cy=int(H * rng.uniform(0.50, 0.56)))
    return out


def make(k: int, seed: int = 23810, batch: bool = False) -> list[Image.Image]:
    rng = random.Random(seed + k)
    sel, lap, sofa = frames("Man_taking_mirror_selfie"), frames("Laptop_"), frames("Man_scrolling_phone_on_couch")
    pick = (lambda xs: rng.choice(xs)) if batch else (lambda xs: xs[k % len(xs)])
    dark = rng.random() < 0.5 if batch else k % 2 == 1
    asset = rng.choice(["Nvidia asset page", "Tesla asset page"]) if batch else "Nvidia asset page"
    sl = []
    im = cover(Image.open(pick(sel)), rng.uniform(1.0, 1.1), rng.uniform(0.4, 0.6), rng.uniform(0.2, 0.5)).convert("RGBA")
    stroke_text(im, [(T1[0], 66), (T1[1], 50)], cy=int(H * rng.uniform(0.54, 0.61)))
    sl.append(im)
    im = cover(Image.open(pick(lap)), rng.uniform(1.0, 1.08), rng.uniform(0.4, 0.6), rng.uniform(0.3, 0.6)).convert("RGBA")
    stroke_text(im, [(T2, 50)], cy=int(H * rng.uniform(0.63, 0.67)))
    sl.append(im)
    im = Image.open(pick(sofa))
    if batch and rng.random() < 0.5:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im = cover(im, rng.uniform(1.0, 1.08), rng.uniform(0.4, 0.6), rng.uniform(0.4, 0.7)).convert("RGBA")
    stroke_text(im, [(T3, 48)], cy=int(H * rng.uniform(0.19, 0.25)))
    sl.append(im)
    sl.append(s4(dark, rng, asset))
    sl.append(s5(dark, rng))
    return sl


def carousel(k: int, dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for i, im in enumerate(make(k), 1):
        p = dest / f"{i}.jpg"
        im.convert("RGB").save(p, quality=93)
        out.append(p)
    return out


def _job(args) -> int:
    mod, n, dest, pid = args
    m = __import__(mod)
    for i, im in enumerate(m.make(n, batch=True), 1):
        im.convert("RGB").save(Path(dest) / f"sort_{i}_{n}_{pid}.jpg", quality=94)
    return n


def run_batch(mod: str, pid: str, total: int, names: list[str], per: int = 500, jobs: int = 12) -> list[Path]:
    """total каруселей → raw по частям → PUB → output/<name>; names — имена папок по частям."""
    raws = []
    tasks = []
    for p in range(math.ceil(total / per)):
        raw = ROOT / "output" / "_work" / pid / f"raw_{names[p]}"
        raw.mkdir(parents=True, exist_ok=True)
        raws.append(raw)
        for n in range(p * per + 1, min(total, (p + 1) * per) + 1):
            if not (raw / f"sort_5_{n}_{pid}.jpg").exists():
                tasks.append((mod, n, str(raw), pid))
    print(pid, "собрать:", len(tasks), flush=True)
    with ProcessPoolExecutor(jobs) as ex:
        for i, _ in enumerate(ex.map(_job, tasks, chunksize=4), 1):
            if i % 100 == 0:
                print(f"  {pid} {i}/{len(tasks)}", flush=True)
    outs = []
    for raw, name in zip(raws, names):
        dest = ROOT / "output" / name
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
        outs.append(dest)
    return outs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    a = ap.parse_args()
    if a.batch:
        names = [f"2381_tradealpha_{CODE}_TT_carousel_500_p{p + 1}" for p in range(math.ceil(a.batch / 500))]
        print(run_batch("build_2381_trade_alpha", "2381", a.batch, names))
    if a.test:
        base = ROOT / "output" / "2381_test"
        rows = []
        for k in range(3):
            rows.append(carousel(k, base / f"{k + 1}"))
        th = 480
        S = Image.new("RGB", (5 * 360, 3 * th), "white")
        for r, ps in enumerate(rows):
            for c, p in enumerate(ps):
                S.paste(Image.open(p).resize((360, th)), (c * 360, r * th))
        S.save(base / "sheet.jpg", quality=88)
        print(base)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
