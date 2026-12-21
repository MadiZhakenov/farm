"""Помощники концепций ES YA #17 asmr / #18 noir / #45 slowmo: текст PIL → RGBA на видеокарте, наложение, фильтры звука.
Основу (es_ya_core / es_ya_phone / es_ya_screen) не трогает."""
from __future__ import annotations

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.signal import butter, sosfilt

from es_ya_core import DEV, H, W, SR, ROOT

FONTS = ROOT / "fonts/ys_yandex"
_fc: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    k = (name, size)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(str(FONTS / f"{name}.woff2"), size)
    return _fc[k]


def line_w(s, fnt, track=0):
    return sum(fnt.getlength(c) for c in s) + track * max(0, len(s) - 1) if track else fnt.getlength(s)


def text_img(lines, fnt, fill=(255, 255, 255), track=0, gap=1.25, align="center", shadow=0.55, pad=24, jitter=0.0, seed=0):
    """Многострочный текст RGBA (PIL) с мягкой тенью; jitter — «машинка»: прыгающая строка и неровная краска.
    Возвращает (картинка, [правые края символов по порядку, пикс] для посимвольного проявления)."""
    rnd = np.random.default_rng(seed)
    lines = lines.split("\n") if isinstance(lines, str) else lines
    asc, desc = fnt.getmetrics()
    lh = int((asc + desc) * gap)
    w = int(max(line_w(s, fnt, track) for s in lines)) + 2 * pad
    h = lh * len(lines) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    edges = []
    for i, s in enumerate(lines):
        x = pad + (w - 2 * pad - line_w(s, fnt, track)) / 2 if align == "center" else pad
        y = pad + i * lh
        for c in s:
            dy = rnd.uniform(-jitter, jitter) * 3 if jitter else 0
            ink = int(255 * (1 - rnd.uniform(0, 0.25 * jitter))) if jitter else 255
            d.text((x, y + dy), c, font=fnt, fill=tuple(fill) + (ink,))
            x += fnt.getlength(c) + track
            edges.append((i, x + 2))
    if shadow:
        a = im.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * shadow))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); sh.putalpha(a)
        sh = sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -4))
        im = Image.alpha_composite(sh, im)
    return im, edges, lh, pad


def to_t(im: Image.Image) -> torch.Tensor:
    """PIL RGBA → torch half cuda (h, w, 4), цвет 0..255, альфа 0..1."""
    a = torch.from_numpy(np.asarray(im.convert("RGBA")).copy()).to(DEV).half()
    a[..., 3] /= 255
    return a


def blend(fr, rgba, x, y, op=1.0):
    """Наложение RGBA на кадр (in place) с прозрачностью op."""
    if op <= 0.002:
        return fr
    h, w = rgba.shape[:2]
    x, y = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    src = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4] * op
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + src[..., :3] * a
    return fr


class Typed:
    """Строки «печатной машинки»: картинка один раз, в кадре — маска по числу напечатанных символов."""

    def __init__(self, text, fnt, fill=(255, 255, 255), track=0, gap=1.3, cps=16.0, align="center", shadow=0.6, jitter=0.8, seed=0):
        im, self.edges, self.lh, self.pad = text_img(text, fnt, fill, track, gap, align, shadow, jitter=jitter, seed=seed)
        self.rgba = to_t(im)
        self.h, self.w = self.rgba.shape[:2]
        self.n = len(self.edges)
        self.cps = cps
        self.mask = torch.zeros(self.h, self.w, 1, device=DEV, dtype=torch.half)
        self._k = -1

    def char_times(self, t0):
        return [t0 + i / self.cps for i in range(self.n)]

    def draw(self, fr, x, y, t, t0, op=1.0, cursor=True):
        k = min(self.n, int(max(0.0, t - t0) * self.cps) + (1 if t >= t0 else 0))
        if k <= 0:
            return fr
        if k != self._k:
            self.mask.zero_()
            for i in range(k):
                ln, xe = self.edges[i]
                y0 = self.pad + ln * self.lh - 14
                self.mask[max(0, y0):y0 + self.lh + 30, :int(xe) + 8] = 1
            self._k = k
        rg = self.rgba.clone(); rg[..., 3:4] *= self.mask
        blend(fr, rg, x, y, op)
        if cursor and (k < self.n or int(t * 2.4) % 2 == 0):
            ln, xe = self.edges[k - 1]
            cy = int(y + self.pad + ln * self.lh + 4)
            cx = int(x + xe + 6)
            if 0 <= cy < H - 60 and 0 <= cx < W - 20:
                fr[cy:cy + int(self.lh * 0.72), cx:cx + 14] = fr[cy:cy + int(self.lh * 0.72), cx:cx + 14] * (1 - 0.85 * op) + 235 * 0.85 * op
        return fr


def vignette(strength=0.45, power=2.2) -> torch.Tensor:
    y = torch.linspace(-1, 1, H, device=DEV)[:, None]
    x = torch.linspace(-1, 1, W, device=DEV)[None] * (W / H) * 1.25
    r = torch.sqrt(x * x + y * y) / 1.1
    return (1 - strength * r.clamp(0, 1.4) ** power).clamp(0, 1).half()[..., None]


def ease_out(x):
    x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3


def ease_io(x):
    x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)


# ---------- звук ----------
def st2(x):
    return np.stack([x, x], 1).astype(np.float32)


def pan(x, p):
    return np.stack([x * (1 - max(0, p)), x * (1 + min(0, p))], 1).astype(np.float32)


def bandpass(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, hi], "bandpass", fs=SR, output="sos"), x, axis=0)


def lowpass(x, f, order=2):
    return sosfilt(butter(order, f, "lowpass", fs=SR, output="sos"), x, axis=0)


def highpass(x, f, order=2):
    return sosfilt(butter(order, f, "highpass", fs=SR, output="sos"), x, axis=0)


def type_clack(rnd, amp=1.0):
    """Удар клавиши печатной машинки: щелчок + металлический звон + глухой удар."""
    n = int(0.09 * SR); t = np.arange(n) / SR
    click = highpass(rnd.standard_normal(n), 2500) * np.exp(-t * 500) * 0.55
    ring = sum(np.sin(2 * np.pi * f * t) for f in rnd.uniform(2600, 4200, 2)) * np.exp(-t * 90) * 0.08
    thunk = np.sin(2 * np.pi * rnd.uniform(120, 170) * t) * np.exp(-t * 70) * 0.45
    return pan((click + ring + thunk) * amp * rnd.uniform(0.75, 1.0), rnd.uniform(-0.25, 0.25))


def bell(rnd, amp=0.25):
    n = int(1.0 * SR); t = np.arange(n) / SR
    return st2((np.sin(2 * np.pi * 2350 * t) + 0.4 * np.sin(2 * np.pi * 5870 * t)) * np.exp(-t * 6) * amp)
