#!/usr/bin/env python3
"""1661 Drops ear v2 — та же формула (хук «whimsical websites to train your ear», 4 сайта, Drops вторым, скрин + описание
ТЗ дословно, музыкальные предметы на обложке), но другой вид: скрапбук как у рефа @cowsites — бумага, рукописный шрифт,
скрин вклеен фото на скотч, без неба/воды и без iMac. План, приёмка, видео и звук — из build_drops_ear.py.

  python build_drops_ear_v2.py --test -n 4                  # карусели → output/_work/drops_ear_v2/test
  python build_drops_ear_v2.py --test -n 3 --video          # видео
  python build_drops_ear_v2.py -n 100 --out output/1661_drops_ear_v2_TT_100
  python build_drops_ear_v2.py -n 100 --video --out output/1661_drops_ear_v2_YT_100
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import os  # noqa: E402
import socket  # noqa: E402
from core import hw  # noqa: E402
hw.install()
import build_drops_ear as E  # noqa: E402
B, V = E.B, E.V

WORK = ROOT / "output" / "_work" / "drops_ear_v2"
PAPER = WORK / "paper"


def _arg(name: str) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


# --slice "1,2,3/4": собирать только ролики с i % 4 из списка (делёж ПК/ноутбук); уже готовые файлы пропускаются.
SLICE = _arg("--slice")
if SLICE:
    k = sys.argv.index("--slice")
    del sys.argv[k:k + 2]
if "--thr" not in sys.argv:
    sys.argv += ["--thr", "-1"]          # без проверки схожести (повторное ТЗ, правило 24.11)
OUT = Path(_arg("--out")) if _arg("--out") else None
_local = os.environ.get("FARM_LOCAL_WORK")
E.WORK = (Path(_local) / "drops_ear_v2" if _local else WORK) / f"{OUT.name if OUT else 'test'}_{socket.gethostname()}"
_plan0 = E.plan


def _plan(n: int, video: bool, seed: int) -> list[dict]:
    jobs = _plan0(n, video, seed)
    if SLICE:
        ks, m = SLICE.split("/")
        jobs = [j for j in jobs if j["i"] % int(m) in {int(x) for x in ks.split(",")}]
    if OUT:
        jobs = [j for j in jobs if not ((f := OUT / (f"drops_ear_yt_{j['i']:03d}_1.mp4" if video else f"sort_5_{j['i']}_1.jpg")).exists() and f.stat().st_size > 10_000)]
    return jobs


E.plan = _plan
HAND = ROOT / "fonts" / "hand"
FONTS = {"gaegu": (HAND / "Gaegu-Bold.ttf", HAND / "Gaegu-Regular.ttf"),
         "patrick": (HAND / "PatrickHand-Regular.ttf", HAND / "PatrickHand-Regular.ttf")}
INK = (38, 36, 34, 255)
TINTS = {"cream": (246, 241, 230), "white": (250, 249, 245), "blush": (249, 236, 234), "mist": (236, 241, 246),
         "sage": (238, 242, 232), "butter": (250, 244, 222)}


def make_paper() -> None:
    PAPER.mkdir(parents=True, exist_ok=True)
    for name, rgb in TINTS.items():
        f = PAPER / f"{name}.jpg"
        if f.exists():
            continue
        rng = np.random.default_rng(len(name))
        h, w = 2200, 1650
        base = np.ones((h, w, 3), np.float32) * np.array(rgb, np.float32)
        grain = rng.normal(0, 4.0, (h, w, 1))
        fib = np.asarray(Image.fromarray(rng.normal(128, 40, (h // 4, w // 4)).clip(0, 255).astype(np.uint8))
                         .resize((w, h), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(6)), np.float32)
        base += grain + (fib[..., None] - 128) * 0.05
        Image.fromarray(base.clip(0, 255).astype(np.uint8)).save(f, quality=95)


make_paper()
B.BG = V.BG = PAPER
B.PALETTES.update({k: dict(B.PALETTES["pink"], font=k) for k in FONTS})
B.bg_palettes = V.palettes = lambda bg: list(FONTS)


def font(bold: bool, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS[B.PAL["font"]][0 if bold else 1]), px)


def wrap(text: str, f, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w
    return out + [cur] if cur else out


def lines_block(im: Image.Image, lines: list[str], f, y: int, cx: int, lh: int) -> tuple:
    d = ImageDraw.Draw(im)
    x0, x1 = 10 ** 6, 0
    for ln in lines:
        w = f.getlength(ln)
        d.text((cx, y), ln, font=f, fill=INK, anchor="ma")
        x0, x1 = min(x0, cx - w / 2), max(x1, cx + w / 2)
        y += lh
    return (int(x0), y - len(lines) * lh, int(x1) + 1, y - lh + f.size + 4), y


def photo(shot: Path, width: int, rng: random.Random) -> Image.Image:
    """Скрин как вклеенное фото: белая рамка, лёгкий наклон, тень, две полоски скотча."""
    im = Image.open(shot).convert("RGB")
    im = ImageOps.fit(im, (width, round(width * rng.choice([0.62, 0.66, 0.7]))), Image.Resampling.LANCZOS)
    bd = rng.choice([0, 10, 14])
    fr = Image.new("RGBA", (im.width + 2 * bd, im.height + 2 * bd), (255, 255, 255, 255))
    fr.paste(im, (bd, bd))
    m = 80
    canvas = Image.new("RGBA", (fr.width + 2 * m, fr.height + 2 * m), (0, 0, 0, 0))
    canvas.alpha_composite(fr, (m, m))
    tape = Image.new("RGBA", (160, 46), (238, 228, 204, 175))
    for sx, ang in ((0.0, 35), (1.0, -35)):
        t = tape.rotate(ang + rng.uniform(-8, 8), Image.Resampling.BICUBIC, expand=True)
        canvas.alpha_composite(t, (m + round(fr.width * sx) - t.width // 2, m - t.height // 2))
    fr = canvas.crop(canvas.getbbox())
    fr = fr.rotate(rng.uniform(-2.5, 2.5), Image.Resampling.BICUBIC, expand=True)
    sh, p = B.shadowed(fr, blur=14, opacity=0.25, offset=(0, 8))
    return sh


def zone(video: bool) -> tuple[int, int, int, int]:
    return (150, 930, 210, 1530) if video else (190, 890, 92, 1116)


def slide_site(k: int, shot: Path, bg: Path, rng: random.Random, video: bool):
    W, H = (V.W, V.H) if video else (B.W, B.H)
    xl, xr, yt, yb = zone(video)
    im = E.background(bg, rng, video)
    key, domain, title, lines = E.SITES[k]
    s = 1.12 if video else 1.0
    cx = W // 2 + rng.randint(-10, 10)
    maxw = xr - xl - 20
    ft = font(True, round(rng.choice([62, 66, 70]) * s))
    fd = font(False, round(rng.choice([36, 38]) * s))
    lh = round(fd.size * 1.32)
    desc = " ".join(lines)
    top_txt, rest = (lines[0], " ".join(lines[1:])) if len(lines) > 1 else (desc, "")
    y = yt + rng.randint(10, 40) + (60 if video else 0)
    b1, y = lines_block(im, [domain], ft, y, cx, round(ft.size * 1.2))
    b2, y = lines_block(im, wrap(top_txt, fd, maxw), fd, y + 8, cx, lh)
    rest_l = wrap(rest, fd, maxw) if rest else []
    pw = round(rng.choice([800, 840, 880]) * (1.0 if not video else 1.05))
    prng = random.Random(rng.random())
    while True:
        ph = photo(shot, pw, prng)
        need = ph.height + 10 + len(rest_l) * lh
        if y + need <= yb - 6 or pw <= 520:
            break
        pw -= 40
        prng = random.Random(pw)
    gap = max(0, (yb - y - need) // 2)
    py = y + min(gap, 40)
    im.alpha_composite(ph, ((W - ph.width) // 2 + rng.randint(-12, 12), py))
    y = py + ph.height + 4
    boxes = [b1, b2]
    if rest_l:
        b3, y = lines_block(im, rest_l, fd, y, cx, lh)
        boxes.append(b3)
    return im.convert("RGB"), boxes


def cover(bg: Path, rng: random.Random, video: bool, objs: list[Path]):
    W, H = (V.W, V.H) if video else (B.W, B.H)
    im = E.background(bg, rng, video)
    s = 1.15 if video else 1.0
    fb, fr = font(True, round(96 * s)), font(False, round(90 * s))
    words = ["whimsical", "websites to", "train your", "ear"]
    lh = round(fr.size * 1.22)
    y = (H - lh * 4) // 2 + rng.randint(-30, 30)
    cx = W // 2 + rng.randint(-10, 10)
    d = ImageDraw.Draw(im)
    x0, x1 = W, 0
    for i, w in enumerate(words):
        f = fb if i == 0 else fr
        d.text((cx, y + i * lh), w, font=f, fill=INK, anchor="ma")
        x0, x1 = min(x0, cx - f.getlength(w) / 2), max(x1, cx + f.getlength(w) / 2)
    box = (int(x0), y, int(x1) + 1, y + lh * 3 + fr.size + 8)
    E.place_objects(im, rng, objs, box, video)
    return im.convert("RGB"), [box]


E.cover = cover
E.slide_site = slide_site

if __name__ == "__main__":
    raise SystemExit(E.main())
