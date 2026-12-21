"""Промокод-купон для 2521/2522 (Матрёшка TOPCHIK / Vibe City VAMOOO): цветной купон в фирменных цветах игры,
🎁 + «ПРОМОКОД» + крупный код, выпрыгивает и по нему пробегает блик. Не белая плашка (юзер 18.12) — дизайн-элемент.

badge_seq(game) → (шаблон PNG-кадров для ffmpeg `-framerate 30 -i`, ширина, высота, сдвиг центра купона по y).
Кадры: 0–9 выпрыгивание, блик на 14-м и далее каждые 2,5 с; после последнего кадра overlay держит его сам.
"""
from __future__ import annotations

import functools
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import matreshka_rp as R  # noqa: E402

FPS = 30
SS = 3
CW, CH = 540, 100                      # купон
MG = 44                                # поле под свечение/тень
BW, BH = CW + 2 * MG, CH + 2 * MG
LEFT = 124                             # левая часть (🎁) до линии отрыва
NFR = 210                              # 7 с анимации
F_LABEL = ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"

STYLE = {
    "matr": dict(c0=(176, 92, 255), c1=(92, 84, 242), glow=(150, 90, 255), label="ПРОМОКОД", code="TOPCHIK"),
    "vibe": dict(c0=(255, 150, 20), c1=(255, 56, 52), glow=(255, 96, 30), label="CÓDIGO", code="VAMOOO"),
}


@functools.lru_cache(maxsize=None)
def _font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


def _shape_mask() -> Image.Image:
    """Альфа купона ×SS: скруглённый прямоугольник с вырезами-полукругами на линии отрыва."""
    k = SS
    m = Image.new("L", (CW * k, CH * k), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, CW * k - 1, CH * k - 1), 22 * k, fill=255)
    r = 13 * k
    for cy in (0, CH * k):
        d.ellipse((LEFT * k - r, cy - r, LEFT * k + r, cy + r), fill=0)
    return m


@functools.lru_cache(maxsize=None)
def coupon(game: str) -> Image.Image:
    """Статичный купон BW×BH (RGBA) со свечением и тенью."""
    st = STYLE[game]
    k = SS
    m = _shape_mask()
    # заливка: диагональный градиент + блик сверху
    xx = np.linspace(0, 1, CW * k)[None, :]
    yy = np.linspace(0, 1, CH * k)[:, None]
    t = np.clip(0.75 * xx + 0.25 * yy, 0, 1)[..., None]
    rgb = np.array(st["c0"]) * (1 - t) + np.array(st["c1"]) * t
    hl = np.clip(1 - yy / 0.55, 0, 1)[..., None] ** 1.6 * 0.20
    rgb = rgb * (1 - hl) + 255 * hl
    body = Image.fromarray(np.dstack([rgb.astype(np.uint8), np.asarray(m)]), "RGBA")
    d = ImageDraw.Draw(body)
    # тонкая светлая обводка внутри
    ol = Image.new("L", m.size, 0)
    ImageDraw.Draw(ol).rounded_rectangle((k, k, CW * k - 1 - k, CH * k - 1 - k), 21 * k, outline=255, width=2 * k)
    ol = Image.fromarray((np.asarray(ol).astype(np.float32) * (np.asarray(m) / 255) * 0.30).astype(np.uint8))
    body.alpha_composite(Image.merge("RGBA", (*(Image.new("L", m.size, 255),) * 3, ol)))
    # линия отрыва (пунктир)
    y = 20 * k
    while y < (CH - 20) * k:
        d.line((LEFT * k, y, LEFT * k, min(y + 8 * k, (CH - 20) * k)), fill=(255, 255, 255, 120), width=3 * k)
        y += 15 * k
    body = body.resize((CW, CH), Image.Resampling.LANCZOS)
    # текст и 🎁
    em = R.emoji_img("🎁", 58)
    body.alpha_composite(em, ((LEFT - em.width) // 2, (CH - em.height) // 2))
    fl = _font(str(F_LABEL), 19)
    fc = _font(str(R.F_BLACK), 52)
    cx = LEFT + (CW - LEFT) / 2
    lab = st["label"]
    sp = 4.0
    lw = sum(fl.getlength(c) for c in lab) + sp * (len(lab) - 1)
    tl = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    dt = ImageDraw.Draw(tl)
    x = cx - lw / 2
    for c in lab:
        dt.text((x, 30), c, font=fl, anchor="ls", fill=(255, 255, 255, 215))
        x += fl.getlength(c) + sp
    sh = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((cx, 78 + 3), st["code"], font=fc, anchor="ms", fill=(0, 0, 0, 120))
    tl.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3)))
    dt.text((cx, 78), st["code"], font=fc, anchor="ms", fill=(255, 255, 255, 255))
    body.alpha_composite(tl)
    # свечение + тень
    out = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    a = body.getchannel("A")
    glow = Image.new("RGBA", (BW, BH), (*st["glow"], 0))
    ga = Image.new("L", (BW, BH), 0)
    ga.paste(a, (MG, MG))
    glow.putalpha(ga.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.75)))
    shad = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    sa = Image.new("L", (BW, BH), 0)
    sa.paste(a, (MG, MG + 8))
    shad.putalpha(sa.filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.55)))
    out.alpha_composite(shad)
    out.alpha_composite(glow)
    out.alpha_composite(body, (MG, MG))
    return out


def _ease_back(p: float) -> float:
    c1 = 1.7
    return 1 + (c1 + 1) * (p - 1) ** 3 + c1 * (p - 1) ** 2


def frame(game: str, f: int) -> Image.Image:
    base = coupon(game)
    img = base
    # блик: косая светлая полоса по купону (кадры 14–31, потом каждые 75)
    ph = f - 14
    if ph >= 0 and ph % 75 < 18:
        p = (ph % 75) / 17
        img = base.copy()
        xs = np.arange(BW)[None, :] + 0.45 * np.arange(BH)[:, None]
        c = -120 + p * (BW + 240)
        band = np.clip(1 - np.abs(xs - c) / 46, 0, 1) ** 1.5 * 0.42
        body_a = np.zeros((BH, BW), np.float32)
        body_a[MG:MG + CH, MG:MG + CW] = np.asarray(coupon_alpha(game), np.float32) / 255
        al = (band * body_a * 255).astype(np.uint8)
        img.alpha_composite(Image.merge("RGBA", (*(Image.new("L", (BW, BH), 255),) * 3, Image.fromarray(al))))
    if f < 10:                                                         # выпрыгивание
        p = (f + 1) / 10
        s = 0.62 + 0.38 * _ease_back(p)
        sm = img.resize((max(1, round(BW * s)), max(1, round(BH * s))), Image.Resampling.BICUBIC)
        a = np.asarray(sm).copy()
        a[..., 3] = (a[..., 3] * min(1.0, p * 1.7)).astype(np.uint8)
        img = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
        img.alpha_composite(Image.fromarray(a, "RGBA"), ((BW - sm.width) // 2, (BH - sm.height) // 2))
    return img


@functools.lru_cache(maxsize=None)
def coupon_alpha(game: str) -> Image.Image:
    return _shape_mask().resize((CW, CH), Image.Resampling.LANCZOS)


def badge_seq(game: str) -> tuple[str, int, int]:
    """PNG-кадры купона (один раз на игру) → (шаблон пути для ffmpeg, BW, BH)."""
    d = ROOT / "output" / "_work" / "2521" / "badge" / game
    last = d / f"{NFR - 1:03d}.png"
    if not last.exists():
        d.mkdir(parents=True, exist_ok=True)
        for f in range(NFR):
            frame(game, f).save(d / f"{f:03d}.png", compress_level=1)
    return str(d / "%03d.png"), BW, BH


def bbox_ok(cx: int, cy: int) -> bool:
    """Купон (без свечения) внутри безопасной зоны 9:16: x 140–940, y 200–1540."""
    return 140 <= cx - CW // 2 and cx + CW // 2 <= 940 and 200 <= cy - CH // 2 and cy + CH // 2 <= 1540


if __name__ == "__main__":
    for g in STYLE:
        badge_seq(g)
        frame(g, 20).save(ROOT / "output" / "_work" / "2521" / f"badge_{g}.png")
    print(math.pi and "ok")
