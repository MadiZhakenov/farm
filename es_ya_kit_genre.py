"""Помощники концепций ES YA «Ситком» (10), «Хоррор» (11), «Ограбление» (12).

Текст → RGBA (PIL, один раз) → torch half cuda; наложение срезами; цветокор; стоп-кадры исходника;
синтез звуков (без чужого аудио: тарелка «ба-дум-тсс», свисток, «та-да», гул, сердце, штамп).
Общие файлы основы (es_ya_core / es_ya_phone / es_ya_screen) не трогаем.
"""
from __future__ import annotations

import subprocess

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.signal import fftconvolve, lfilter

import es_ya_core as C
from core.safe_zones import check_box

ROOT, W, H, FPS, SR, DEV = C.ROOT, C.W, C.H, C.FPS, C.SR, C.DEV
FONTS = ROOT / "fonts/ys_yandex"
NOCID = ROOT / "downloads/yt_music_fix_1119/noCID"
RED, YELLOW, WHITE, BLACK = (252, 63, 29), (255, 204, 0), (255, 255, 255), (0, 0, 0)


# ---------- текст ----------
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"4_{name}.woff2"), size)


def _lw(s, fnt, track):
    return sum(fnt.getlength(c) for c in s) + track * max(0, len(s) - 1) if track else fnt.getlength(s)


def text_img(lines, fnt, fill=WHITE, shadow=150, blur=9, off=(0, 6), stroke=0, stroke_fill=BLACK, lh=1.1, track=0,
             pad=36, extrude=None) -> Image.Image:
    """Строки (переносы по смыслу задаём сами) → RGBA с мягкой тенью; extrude=(цвет, шагов) — «объём» вниз-вправо."""
    asc, desc = fnt.getmetrics()
    lhp = int((asc + desc) * lh)
    ws = [_lw(l, fnt, track) for l in lines]
    ex = extrude[1] if extrude else 0
    w, h = int(max(ws)) + 2 * pad + 2 * stroke + ex, lhp * (len(lines) - 1) + asc + desc + 2 * pad + 2 * stroke + ex
    def draw(col, dx=0, dy=0):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for i, l in enumerate(lines):
            x, y = pad + stroke + (max(ws) - ws[i]) / 2 + dx, pad + stroke + i * lhp + dy
            if track:
                for ch in l:
                    d.text((x, y), ch, font=fnt, fill=col, stroke_width=stroke, stroke_fill=stroke_fill)
                    x += fnt.getlength(ch) + track
            else:
                d.text((x, y), l, font=fnt, fill=col, stroke_width=stroke, stroke_fill=stroke_fill)
        return im
    top = draw(fill)
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if extrude:
        for k in range(ex, 0, -1):
            base = Image.alpha_composite(base, draw(extrude[0], k, k))
    out = Image.alpha_composite(base, top)
    if shadow:
        a = out.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * shadow // 255)
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh.putalpha(a)
        sh = sh.transform((w, h), Image.AFFINE, (1, 0, -off[0], 0, 1, -off[1]))
        out = Image.alpha_composite(sh, out)
    return out.crop(out.getbbox())


def rrect(w, h, r, fill, outline=None, width=0) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=fill, outline=outline, width=width)
    return im


def drop_shadow(im: Image.Image, blur=18, alpha=140, off=(0, 14)) -> Image.Image:
    p = blur * 2 + max(abs(off[0]), abs(off[1]))
    w, h = im.width + 2 * p, im.height + 2 * p
    a = Image.new("L", (w, h), 0)
    a.paste(im.getchannel("A"), (p + off[0], p + off[1]))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh.putalpha(a.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * alpha // 255))
    sh.alpha_composite(im, (p, p))
    return sh


def search_bar(w=760) -> Image.Image:
    """Строка поиска в стиле ya.ru (своя графика): тёмная плашка, красная рамка, «Я» в круге."""
    h = int(w * 0.17)
    im = rrect(w, h, h // 2, (28, 27, 31, 255), outline=RED + (255,), width=max(4, h // 28))
    d = ImageDraw.Draw(im)
    r = int(h * 0.36)
    cx, cy = int(h * 0.5), h // 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=RED + (255,))
    f = font("display-bold", int(r * 1.35))
    d.text((cx, cy), "Я", font=f, fill=WHITE, anchor="mm")
    d.text((cx + r + int(h * 0.3), cy), "Найдётся всё", font=font("text-regular", int(h * 0.3)), fill=(142, 142, 147), anchor="lm")
    return im


class Tex:
    """RGBA → torch half cuda (rgb 0..255, альфа 0..1); масштаб — в предумноженном виде."""

    def __init__(self, img: Image.Image):
        a = torch.from_numpy(np.asarray(img.convert("RGBA")).copy()).to(DEV).half()
        self.rgb, self.a = a[..., :3].contiguous(), (a[..., 3:4] / 255).contiguous()
        self.h, self.w = a.shape[:2]
        self._c = {}

    def scaled(self, s: float):
        s = round(s, 3)
        if abs(s - 1) < 1e-3:
            return self.rgb, self.a
        if s not in self._c:
            if len(self._c) > 24:
                self._c.clear()
            x = torch.cat([self.rgb * self.a, self.a * 255], -1).permute(2, 0, 1)[None].float()
            hh, ww = max(2, int(self.h * s)), max(2, int(self.w * s))
            y = F.interpolate(x, size=(hh, ww), mode="bilinear", align_corners=False, antialias=s < 1)[0].permute(1, 2, 0)
            a = (y[..., 3:4] / 255).clamp(0, 1)
            self._c[s] = ((y[..., :3] / a.clamp(min=1e-3)).clamp(0, 255).half(), a.half())
        return self._c[s]


def comp(fr: torch.Tensor, tex: Tex, cx: float, cy: float, alpha: float = 1.0, scale: float = 1.0) -> torch.Tensor:
    if alpha <= 0.004 or scale <= 0.01:
        return fr
    rgb, a = tex.scaled(scale)
    h, w = a.shape[:2]
    x, y = int(round(cx - w / 2)), int(round(cy - h / 2))
    fh, fw = fr.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(fw, x + w), min(fh, y + h)
    if x0 >= x1 or y0 >= y1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + rgb[y0 - y:y1 - y, x0 - x:x1 - x] * aa
    return fr


def safe(name: str, tex: Tex, cx: float, cy: float, scale: float = 1.0, pad: int = 12) -> list[str]:
    """Проверка безопасной зоны 9:16 по рамке текста (тень вокруг ≈ pad не считаем)."""
    w, h = tex.w * scale - 2 * pad, tex.h * scale - 2 * pad
    bad = check_box(W, H, (int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)))
    if bad:
        print(f"[safe] {name}: {bad}")
    return bad


# ---------- кадр ----------
def src_frame(t: float) -> torch.Tensor:
    """Один стоп-кадр исходника (распаковка на видеокарте; если она занята под завязку — на процессоре)."""
    for hw in (["-hwaccel", "cuda"], []):
        b = subprocess.run(["ffmpeg", "-v", "error", *hw, "-ss", f"{t:.3f}", "-i", str(C.SRC), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(b) >= W * H * 3:
            break
    return torch.frombuffer(bytearray(b[:W * H * 3]), dtype=torch.uint8).view(H, W, 3).to(DEV).half()


def zoom(fr: torch.Tensor, z: float, cx: float = W / 2, cy: float = H / 2) -> torch.Tensor:
    if z <= 1.001:
        return fr
    cw, ch = W / z, H / z
    x0, y0 = min(max(0, cx - cw / 2), W - cw), min(max(0, cy - ch / 2), H - ch)
    crop = fr[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
    return F.interpolate(crop.permute(2, 0, 1)[None].float(), size=(H, W), mode="bilinear",
                         align_corners=False)[0].permute(1, 2, 0).half()


def vignette(strength: float = 0.5, power: float = 2.2) -> torch.Tensor:
    y = torch.linspace(-1, 1, H, device=DEV)[:, None]
    x = torch.linspace(-1, 1, W, device=DEV)[None]
    r = torch.sqrt(x * x + (y * 0.92) ** 2) / 1.3
    return (1 - strength * r.clamp(0, 1) ** power)[..., None].half()


def grain(amp: float = 6.0) -> torch.Tensor:
    g = torch.randn(1, 1, H // 2, W // 2, device=DEV, dtype=torch.half)
    return (F.interpolate(g, scale_factor=2, mode="nearest")[0, 0][..., None] * amp)


_LUM = None


def lum(x):
    global _LUM
    if _LUM is None:
        _LUM = torch.tensor([0.299, 0.587, 0.114], device=DEV, dtype=torch.half)
    return (x * _LUM).sum(-1, keepdim=True)


def tv(*v):
    return torch.tensor(v, device=DEV, dtype=torch.half)


def ease_out_back(x: float, s: float = 1.7) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


# ---------- звук (48 кГц стерео float32) ----------
def _st(x, pan=0.0):
    l, r = np.sqrt(0.5 * (1 - pan)), np.sqrt(0.5 * (1 + pan))
    return np.stack([x * l * 1.41, x * r * 1.41], 1).astype(np.float32)


def _t(d):
    return np.arange(int(d * SR)) / SR


def _put(buf, x, t):
    i = int(t * SR)
    j = min(len(buf), i + len(x))
    if j > i:
        buf[i:j] += x[:j - i]


def _hp(x, a=0.97):
    return lfilter([1, -1], [1, -a], x)


def _lp(x, a=0.99):
    return lfilter([1 - a], [1, -a], x)


def tom(f0, rnd, amp=0.6):
    t = _t(0.22)
    f = f0 * (1 + 0.5 * np.exp(-t * 30))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 16) * amp + rnd.standard_normal(len(t)) * np.exp(-t * 80) * 0.08


def rimshot(rnd) -> np.ndarray:
    """«Ба-дум-тсс»: два тома + малый с тарелкой."""
    out = np.zeros(int(1.6 * SR))
    _put(out, tom(210, rnd), 0.0)
    _put(out, tom(150, rnd), 0.17)
    t = _t(0.3)
    snare = rnd.standard_normal(len(t)) * np.exp(-t * 22) * 0.35 + np.sin(2 * np.pi * 185 * t) * np.exp(-t * 35) * 0.3
    _put(out, snare, 0.36)
    t = _t(1.2)
    cym = _hp(_hp(rnd.standard_normal(len(t)), 0.6), 0.6) * np.exp(-t * 3.5) * 0.22
    _put(out, cym, 0.36)
    return _st(out)


def slide_whistle(up=True, dur=0.5) -> np.ndarray:
    t = _t(dur)
    k = t / dur
    f = (650 * (2.6 ** k) if up else 1700 * (0.38 ** k)) * (1 + 0.025 * np.sin(2 * np.pi * 7 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.minimum(1, t / 0.03) * np.minimum(1, (dur - t) / 0.08)
    return _st((np.sin(ph) + 0.18 * np.sin(2 * ph)) * env * 0.22)


def boing() -> np.ndarray:
    t = _t(0.7)
    f = (140 + 220 * np.exp(-t * 6)) * (1 + 0.25 * np.sin(2 * np.pi * 16 * t) * np.exp(-t * 4))
    return _st(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.5) * 0.35)


def _brass(f, d, amp):
    t = _t(d)
    x = sum(np.sin(2 * np.pi * f * h * t) / h ** 1.1 for h in range(1, 9))
    env = np.minimum(1, t / 0.012) * np.exp(-t * (1.4 if d > 0.4 else 6)) * np.minimum(1, (d - t) / 0.05)
    return x * env * amp


def tada() -> np.ndarray:
    out = np.zeros(int(1.4 * SR))
    _put(out, _brass(392.0, 0.1, 0.12), 0.0)
    _put(out, _brass(392.0, 0.1, 0.12), 0.12)
    for f in (523.25, 659.25, 783.99):
        _put(out, _brass(f, 1.1, 0.08), 0.25)
    return _st(out)


def applause(rnd, dur=2.0, rate=420) -> np.ndarray:
    n = int(dur * SR)
    out = np.zeros((n, 2))
    k = int(dur * rate)
    idx = rnd.integers(0, n, k)
    amp = rnd.uniform(0.2, 1.0, k)
    pan = rnd.uniform(0, 1, k)
    imp = np.zeros((n, 2))
    imp[idx, 0] = amp * pan
    imp[idx, 1] = amp * (1 - pan)
    tt = _t(0.03)
    ker = _hp(rnd.standard_normal(len(tt)), 0.5) * np.exp(-tt * 200)
    for c in range(2):
        out[:, c] = fftconvolve(imp[:, c], ker)[:n]
    t = np.arange(n) / SR
    env = np.minimum(1, t / 0.25) * np.minimum(1, (dur - t) / 0.7)
    return (out * env[:, None] * 0.09).astype(np.float32)


def heartbeat(bpm=80, beats=4, amp=0.9) -> np.ndarray:
    per = 60 / bpm
    out = np.zeros(int((beats * per + 0.4) * SR))
    t = _t(0.25)
    def th(a):
        f = 48 + 40 * np.exp(-t * 25)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 14) * a
    for b in range(beats):
        _put(out, th(amp), b * per)
        _put(out, th(amp * 0.7), b * per + 0.27)
    return _st(out)


def drone(dur, rnd, amp=0.22) -> np.ndarray:
    t = _t(dur)
    lfo = 0.65 + 0.35 * np.sin(2 * np.pi * 0.11 * t)
    x = (np.sin(2 * np.pi * 55 * t) * 0.3 + np.sin(2 * np.pi * 55.6 * t) * 0.25 + np.sin(2 * np.pi * 82.6 * t) * 0.1
         + np.sin(2 * np.pi * 110.4 * t) * 0.08) * lfo
    rum = _lp(_lp(rnd.standard_normal(len(t)), 0.995), 0.995)
    x += rum / (np.abs(rum).max() + 1e-6) * 0.25
    x += np.sin(2 * np.pi * (1244 + 6 * np.sin(2 * np.pi * 0.2 * t)) * t) * 0.012 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.07 * t))
    env = np.minimum(1, t / 1.0) * np.minimum(1, (dur - t) / 0.15)
    return _st(x * env * amp)


def stinger(rnd) -> np.ndarray:
    """Резкий «скример»-аккорд: кластер высоких + шумовой удар + низ."""
    t = _t(1.3)
    x = sum(np.sin(2 * np.pi * f * t + rnd.uniform(0, 6)) * (1 + 0.3 * np.sin(2 * np.pi * 13 * t)) for f in (987, 1046, 1108, 1174, 1244))
    x = x / 5 * np.minimum(1, t / 0.008) * np.exp(-t * 2.6) * 0.35
    x += rnd.standard_normal(len(t)) * np.exp(-t * 14) * 0.25
    f = 60 * np.exp(-t * 2) + 30
    x += np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.4) * 0.6
    return _st(x)


def swell_major(dur=2.2) -> np.ndarray:
    t = _t(dur)
    x = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((261.6, 0.3), (329.6, 0.25), (392.0, 0.25), (523.3, 0.18), (1046.5, 0.04), (1318.5, 0.03)))
    env = np.minimum(1, t / 0.35) * np.minimum(1, (dur - t) / 0.9)
    return _st(x * env * 0.32)


def thud(rnd, amp=0.9) -> np.ndarray:
    """Штамп: глухой удар + шлепок."""
    t = _t(0.5)
    f = 45 + 60 * np.exp(-t * 30)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 12) * amp
    x += _hp(rnd.standard_normal(len(t)), 0.8) * np.exp(-t * 70) * 0.35
    return _st(x)


def clunk(rnd) -> np.ndarray:
    """Металлический щелчок замка сейфа."""
    t = _t(0.9)
    x = sum(np.sin(2 * np.pi * f * t) * np.exp(-t * d) * a for f, d, a in ((180, 9, 0.35), (413, 14, 0.2), (655, 18, 0.15), (1130, 25, 0.1)))
    x += _hp(rnd.standard_normal(len(t)), 0.7) * np.exp(-t * 90) * 0.4
    return _st(x)
