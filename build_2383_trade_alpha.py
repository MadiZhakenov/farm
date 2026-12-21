"""POST-2383 Trade Alpha «I deleted 12 trading apps. Kept these 4» — карусель 5 слайдов 3:4 (1080×1440).

s1 стол сверху + хук, s2 X поверх машины, s3 Reddit + TradingView поверх парня за ноутбуком,
s4 скрин Crypto (без «×») + лого alpha поверх ночной улицы + промокод TRADER, s5 телефон на красном столе.
Карина 15.12: без «×» и «20x» в тексте, без «столько денег за столько времени».
  python build_2383_trade_alpha.py --test           → output/2383_test/<k>/1..5.jpg + лист
"""
from __future__ import annotations

import argparse
import functools
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2381_trade_alpha as B  # noqa: E402
from core.strip_x import strip  # noqa: E402

W, H = B.W, B.H
FLOW = ROOT / "downloads" / "flow_1650"
SHOT = ROOT / "downloads" / "2383" / "shot" / "x"
ICON = ROOT / "assets" / "trade_icons"
CODE = "TRADER"

T1 = "I deleted 12 trading apps.\nKept these 4"
T2 = "X — for the news. Earnings,\na CEO's post, a new rule:\nnews like this can push\na stock's price up or down fast"
T3a = "Reddit — to see what other\ntraders are talking about."
T3b = "TradingView — to see how\na price has moved over\na day, a month, a year"
T4 = ("Trade Alpha —\nfor trading with leverage.",
      "Leverage means a small deposit\nopens a bigger position,\nso every price move hits harder.",
      f"Use code {CODE}")
T5 = "The other 8?\nOpened them once"


def frames(key: str) -> list[Path]:
    return sorted(FLOW.glob(f"{key}*.jpg"))


def icon(name: str, px: int) -> Image.Image:
    im = Image.open(ICON / f"{name}.png").convert("RGBA").resize((px, px), Image.LANCZOS)
    if name.startswith("alpha"):
        return im
    return im


def paste_shadow(base: Image.Image, im: Image.Image, xy: tuple[int, int], blur: int = 14, op: float = 0.45) -> None:
    a = im.getchannel("A").point(lambda v: int(v * op))
    sh = Image.new("RGBA", (im.width + 4 * blur, im.height + 4 * blur), (0, 0, 0, 0))
    blk = Image.new("RGBA", im.size, (0, 0, 0, 255))
    blk.putalpha(a)
    sh.alpha_composite(blk, (2 * blur, 2 * blur))
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(sh, (xy[0] - 2 * blur, xy[1] - 2 * blur + 6))
    base.alpha_composite(im, xy)


def rounded(im: Image.Image, r: int) -> Image.Image:
    im = im.convert("RGBA")
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=r, fill=255)
    im.putalpha(m)
    return im


@functools.lru_cache(maxsize=None)
def crypto(dark: bool, width: int) -> Image.Image:
    p = SHOT / ("Crypto selection_dark.png" if dark else "Crypto selection_light.png")
    im, _ = strip(Image.open(p))
    im = im.convert("RGB")
    im = im.crop((0, int(im.height * 0.075), im.width, int(im.height * 0.5)))
    s = width / im.width
    return rounded(im.resize((width, round(im.height * s)), Image.LANCZOS), 26)


def make(k: int, seed: int = 23830, batch: bool = False) -> list[Image.Image]:
    rng = random.Random(seed + k)
    pick = (lambda xs: rng.choice(xs)) if batch else (lambda xs: xs[k % len(xs)])

    def bg(xs: list[Path], flip: bool, z: float, cy: tuple[float, float]) -> Image.Image:
        im = Image.open(pick(xs))
        if flip and batch and rng.random() < 0.5:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        return B.cover(im, rng.uniform(1.0, z), rng.uniform(0.4, 0.6) if batch else 0.5, rng.uniform(*cy)).convert("RGBA")

    desk, car, man = frames("Black_desk"), frames("Grey_hatchback"), frames("Man_viewing_trading_chart")
    street, red = frames("Cars_in_traffic"), frames("Black_iPhone_on_red_table")
    sl = []
    # s1 — хук в пустой верхней трети стола
    im = bg(desk, True, 1.08, (0.0, 0.3))
    B.stroke_text(im, [(T1, 58)], cy=int(H * rng.uniform(0.2, 0.26)))
    sl.append(im)
    # s2 — X по центру, текст под ним
    im = bg(car, True, 1.08, (0.3, 0.6))
    ic = icon("x", 150)
    iy = int(H * rng.uniform(0.2, 0.25))
    paste_shadow(im, ic, (W // 2 - 75, iy))
    B.stroke_text(im, [(T2, 46)], cy=iy + 150 + 40 + 110)
    sl.append(im)
    # s3 — Reddit сверху, TradingView ниже
    im = bg(man, False, 1.08, (0.3, 0.6))
    y = int(H * rng.uniform(0.07, 0.09))
    paste_shadow(im, icon("reddit", 140), (W // 2 - 70, y))
    _, yb = B.stroke_text(im, [(T3a, 44)], cy=y + 140 + 20 + 52)
    y2 = yb + int(H * rng.uniform(0.07, 0.1))
    paste_shadow(im, icon("tradingview", 140), (W // 2 - 70, y2))
    B.stroke_text(im, [(T3b, 44)], cy=y2 + 140 + 20 + 78)
    sl.append(im)
    # s4 — скрин Crypto + лого alpha, текст + промокод
    im = bg(street, True, 1.08, (0.3, 0.6))
    sw = 520
    sc = crypto((rng.random() < 0.6) if batch else (k % 2 == 0), sw)
    sx, sy = W // 2 - sw // 2 - 30, int(H * 0.065)
    paste_shadow(im, sc, (sx, sy), blur=18, op=0.6)
    paste_shadow(im, icon("alpha_blue", 150), (sx + sw - 40, sy + 14))
    B.box_text(im, [(T4[0], 44), (T4[1], 40), (T4[2], 48)], cy=sy + sc.height + 40 + 190, gap=22)
    sl.append(im)
    # s5 — красный стол, текст над телефоном
    im = bg(red, False, 1.08, (0.3, 0.6))
    B.stroke_text(im, [(T5, 58)], cy=int(H * rng.uniform(0.3, 0.34)))
    sl.append(im)
    return sl


def carousel(k: int, dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for i, im in enumerate(make(k), 1):
        p = dest / f"{i}.jpg"
        im.convert("RGB").save(p, quality=93)
        out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    a = ap.parse_args()
    if a.batch:
        names = [f"2383_tradealpha_{CODE}_TT_carousel_500_p{p + 1}" for p in range(math.ceil(a.batch / 500))]
        print(B.run_batch("build_2383_trade_alpha", "2383", a.batch, names))
    if a.test:
        base = ROOT / "output" / "2383_test"
        rows = [carousel(k, base / f"{k + 1}") for k in range(3)]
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
