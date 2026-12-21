#!/usr/bin/env python3
"""1816 Vibe City v2 — те же 3 концепта, 5 визуальных стилей тайтла (рандом per video).

Стили тайтла:
  A stroke  — жёлтый #FFE000 + чёрная обводка, по центру (базовый v2)
  B pill    — жёлтый на тёмной полупрозрачной таблетке, по центру
  C left    — жёлтый + обводка, сдвинут влево (anchor x=120)
  D white   — белый текст + жёлтая обводка (инверсия), по центру
  E double  — жёлтый двойная обводка: узкая белая + широкая чёрная (pop)

Субтитры тоже жёлтые во всех вариантах.
Шрифт — рандомно Black ↔ ExtraBold.
Размер тайтла: 96–118 px.

  python build_1816_v2.py --test 10               # 10 тестов → output/_work/1816_v2/test
  python build_1816_v2.py --n 500 --jobs 6        # 3 × 500 TT + 500 YT = 3000
  python farm_jobs.py run --hosts ttshop --copies 2 build_1816_v2.py --n 500 --jobs 1
"""
from __future__ import annotations

import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1816 as B  # noqa: E402
import build_vibecity as V  # noqa: E402

ID2 = "1816_v2"
WORK2 = ROOT / "output" / "_work" / "1816_v2"
WORK2.mkdir(parents=True, exist_ok=True)

B.WORK = WORK2
V.WORK = WORK2
B.OLD_DIRS = []  # повторное ТЗ → без сравнения с v1 (правило 24.11)
B.ACC_MAX = 9999  # повторное ТЗ → без сравнения пар внутри v2 (правило 24.11)

YELLOW = (255, 224, 0)   # #FFE000
TITLE_PX = [96, 102, 108, 114, 118]
TITLE_DY = [-40, -24, -8, 8, 24, 40]
TITLE_STYLES = ["stroke", "pill", "glow", "white_yellow", "double"]


def _font(px: int, key: str = "black"):
    from functools import lru_cache
    from PIL import ImageFont
    path = V.FONT if key == "black" else V.FONT_B
    return ImageFont.truetype(str(path), px)


def _fit_text(text: str, px: int, max_w: int = 760, max_h: int = 220, font_key: str = "black"):
    """Возвращает (font, lines, asc, desc, adv, th, tw) подогнав px вниз если нужно."""
    while True:
        f = _font(px, font_key)
        lines = V.wrap([text], f, max_w)
        asc, desc = f.getmetrics()
        adv = round(px * 1.14)
        th = adv * (len(lines) - 1) + asc + desc
        tw = max(f.getlength(s) for s in lines)
        if (th <= max_h and tw <= max_w) or px <= 48:
            return f, lines, asc, desc, adv, th, tw
        px -= 2


def title_img_v2(text: str, px: int, dy: int, wy: int = B.WY,
                 style: str = "stroke", font_key: str = "black"):
    top_, bot_ = 200, wy - 20
    f, lines, asc, desc, adv, th, tw = _fit_text(text, px, max_h=bot_ - top_ - 8, font_key=font_key)
    y0 = top_ + (bot_ - top_ - th) // 2 + dy
    y0 = max(top_, min(bot_ - th, y0))

    img = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if style == "stroke":
        st = max(3, round(px * 0.09))
        for i, s in enumerate(lines):
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=YELLOW + (255,), stroke_width=st, stroke_fill=(0, 0, 0, 255))
        x0 = round(B.W / 2 - tw / 2)

    elif style == "pill":
        pad_x, pad_y = 32, 18
        # Рисуем полупрозрачную таблетку под текстом
        rx = round(tw / 2 + pad_x)
        ry = round(th / 2 + pad_y)
        cx, cy = B.W // 2, y0 + th // 2
        pill = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pill)
        r = min(ry, 48)
        pd.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=r,
                              fill=(0, 0, 0, 185))
        img = Image.alpha_composite(img, pill)
        d = ImageDraw.Draw(img)
        for i, s in enumerate(lines):
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=YELLOW + (255,))
        x0 = round(B.W / 2 - tw / 2)

    elif style == "glow":
        # жёлтое свечение вокруг белого текста: blur-копия жёлтым + белый поверх
        glow_layer = Image.new("RGBA", (B.W, B.H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        st_g = max(8, round(px * 0.18))
        for i, s in enumerate(lines):
            gd.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                    fill=YELLOW + (255,), stroke_width=st_g, stroke_fill=YELLOW + (255,))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(12))
        img = Image.alpha_composite(img, glow_layer)
        d = ImageDraw.Draw(img)
        for i, s in enumerate(lines):
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=(255, 255, 255, 255), stroke_width=max(2, round(px * 0.04)),
                   stroke_fill=(0, 0, 0, 200))
        x0 = round(B.W / 2 - tw / 2)

    elif style == "white_yellow":
        st_outer = max(5, round(px * 0.12))
        st_inner = max(2, round(px * 0.04))
        for i, s in enumerate(lines):
            # жёлтая широкая + белый текст
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=(255, 255, 255, 255), stroke_width=st_outer, stroke_fill=YELLOW + (255,))
        x0 = round(B.W / 2 - tw / 2)

    else:  # double
        st_outer = max(6, round(px * 0.11))
        st_inner = max(2, round(px * 0.03))
        for i, s in enumerate(lines):
            # широкая чёрная + узкая белая + жёлтый текст
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=YELLOW + (255,), stroke_width=st_outer, stroke_fill=(0, 0, 0, 255))
            d.text((B.W / 2, y0 + i * adv + asc), s, font=f, anchor="ms",
                   fill=YELLOW + (255,), stroke_width=st_inner, stroke_fill=(255, 255, 255, 220))
        x0 = round(B.W / 2 - tw / 2)

    return img, (x0, y0, x0 + round(tw), y0 + th)


# Monkey-patch: B.title_img теперь принимает style и font_key из плана
_orig_render = None


def title_img_dispatch(text: str, px: int, dy: int, wy: int = B.WY, **kw):
    style = kw.pop("title_style", "stroke")
    font_key = kw.pop("title_font", "black")
    return title_img_v2(text, px, dy, wy, style=style, font_key=font_key)


B.title_img = title_img_dispatch


# Субтитры: жёлтые с чёрной обводкой
_orig_sub_img = B.sub_img


def sub_img_v2(txt: str, px: int, off: int, wy: int = B.WY) -> Image.Image:
    _orig_text_png = V.text_png

    def text_png_yellow(lines, px_, top, fill=YELLOW, stroke=0.09, max_w=790, min_px=64):
        return _orig_text_png(lines, px_, top, fill=YELLOW, stroke=stroke, max_w=max_w, min_px=min_px)

    V.text_png = text_png_yellow
    result = _orig_sub_img(txt, px, off, wy)
    V.text_png = _orig_text_png
    return result


B.sub_img = sub_img_v2


# plan: добавляем title_style и title_font
_orig_plan = B.plan


def plan_v2(rng, sid: str, **kw):
    pp = _orig_plan(rng, sid, **kw)
    pp["title_px"] = rng.choice(TITLE_PX)
    pp["title_dy"] = rng.choice(TITLE_DY)
    pp["sub_px"] = rng.choice([74, 80, 86, 92])
    pp["sub_off"] = rng.choice([0, 22, 44])
    pp["title_style"] = rng.choice(TITLE_STYLES)
    pp["title_font"] = rng.choice(["black", "extrabold"])
    return pp


B.plan = plan_v2


# Выходные папки v2
def out_dir_v2(sid: str, tag: str, n: int) -> Path:
    return ROOT / "output" / f"1816_vibecity_{sid}_EBRABO_v2_{tag.upper()}_{n}"


B.out_dir = out_dir_v2
B.ID = ID2


def slots_of_v2(n: int) -> list:
    out = []
    for i in range(n):
        for sid in B.SETS:
            for tag in ("tt", "yt"):
                out.append((f"{sid}_{tag}_{i + 1:03d}", sid,
                             str(out_dir_v2(sid, tag, n) / f"vibecity_{sid}_{tag}_{i + 1:03d}_{ID2}.mp4")))
    return out


B.slots_of = slots_of_v2


if __name__ == "__main__":
    import argparse
    import shutil

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--run", default="1")
    a = ap.parse_args()

    if a.prep:
        B.prep()
        raise SystemExit(0)

    if a.test:
        out = WORK2 / "test"
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK2 / "acc_test", ignore_errors=True)
        out.mkdir(parents=True, exist_ok=True)
        sids = list(B.SETS)
        slots = [(f"test_{k + 1:02d}", sids[k % 3],
                  str(out / f"vibecity_test_{k + 1:02d}_{sids[k % 3]}_{ID2}.mp4"))
                 for k in range(a.test)]
        B.batch(slots, a.jobs, "test", test=True)
        V.qa_sheet(sorted(out.glob("*.mp4")), WORK2 / "test_qa.jpg")
        raise SystemExit(0)

    slots = slots_of_v2(a.n)
    n = B.batch(slots, a.jobs, a.run)
    raise SystemExit(0 if n == len(slots) else 1)
