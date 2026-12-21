"""Яндекс «ES YA»: слова Егора с временем (vocals.wav, whisper-large-v3-turbo по словам + уточнение по огибающей голоса)
и общие мелочи для типографики концепций (шрифты YS, спрайты слов RGBA → torch, наложение срезом).

Время — ИСХОДНИКА (= vocals.wav). В ролике основы фраза Н/Г идёт с P.t_find, Ф — с P.t_out (см. es_ya_core.build_audio):
    base_t(src_t, P)  →  время основы.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
DEV = torch.device("cuda")
W, H = 1080, 1920
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (16, 16, 18), (255, 255, 255)

# фраза: Х О П Н Г Ф; (слово как на экране, начало, конец) — время исходника
WORDS = {
    "X": [("Ребята,", 0.21, 0.80), ("для", 0.86, 1.02), ("тех,", 1.04, 1.36), ("кто", 1.38, 1.46), ("думает,", 1.46, 2.10),
          ("что", 2.22, 2.52), ("ИИ", 2.64, 2.95), ("это", 2.95, 3.12), ("сложно,", 3.12, 3.85), ("мы", 3.92, 4.40),
          ("вместе", 4.46, 5.10), ("с", 5.12, 5.30), ("Яндекс", 5.30, 5.62), ("Поиском", 5.62, 6.10), ("подготовили", 6.12, 7.08),
          ("курс", 7.12, 7.50), ("по", 7.52, 7.75), ("работе", 7.80, 8.46), ("с", 8.48, 8.60), ("искусственным", 8.62, 9.08),
          ("интеллектом.", 9.08, 9.80), ("Погнали!", 10.08, 10.48)],
    "O": [("Берём", 11.38, 11.72), ("телефон,", 11.72, 12.45), ("открываем", 12.52, 13.10), ("ya.ru.", 13.12, 13.90),
          ("Попадаем", 14.00, 14.62), ("на", 14.64, 14.74), ("главную", 14.74, 14.96), ("страницу", 14.96, 15.34),
          ("Яндекс", 15.34, 15.70), ("Поиска.", 15.72, 16.20)],
    "P": [("Теперь", 16.36, 16.62), ("в", 16.62, 16.80), ("поисковой", 16.82, 17.22), ("строке", 17.24, 17.55), ("пишем", 17.56, 17.92),
          ("вопрос,", 17.94, 18.44), ("на", 18.46, 18.64), ("который", 18.66, 18.92), ("хотим", 18.94, 19.20), ("получить", 19.22, 19.48),
          ("ответ.", 19.50, 19.95), ("Например,", 20.15, 20.55)],
    "N": [("Нажимаем", 26.24, 26.58), ("кнопку", 26.58, 26.88), ("«Найти».", 26.92, 27.52)],
    "G": [("Всё,", 28.26, 28.90), ("нейросеть", 28.98, 29.42), ("выдаёт", 29.42, 29.62), ("готовый", 29.62, 29.96), ("ответ", 29.96, 30.22),
          ("прямо", 30.22, 30.80), ("под", 30.84, 31.20), ("поисковой", 31.24, 31.58), ("строкой.", 31.60, 31.95)],
    "F": [("Поздравляю,", 32.55, 33.40), ("теперь", 33.42, 33.74), ("вы", 33.76, 33.94), ("умеете", 33.96, 34.28),
          ("пользоваться", 34.30, 34.93), ("ИИ!", 35.08, 35.45)],
}


def base_t(src_t: float, P) -> float:
    """Время исходника (голос) → время основы es_ya_core (Н/Г сдвинуты к P.t_find, Ф к P.t_out)."""
    if src_t < 25.0:
        return src_t
    if src_t < 32.3:
        return P.t_find + (src_t - 26.0)
    return P.t_out + (src_t - 32.4)


def words_base(P) -> list[tuple[str, str, float, float]]:
    """[(фраза, слово, t0, t1)] во времени основы."""
    return [(k, w, base_t(a, P), base_t(b, P)) for k, ws in WORDS.items() for w, a, b in ws]


# ---------- шрифты и спрайты ----------
_fonts: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    k = (name, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)
    return _fonts[k]


def text_w(s: str, f: ImageFont.FreeTypeFont) -> int:
    return int(round(f.getlength(s)))


def to_t(img: Image.Image) -> torch.Tensor:
    """RGBA PIL → torch half cuda H×W×4 с ПРЕДУМНОЖЕННЫМ цветом (rgb*a, a) 0..1."""
    a = torch.from_numpy(np.asarray(img.convert("RGBA"))).to(DEV).half() / 255
    a[..., :3] *= a[..., 3:4]
    return a


def blend(fr: torch.Tensor, spr: torch.Tensor, x: int, y: int, alpha: float = 1.0) -> torch.Tensor:
    """Наложение предумноженного спрайта (h×w×4, 0..1) на кадр fr (H×W×3 half 0..255) в точку x,y (лев. верх), срезом."""
    h, w = spr.shape[:2]
    y0, y1, x0, x1 = max(0, y), min(fr.shape[0], y + h), max(0, x), min(fr.shape[1], x + w)
    if y0 >= y1 or x0 >= x1 or alpha <= 0.003:
        return fr
    s = spr[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:4] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + s[..., :3] * (255 * alpha)
    return fr


def scaled(spr: torch.Tensor, k: float) -> torch.Tensor:
    if abs(k - 1) < 0.01:
        return spr
    h, w = spr.shape[:2]
    hh, ww = max(2, int(round(h * k))), max(2, int(round(w * k)))
    return F.interpolate(spr.permute(2, 0, 1)[None].float(), size=(hh, ww), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


def blend_c(fr: torch.Tensor, spr: torch.Tensor, cx: float, cy: float, k: float = 1.0, alpha: float = 1.0) -> torch.Tensor:
    """Наложение по центру (cx, cy) с масштабом k."""
    s = scaled(spr, k)
    return blend(fr, s, int(round(cx - s.shape[1] / 2)), int(round(cy - s.shape[0] / 2)), alpha)


def word_sprite(s: str, size: int, fill=WHT, box=None, fname: str = "display-heavy", stroke: int = 0, stroke_fill=BLK,
                shadow: bool = True, pad_x: int = 22, pad_y: int = 10, radius: int = 18) -> Image.Image:
    """Слово как RGBA: плашка box (цвет или None), текст fill, мягкая тень (если без плашки и без обводки)."""
    f = font(fname, size)
    asc, desc = f.getmetrics()
    tw = text_w(s, f)
    m = 30
    bw, bh = tw + (2 * pad_x if box else 0) + 2 * stroke, asc + desc + (2 * pad_y if box else 0) + 2 * stroke
    img = Image.new("RGBA", (bw + 2 * m, bh + 2 * m), (0, 0, 0, 0))
    tx, ty = m + (pad_x if box else 0) + stroke, m + (pad_y if box else 0) + stroke
    if box:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([m, m + 8, m + bw, m + bh + 8], radius, fill=(0, 0, 0, 110))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(12)))
        ImageDraw.Draw(img).rounded_rectangle([m, m, m + bw, m + bh], radius, fill=tuple(box) + (255,))
    elif shadow and not stroke:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((tx + 3, ty + 6), s, font=f, fill=(0, 0, 0, 170))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(img)
    d.text((tx, ty), s, font=f, fill=tuple(fill) + (255,), stroke_width=stroke, stroke_fill=tuple(stroke_fill) + (255,) if stroke else None)
    return img


def ease_out_back(x: float, s: float = 1.7) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ease_in(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x ** 3


def pick_var(a: dict, n_hint: int = 0) -> int:
    """Номер варианта ролика: ES_YA_VAR / a['var'] / по хэшу вопроса."""
    import hashlib
    import os
    if os.environ.get("ES_YA_VAR"):
        return int(os.environ["ES_YA_VAR"])
    if "var" in a:
        return int(a["var"])
    return int(hashlib.md5(a["q"].encode("utf-8")).hexdigest(), 16) % 997
