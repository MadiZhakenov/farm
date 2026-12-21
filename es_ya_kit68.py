"""Яндекс «ES YA», концепции 6–8 (кулинарное шоу, инструкция по сборке, инструктаж в самолёте): общий набор графики и звука.

Графика рисуется ОДИН раз в PIL (с запасом разрешения → сглаживание) → Tex (torch half cuda, премультипликация) →
в overlay только наложение срезами (blit) с прозрачностью/масштабом. Звуки — синтез numpy stereo float32 48 кГц.
Текстовые блоки, наложенные с name=…, проверяются по безопасной зоне 9:16 (core/safe_zones.check_box).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core.safe_zones import check_box
from es_ya_core import BEZ, DEV, DW, FPS, H, SR, W

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
_FN = {"heavy": "4_display-heavy", "bold": "4_display-bold", "medium": "4_display-medium", "regular": "4_display-regular",
       "tbold": "4_text-bold", "tmed": "4_text-medium", "treg": "4_text-regular"}
_FC: dict = {}
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (22, 22, 24), (255, 255, 255)
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID"
SAFE_LOG: dict = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    k = (kind, size)
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(FD / (_FN[kind] + ".woff2")), size)
    return _FC[k]


# ---------- время ----------
def c01(x: float) -> float:
    return max(0.0, min(1.0, x))


def e_out(x: float) -> float:
    x = c01(x); return 1 - (1 - x) ** 3


def e_in(x: float) -> float:
    x = c01(x); return x ** 3


def e_io(x: float) -> float:
    x = c01(x); return x * x * (3 - 2 * x)


def e_back(x: float, s: float = 1.9) -> float:
    x = c01(x) - 1; return 1 + (s + 1) * x ** 3 + s * x ** 2


def win(t: float, a: float, b: float, fi: float = 0.25, fo: float = 0.25) -> float:
    """Прозрачность окна [a, b] с плавным входом/выходом."""
    if t < a or t > b:
        return 0.0
    return min(e_out((t - a) / fi) if fi > 0 else 1.0, e_io((b - t) / fo) if fo > 0 else 1.0)


# ---------- текстуры ----------
class Tex:
    """RGBA-картинка в видеопамяти: премультиплицированный цвет + альфа (half); кэш масштабов."""

    def __init__(self, img: Image.Image):
        img = img.convert("RGBA")
        a = torch.from_numpy(np.asarray(img).copy()).to(DEV).half()
        self.a = a[..., 3:] / 255
        self.prem = a[..., :3] * self.a
        self.h, self.w = img.height, img.width
        self.bb = img.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
        self._sc: dict = {}

    def get(self, s: float):
        k = round(s, 2)
        if abs(k - 1) < 1e-3:
            return self.prem, self.a
        if k not in self._sc:
            if len(self._sc) > 48:
                self._sc.clear()
            x = torch.cat([self.prem, self.a], 2).permute(2, 0, 1)[None].float()
            h, w = max(1, int(self.h * k)), max(1, int(self.w * k))
            y = F.interpolate(x, size=(h, w), mode="bilinear", align_corners=False, antialias=k < 1)[0].permute(1, 2, 0)
            self._sc[k] = (y[..., :3].clamp(0, 255).half(), y[..., 3:].clamp(0, 1).half())
        return self._sc[k]


def blit(fr: torch.Tensor, tex: Tex, x: float, y: float, al: float = 1.0, s: float = 1.0, anchor: str = "tl",
         name: str | None = None) -> torch.Tensor:
    """Наложение текстуры на кадр (H×W×3 half, 0..255). anchor: tl — левый верх, c — центр, tc — центр сверху."""
    if al <= 0.004 or s <= 0.01:
        return fr
    prem, a = tex.get(s)
    h, w = a.shape[:2]
    if anchor == "c":
        x, y = x - w / 2, y - h / 2
    elif anchor == "tc":
        x = x - w / 2
    x, y = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x] * al
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + prem[y0 - y:y1 - y, x0 - x:x1 - x] * al
    if name and al > 0.97 and abs(s - 1) < 0.02 and tex.bb and name not in SAFE_LOG:
        bx0, by0, bx1, by1 = tex.bb
        box = (x + bx0, y + by0, x + bx1, y + by1)
        SAFE_LOG[name] = (box, check_box(W, H, box))
        if SAFE_LOG[name][1]:
            print(f"[safe-zone] {name}: {box} → {SAFE_LOG[name][1]}")
    return fr


def safe_report() -> str:
    bad = {k: v for k, v in SAFE_LOG.items() if v[1]}
    return f"safe-zone: {len(SAFE_LOG)} блоков, вне рамки {len(bad)}" + ("".join(f"\n  {k}: {v}" for k, v in bad.items()))


def full_tex(rgb: tuple, alpha: int = 255) -> Tex:
    return Tex(Image.new("RGBA", (W, H), (*rgb, alpha)))


# ---------- рисование ----------
class SS:
    """Холст с запасом разрешения (k×) для сглаженной линейной графики: with SS(w, h) as (img, d, k): …; .out → RGBA w×h."""

    def __init__(self, w: int, h: int, k: int = 3, bg=(0, 0, 0, 0)):
        self.w, self.h, self.k = w, h, k
        self.img = Image.new("RGBA", (w * k, h * k), bg)
        self.d = ImageDraw.Draw(self.img)

    def __enter__(self):
        return self.img, self.d, self.k

    def __exit__(self, *a):
        self.out = self.img.resize((self.w, self.h), Image.LANCZOS)


def shadowed(img: Image.Image, r: int = 14, off=(0, 8), op: float = 0.38, pad: int = 40) -> Image.Image:
    """Картинка + мягкая тень (холст расширен на pad со всех сторон)."""
    w2, h2 = img.width + 2 * pad, img.height + 2 * pad
    sh = Image.new("L", (w2, h2), 0)
    sh.paste(img.getchannel("A").point(lambda v: int(v * op)), (pad + off[0], pad + off[1]))
    sh = sh.filter(ImageFilter.GaussianBlur(r))
    z = Image.new("L", (w2, h2), 0)
    base = Image.merge("RGBA", (z, z, z, sh))
    base.alpha_composite(img, (pad, pad))
    return base


def text_img(text: str, fnt, fill=WHT, align: str = "center", spacing: int = 8, shadow: float = 0.0, pad: int = 6,
             stroke: int = 0, stroke_fill=BLK) -> Image.Image:
    """Текст (многострочный) на прозрачном холсте; shadow > 0 — мягкая тень (для белого текста без обводки)."""
    d0 = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    bb = d0.multiline_textbbox((0, 0), text, font=fnt, spacing=spacing, align=align, stroke_width=stroke)
    w, h = int(math.ceil(bb[2] - bb[0])) + 2 * pad, int(math.ceil(bb[3] - bb[1])) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).multiline_text((pad - bb[0], pad - bb[1]), text, font=fnt, fill=fill, spacing=spacing, align=align,
                                      stroke_width=stroke, stroke_fill=stroke_fill)
    if shadow > 0:
        im = shadowed(im, r=7, off=(0, 4), op=shadow, pad=18)
    return im


def tsize(text: str, fnt, spacing: int = 8) -> tuple[int, int]:
    bb = ImageDraw.Draw(Image.new("RGBA", (8, 8))).multiline_textbbox((0, 0), text, font=fnt, spacing=spacing)
    return int(math.ceil(bb[2] - bb[0])), int(math.ceil(bb[3] - bb[1]))


def put_text(img: Image.Image, xy, text: str, fnt, fill, anchor: str = "la", spacing: int = 8, align: str = "left"):
    ImageDraw.Draw(img).multiline_text(xy, text, font=fnt, fill=fill, anchor=anchor, spacing=spacing, align=align)


# ---------- телефон (полноэкранные части) ----------
def scr2frame(P, sx: float, sy: float) -> tuple[float, float]:
    """Координаты экрана телефона (964×2088) → кадр, для полноэкранных частей (масштаб P.scale, верх P.top)."""
    s = P.scale
    left = round((W - DW * s) / 2)
    return left + (BEZ + sx) * s, P.top + (BEZ + sy) * s


# ---------- звук ----------
def _st(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x], 1).astype(np.float32)


def bell(freq: float, dur: float = 1.6, decay: float = 3.2, amp: float = 0.28,
         partials=((1, 1.0), (2.0, 0.32), (3.01, 0.16), (4.17, 0.07))) -> np.ndarray:
    n = int(dur * SR); t = np.arange(n) / SR
    x = sum(g * np.sin(2 * np.pi * freq * p * t) * np.exp(-t * decay * (1 + 0.6 * (p - 1))) for p, g in partials)
    att = np.clip(t / 0.004, 0, 1)
    return _st(x * att * amp)


def chime2(hi: float = 1046.5, lo: float = 830.6, gap: float = 0.62, amp: float = 0.26) -> np.ndarray:
    """Сигнал салона «динь-дон»: два мягких колокольчика, высокий → низкий."""
    a, b = bell(hi, 2.2, 2.0, amp), bell(lo, 2.4, 1.8, amp)
    out = np.zeros((int(gap * SR) + len(b), 2), np.float32)
    out[:len(a)] += a
    out[int(gap * SR):] += b
    return out


def service_bell(amp: float = 0.30) -> np.ndarray:
    """Звонок на раздаче: высокий металлический «дзынь»."""
    return bell(2350, 1.8, 2.6, amp, partials=((1, 1.0), (2.32, 0.45), (4.1, 0.22), (5.43, 0.12), (6.9, 0.05)))


def paper(rnd: np.random.Generator, dur: float = 0.38, amp: float = 0.22) -> np.ndarray:
    """Перелистывание бумаги: шорох с огибающей."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = rnd.standard_normal(n)
    x = x - np.convolve(x, np.ones(6) / 6, "same")          # верха
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 1.5 * (0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 23 * t)))
    return _st(x * env * amp)


def clank(rnd: np.random.Generator, amp: float = 0.25) -> np.ndarray:
    """Металлический стук крышки."""
    b = bell(620, 0.9, 7.0, amp, partials=((1, 1.0), (1.47, 0.6), (2.9, 0.35), (4.6, 0.2)))
    n = int(0.03 * SR)
    b[:n] += _st(rnd.standard_normal(n) * np.exp(-np.arange(n) / SR * 200) * amp * 0.8)
    return b


def pen(rnd: np.random.Generator, dur: float = 0.25, amp: float = 0.10) -> np.ndarray:
    """Штрих карандашом/маркером."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = rnd.standard_normal(n)
    x = np.convolve(x, np.ones(3) / 3, "same")
    env = np.sin(np.pi * t / dur) * (0.7 + 0.3 * np.sin(2 * np.pi * 40 * t))
    return _st(x * env * amp)


def hum(dur: float, rnd: np.random.Generator, amp: float = 0.05) -> np.ndarray:
    """Ровный гул салона самолёта: «коричневый» шум, мягкие края."""
    n = int(dur * SR)
    x = np.cumsum(rnd.standard_normal(n)); x -= np.convolve(x, np.ones(4001) / 4001, "same")
    x /= np.abs(x).max() + 1e-6
    fade = np.minimum(1, np.minimum(np.arange(n) / (0.6 * SR), (n - np.arange(n)) / (0.8 * SR)))
    return _st(x * fade * amp)


def tick_seq(rnd: np.random.Generator, dur: float, step: float = 0.125, amp: float = 0.5) -> np.ndarray:
    """Тиканье кухонного таймера."""
    n = int(dur * SR); out = np.zeros((n, 2), np.float32)
    k = 0
    while k * step < dur:
        i = int(k * step * SR)
        m = int(0.02 * SR); t = np.arange(m) / SR
        f = 4200 if k % 2 == 0 else 3600
        x = np.sin(2 * np.pi * f * t) * np.exp(-t * 380) * amp * 0.35
        j = min(n, i + m)
        out[i:j] += _st(x[:j - i])
        k += 1
    return out


def sparkle(rnd: np.random.Generator, amp: float = 0.14) -> np.ndarray:
    """Звёздочки: быстрый восходящий перебор колокольчиков."""
    notes = [1568, 1976, 2349, 2637, 3136]
    out = np.zeros((int(1.4 * SR), 2), np.float32)
    for i, f in enumerate(notes):
        b = bell(f, 1.0, 5.5, amp * (1 - 0.1 * i))
        s = int(i * 0.055 * SR)
        out[s:s + len(b)] += b[:len(out) - s]
    return out
