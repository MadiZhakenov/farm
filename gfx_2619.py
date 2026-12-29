"""POST-2619 · графика продакшн-уровня (29.12, юзер: «промо плашку и тп гораздо качественнее, а то ширпотребно»).

Каждый элемент — короткая анимация (кадры PNG, кэш на диске) + последний кадр держится до конца показа:
  promo()    — промо-плашка: золотой блок «ПРОМОКОД / SWAGA» со скосом + тёмное стекло «50 000 рублей / + BMW M5…»,
               объём (градиент, блик сверху, тень), появление с отскоком, блик-проблеск каждые 3,5 с;
  sticker()  — стикер события (ШТРАФ 1 920 ₽, ДТП…): красный градиент, белая обводка, наклон, «удар» с отскоком;
  hook()     — хук двумя цветами (1-я строка белая, 2-я золотая), TikTok Sans Black, обводка + мягкая тень,
               строки выезжают по очереди;
  sub()      — субтитры TikTok Sans Black, обводка + тень, лёгкий «поп»;
  endcard()  — «ПРОМОКОД SWAGA» крупно в конце: появление + пульс.
Всё рисуется в 2× и уменьшается (ровные края); белых плашек под текстом нет.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
TT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK = TT / "TikTokSans36pt-Black.ttf"
F_BLACK_I = TT / "TikTokSans36pt-BlackItalic.ttf"
F_XB = TT / "TikTokSans16pt-ExtraBold.ttf"
F_B = TT / "TikTokSans16pt-Bold.ttf"
FPS = 30
SS = 2                                                   # рисуем в 2×
GOLD_TOP, GOLD_MID, GOLD_BOT = (255, 233, 110), (255, 199, 0), (240, 150, 0)
INK = (22, 16, 4)
_F: dict = {}


def font(path: Path, px: int) -> ImageFont.FreeTypeFont:
    k = (str(path), px)
    if k not in _F:
        _F[k] = ImageFont.truetype(str(path), px)
    return _F[k]


def tw(s: str, f, track: float = 0) -> float:
    b = f.getbbox(s)
    return b[2] - b[0] + track * max(0, len(s) - 1)


def text_tracked(d: ImageDraw.ImageDraw, xy, s: str, f, fill, track: float, anchor_center=True):
    """Текст с разрядкой (буквы по одной); xy — центр строки."""
    total = tw(s, f, track)
    x = xy[0] - total / 2 if anchor_center else xy[0]
    for ch in s:
        d.text((x, xy[1]), ch, font=f, fill=fill, anchor="lm")
        x += tw(ch, f) + track if ch != " " else f.getlength(" ") + track


def vgrad(w: int, h: int, stops: list[tuple[float, tuple]]) -> Image.Image:
    """Вертикальный градиент RGBA по опорным точкам [(0..1, (r,g,b[,a]))]."""
    y = np.linspace(0, 1, h)[:, None]
    ch = []
    for i in range(len(stops[0][1]) if len(stops[0][1]) == 4 else 3):
        xs = [s[0] for s in stops]
        vs = [s[1][i] for s in stops]
        ch.append(np.interp(y, xs, vs).repeat(w, 1))
    a = np.stack(ch, -1).astype(np.uint8)
    if a.shape[-1] == 3:
        a = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], -1)
    return Image.fromarray(a, "RGBA")


def shadow(im: Image.Image, dy: int = 10, blur: int = 16, alpha: float = 0.55) -> Image.Image:
    """Мягкая тень под непрозрачной частью."""
    a = im.getchannel("A").point(lambda v: int(v * alpha))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(sh, (0, dy))
    out.alpha_composite(im)
    return out


def pad(im: Image.Image, p: int) -> Image.Image:
    out = Image.new("RGBA", (im.width + 2 * p, im.height + 2 * p), (0, 0, 0, 0))
    out.alpha_composite(im, (p, p))
    return out


def down(im: Image.Image) -> Image.Image:
    return im.resize((im.width // SS, im.height // SS), Image.LANCZOS)


# ------------------------------------------------------------------------------------------------- промо-плашка
def _promo_base(code: str, shine: float | None = None) -> Image.Image:
    """Плашка в 2× (без тени). shine — положение блика 0..1 по золотому блоку."""
    s = SS
    h = 118 * s
    f_lab, f_code = font(F_XB, 19 * s), font(F_BLACK_I, 60 * s)
    f_sum, f_bonus = font(F_BLACK, 35 * s), font(F_XB, 22 * s)
    lw = int(max(tw("ПРОМОКОД", f_lab, 4 * s), tw(code, f_code)) + 64 * s)
    rw = int(max(tw("50 000 рублей", f_sum), tw("+ BMW M5 на 72 часа", f_bonus)) + 70 * s)
    skew = 26 * s
    W_ = lw + rw
    r = 24 * s
    im = Image.new("RGBA", (W_, h), (0, 0, 0, 0))
    # общий силуэт: скруглённая капсула
    mask = Image.new("L", (W_, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W_ - 1, h - 1), r, fill=255)
    # золото слева, скошенный край
    gm = Image.new("L", (W_, h), 0)
    ImageDraw.Draw(gm).polygon([(0, 0), (lw + skew // 2, 0), (lw - skew // 2, h), (0, h)], fill=255)
    gm = ImageChops.multiply(gm, mask)
    gold = vgrad(W_, h, [(0, GOLD_TOP + (255,)), (0.45, GOLD_MID + (255,)), (1, GOLD_BOT + (255,))])
    # тёмное стекло справа
    dm = ImageChops.subtract(mask, gm)
    dark = vgrad(W_, h, [(0, (46, 46, 56, 240)), (0.5, (22, 22, 28, 240)), (1, (10, 10, 14, 244))])
    im.paste(dark, (0, 0), dm)
    im.paste(gold, (0, 0), gm)
    d = ImageDraw.Draw(im)
    # блик сверху и тень снизу у золота (объём)
    hl = Image.new("RGBA", (W_, h), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hl)
    hd.rounded_rectangle((3 * s, 3 * s, W_ - 3 * s, h * 0.48), r - 3 * s, fill=(255, 255, 255, 46))
    hl.putalpha(ImageChops.multiply(hl.getchannel("A"), mask))
    im.alpha_composite(hl)
    # тонкая золотая линия по стеклу сверху + внешняя тёмная кромка
    d.line([(lw + skew // 2 + 6 * s, 2 * s), (W_ - r, 2 * s)], fill=(255, 210, 60, 150), width=2 * s)
    edge = Image.new("RGBA", (W_, h), (0, 0, 0, 0))
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, W_ - 1, h - 1), r, outline=(0, 0, 0, 120), width=2 * s)
    im.alpha_composite(edge)
    # блик-проблеск по золоту
    if shine is not None:
        sh = Image.new("RGBA", (W_, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        cx = -60 * s + shine * (lw + 120 * s)
        for k, (wd, al) in enumerate([(34 * s, 70), (18 * s, 120)]):
            sd.polygon([(cx - wd + skew, 0), (cx + wd + skew, 0), (cx + wd - skew, h), (cx - wd - skew, h)],
                       fill=(255, 255, 255, al))
        sh = sh.filter(ImageFilter.GaussianBlur(3 * s))
        sh.putalpha(ImageChops.multiply(sh.getchannel("A"), gm))
        im.alpha_composite(sh)
    # тексты
    cxl = (lw - skew // 4) / 2
    text_tracked(d, (cxl, 30 * s), "ПРОМОКОД", f_lab, INK + (215,), 4 * s)
    d.text((cxl + 2 * s, 74 * s), code, font=f_code, fill=(255, 255, 255, 70), anchor="mm")      # тиснение
    d.text((cxl, 72 * s), code, font=f_code, fill=INK + (255,), anchor="mm")
    cxr = lw + skew // 2 + (rw - skew // 2) / 2
    d.text((cxr, 44 * s), "50 000 рублей", font=f_sum, fill=(255, 255, 255, 255), anchor="mm")
    d.text((cxr, 82 * s), "+ BMW M5 на 72 часа", font=f_bonus, fill=GOLD_MID + (255,), anchor="mm")
    return im


def ease_out_back(t: float, k: float = 1.70158) -> float:
    t -= 1
    return 1 + (k + 1) * t ** 3 + k * t ** 2


def _scaled(base: Image.Image, sc: float, alpha: float, canvas: tuple[int, int]) -> Image.Image:
    w, h = max(2, int(base.width * sc)), max(2, int(base.height * sc))
    im = base.resize((w, h), Image.LANCZOS)
    if alpha < 1:
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    out = Image.new("RGBA", canvas, (0, 0, 0, 0))
    out.alpha_composite(im, ((canvas[0] - w) // 2, (canvas[1] - h) // 2))
    return out


def promo_frames(code: str, total_s: float = 24.0, period: float = 3.5) -> list[Image.Image]:
    """Появление 0,37 с (отскок) → держим; блик по золоту каждые period с (первый на 1,2 с)."""
    base = down(shadow(pad(_promo_base(code), 40 * SS), dy=10 * SS, blur=14 * SS, alpha=0.6))
    cv = base.size
    out = []
    n_in = 11
    for i in range(n_in):
        t = (i + 1) / n_in
        out.append(_scaled(base, 0.6 + 0.4 * ease_out_back(t), min(1, t * 2.5), cv))
    n = int(total_s * FPS)
    shines = {}
    t0 = 1.2
    while t0 < total_s:
        f0 = int(t0 * FPS)
        for k in range(16):
            shines[f0 + k] = k / 15
        t0 += period
    cache = {}
    for i in range(n_in, n):
        sp = shines.get(i)
        if sp not in cache:
            cache[sp] = base if sp is None else down(shadow(pad(_promo_base(code, sp), 40 * SS), dy=10 * SS,
                                                            blur=14 * SS, alpha=0.6))
        out.append(cache[sp])
    return out


# ------------------------------------------------------------------------------------------------- стикер события
def _sticker_base(text: str, color=(232, 28, 44)) -> Image.Image:
    s = SS
    f = font(F_BLACK_I, 48 * s)
    w = int(tw(text, f) + 64 * s)
    h = 84 * s
    r = 20 * s
    st = 6 * s
    im = Image.new("RGBA", (w + 2 * st, h + 2 * st), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w + 2 * st - 1, h + 2 * st - 1), r + st, fill=(255, 255, 255, 255))   # белая обводка
    top = tuple(min(255, c + 40) for c in color)
    bot = tuple(max(0, int(c * 0.72)) for c in color)
    g = vgrad(w, h, [(0, top + (255,)), (0.5, color + (255,)), (1, bot + (255,))])
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    im.paste(g, (st, st), m)
    hl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(hl).rounded_rectangle((3 * s, 3 * s, w - 3 * s, h * 0.46), r - 3 * s, fill=(255, 255, 255, 50))
    im.alpha_composite(hl, (st, st))
    cx, cy = st + w / 2, st + h / 2 + 1 * s
    d.text((cx + 2 * s, cy + 3 * s), text, font=f, fill=(90, 0, 10, 160), anchor="mm")
    d.text((cx, cy), text, font=f, fill=(255, 255, 255, 255), anchor="mm")
    return im


def sticker_frames(text: str, tilt: float = -5.0) -> list[Image.Image]:
    """«Удар»: из 1,7× в 0,9× → 1,04× → 1×, первые кадры с белой вспышкой."""
    b2 = _sticker_base(text).rotate(tilt, resample=Image.BICUBIC, expand=True)
    base = down(shadow(pad(b2, 40 * SS), dy=9 * SS, blur=12 * SS, alpha=0.55))
    cv = (int(base.width * 1.75) // 2 * 2, int(base.height * 1.75) // 2 * 2)
    keys = [(0, 1.7), (3, 0.9), (5, 1.05), (7, 0.98), (9, 1.0)]
    out = []
    for i in range(10):
        sc = float(np.interp(i, [k[0] for k in keys], [k[1] for k in keys]))
        fr = _scaled(base, sc, min(1.0, (i + 1) / 3), cv)
        if i in (3, 4):                                  # вспышка в момент удара
            wh = Image.new("RGBA", cv, (255, 255, 255, 0))
            wh.putalpha(fr.getchannel("A").point(lambda v: int(v * (0.55 if i == 3 else 0.25))))
            fr = Image.alpha_composite(fr, wh)
        out.append(fr)
    return out


# ------------------------------------------------------------------------------------------------- текст
def text_block(lines: list[tuple[str, tuple]], px: int, stroke: int = 7, maxw: int = 760, lh: float = 1.12,
               path: Path = F_BLACK) -> list[Image.Image]:
    """Строки (текст, цвет) → по картинке на строку (2× → 1×): обводка + мягкая тень. Ширина ≤ maxw."""
    f = font(path, px * SS)
    while px > 34 and max(tw(t, f) for t, _ in lines) > maxw * SS:
        px -= 2
        f = font(path, px * SS)
    out = []
    for t, col in lines:
        w = int(tw(t, f) + 2 * stroke * SS + 20 * SS)
        h = int(px * SS * lh + 2 * stroke * SS + 10 * SS)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((w / 2, h / 2), t, font=f, fill=col + (255,), anchor="mm",
                                stroke_width=stroke * SS, stroke_fill=(0, 0, 0, 255))
        out.append(down(shadow(pad(im, 30 * SS), dy=6 * SS, blur=10 * SS, alpha=0.7)))
    return out


def hook_frames(text: str, px: int = 54, maxw: int = 700) -> list[Image.Image]:
    """Хук: 1-я строка белая, 2-я золотая; строки выезжают снизу по очереди (0,23 с + 0,17 с сдвиг)."""
    parts = text.split("|")
    cols = [(255, 255, 255)] + [(255, 212, 0)] * (len(parts) - 1)
    ims = text_block(list(zip(parts, cols)), px, stroke=5, maxw=maxw)
    step = int(px * 1.16)                               # шаг строк = межстрочный, поля/тень перекрываются
    W_ = max(i.width for i in ims)
    H_ = ims[0].height + step * (len(ims) - 1)
    out = []
    n = 7 + 5 * (len(ims) - 1)
    for k in range(n):
        cv = Image.new("RGBA", (W_, H_ + 30), (0, 0, 0, 0))
        y = 0
        for j, im in enumerate(ims):
            t = min(1.0, max(0.0, (k + 1 - 5 * j) / 7))
            if t > 0:
                e = 1 - (1 - t) ** 3
                a = im.copy()
                a.putalpha(a.getchannel("A").point(lambda v, e=e: int(v * min(1, e * 1.4))))
                cv.alpha_composite(a, ((W_ - im.width) // 2, int(y + (1 - e) * 30)))
            y += step
        out.append(cv)
    return out


def sub_frames(text: str, color: tuple, px: int) -> list[Image.Image]:
    """Субтитр: «поп» 1,14× → 1× за 4 кадра."""
    base = text_block([(text, color)], px, stroke=5, maxw=720)[0]
    cv = (int(base.width * 1.16) // 2 * 2, int(base.height * 1.16) // 2 * 2)
    out = []
    for i, sc in enumerate([1.14, 1.07, 1.02, 1.0]):
        out.append(_scaled(base, sc, min(1.0, (i + 1) / 2), cv))
    return out


def endcard_frames(code: str) -> list[Image.Image]:
    """Финал: золотая капсула «ПРОМОКОД SWAGA» — появление с отскоком + 2 пульса."""
    s = SS
    f1, f2 = font(F_XB, 26 * s), font(F_BLACK_I, 64 * s)
    w = int(tw("ПРОМОКОД ", f1) + tw(code, f2) + 90 * s)
    h = 104 * s
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=255)
    g = vgrad(w, h, [(0, GOLD_TOP + (255,)), (0.45, GOLD_MID + (255,)), (1, GOLD_BOT + (255,))])
    im.paste(g, (0, 0), m)
    hl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(hl).rounded_rectangle((4 * s, 4 * s, w - 4 * s, h * 0.48), h // 2, fill=(255, 255, 255, 60))
    im.alpha_composite(hl)
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), h // 2, outline=(0, 0, 0, 110), width=2 * s)
    d = ImageDraw.Draw(im)
    x = (w - tw("ПРОМОКОД ", f1) - tw(code, f2)) / 2
    d.text((x, h / 2 + 2 * s), "ПРОМОКОД", font=f1, fill=INK + (225,), anchor="lm")
    x2 = x + tw("ПРОМОКОД ", f1)
    d.text((x2, h / 2), code, font=f2, fill=INK + (255,), anchor="lm")
    base = down(shadow(pad(im, 40 * s), dy=10 * s, blur=16 * s, alpha=0.6))
    cv = (int(base.width * 1.1) // 2 * 2, int(base.height * 1.1) // 2 * 2)
    out = []
    for i in range(10):
        t = (i + 1) / 10
        out.append(_scaled(base, 0.5 + 0.5 * ease_out_back(t, 2.2), min(1, t * 2.5), cv))
    for i in range(48):                                   # 2 пульса по 0,8 с
        out.append(_scaled(base, 1.0 + 0.045 * math.sin(math.pi * (i % 24) / 24), 1.0, cv))
    return out


# ------------------------------------------------------------------------------------------------- кэш кадров
def seq(kind: str, key: str, make, cache_dir: Path) -> tuple[str, int, int, int]:
    """Кадры → общий кроп → PNG-последовательность в кэше. → (шаблон %04d, ширина, высота, кадров)."""
    h = f"{kind}_{hashlib.md5(key.encode()).hexdigest()[:12]}"
    d = cache_dir / h
    meta = d / "meta.json"
    if meta.exists():
        m = json.loads(meta.read_text())
        return str(d / "%04d.png"), m["w"], m["h"], m["n"]
    frames = make()
    al = np.zeros((frames[0].height, frames[0].width), np.uint8)
    for fr in frames:
        al = np.maximum(al, np.asarray(fr.getchannel("A")))
    ys, xs = np.nonzero(al > 3)
    x0, x1 = (xs.min() // 2 * 2, min(frames[0].width, (xs.max() + 2) // 2 * 2)) if len(xs) else (0, 2)
    y0, y1 = (ys.min() // 2 * 2, min(frames[0].height, (ys.max() + 2) // 2 * 2)) if len(ys) else (0, 2)
    tmp = cache_dir / f".{h}.{os.getpid()}.{time.time_ns()}"
    tmp.mkdir(parents=True, exist_ok=True)
    last = None
    for i, fr in enumerate(frames):
        p = tmp / f"{i:04d}.png"
        if last is not None and fr is last[0]:
            shutil.copyfile(last[1], p)                   # тот же кадр — копия файла (быстро)
        else:
            fr.crop((x0, y0, x1, y1)).save(p, compress_level=1)
        last = (fr, p)
    cx = (frames[0].width) / 2 - x0                       # центр кадра холста внутри кропа
    cy = (frames[0].height) / 2 - y0
    (tmp / "meta.json").write_text(json.dumps(dict(w=int(x1 - x0), h=int(y1 - y0), n=len(frames), cx=cx, cy=cy)))
    try:
        tmp.rename(d)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
    m = json.loads(meta.read_text())
    return str(d / "%04d.png"), m["w"], m["h"], m["n"]


def seq_center(pattern: str) -> tuple[float, float]:
    m = json.loads((Path(pattern).parent / "meta.json").read_text())
    return m["cx"], m["cy"]
