"""Помощники концепций ES YA (лекция / экзамен / реалити): текст → RGBA → torch half cuda, наложение, синтез звуков.
Графика готовится один раз (PIL → тензор с умноженной альфой), в кадре — только наложение срезами."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.signal import butter, fftconvolve, sosfilt

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
DEV = torch.device("cuda")
W, H, FPS, SR = 1080, 1920, 30, 48000
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (0, 0, 0), (255, 255, 255)


@lru_cache(None)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    """name: display-bold / display-heavy / display-medium / text-regular / text-medium / text-bold."""
    return ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)


def tw(txt: str, f) -> int:
    return int(f.getlength(txt))


def text_img(lines, f, fill=WHT, spacing=1.12, align="c", shadow=True, w=None) -> Image.Image:
    """Строки текста → RGBA (с мягкой тенью для белого текста)."""
    lines = [lines] if isinstance(lines, str) else lines
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * spacing)
    ww = w or max(tw(s, f) for s in lines) + 4
    pad = 24 if shadow else 4
    im = Image.new("RGBA", (ww + 2 * pad, lh * len(lines) + 2 * pad), (0, 0, 0, 0))
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    for i, s in enumerate(lines):
        x = pad + (ww - tw(s, f)) // 2 if align == "c" else pad
        d.text((x, pad + i * lh), s, font=f, fill=255)
    if shadow:
        sh = m.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.55))
        im.paste((0, 0, 0, 255), (0, 5), sh)
    im.paste(fill + (255,), (0, 0), m)
    return im


def soft_shadow(im: Image.Image, r: int = 18, off: int = 10, op: float = 0.5) -> Image.Image:
    pad = r * 2
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    a = Image.new("L", out.size, 0)
    a.paste(im.split()[3], (pad, pad + off))
    a = a.filter(ImageFilter.GaussianBlur(r)).point(lambda v: int(v * op))
    out.paste((0, 0, 0, 255), (0, 0), a)
    out.alpha_composite(im, (pad, pad))
    return out


def tex(im) -> torch.Tensor:
    """PIL RGBA / numpy → torch half cuda (h, w, 4): rgb уже умножен на альфу, альфа 0..1."""
    a = np.asarray(im.convert("RGBA") if isinstance(im, Image.Image) else im).astype(np.float32)
    al = a[..., 3:] / 255
    return torch.from_numpy(np.concatenate([a[..., :3] * al, al], -1)).to(DEV).half()


def scale_tex(t: torch.Tensor, sc: float) -> torch.Tensor:
    if abs(sc - 1) < 1e-3:
        return t
    h, w = max(1, int(t.shape[0] * sc)), max(1, int(t.shape[1] * sc))
    return F.interpolate(t.permute(2, 0, 1)[None].float(), size=(h, w), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


def blit(fr: torch.Tensor, t: torch.Tensor, x: float, y: float, op: float = 1.0, sc: float = 1.0, anchor: str = "c") -> torch.Tensor:
    """Наложение текстуры (умноженная альфа) на кадр half H×W×3. anchor c — x, y центр; tl — левый верх."""
    if op <= 0.003:
        return fr
    t = scale_tex(t, sc)
    h, w = t.shape[:2]
    if anchor == "c":
        x, y = x - w / 2, y - h / 2
    x, y = int(round(x)), int(round(y))
    Hf, Wf = fr.shape[:2]
    y0, y1, x0, x1 = max(0, y), min(Hf, y + h), max(0, x), min(Wf, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    s = t[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:] * op
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + s[..., :3] * op
    return fr


def clamp01(x): return min(1.0, max(0.0, x))
def ease(x): x = clamp01(x); return x * x * (3 - 2 * x)
def ease_out(x): x = clamp01(x); return 1 - (1 - x) ** 3
def ease_back(x, s=1.7):
    x = clamp01(x); x -= 1
    return 1 + x * x * ((s + 1) * x + s)


def window(t, a, b, fi=0.25, fo=0.2):
    """Прозрачность элемента, видимого с a до b: (появление 0..1, исчезание 1..0)."""
    if t < a or t > b:
        return 0.0, 0.0
    return ease_out((t - a) / fi), 1 - ease((t - (b - fo)) / fo)


def vignette(strength=0.45, power=2.2) -> torch.Tensor:
    y = torch.linspace(-1, 1, H, device=DEV)[:, None]
    x = torch.linspace(-1, 1, W, device=DEV)[None] * (W / H) * 1.25
    r = torch.sqrt(x * x + y * y * 0.8)
    return (1 - strength * torch.clamp(r / 1.1, 0, 1) ** power).half()[..., None]


def to_gpu_rgb(a: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(np.ascontiguousarray(a[..., :3])).to(DEV).half()


# ---------- звук (stereo float32 48 кГц) ----------
def _st(x, y=None):
    return np.stack([x, x if y is None else y], 1).astype(np.float32)


def _bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, hi], btype="band", fs=SR, output="sos"), x)


def _lp(x, f, order=2):
    return sosfilt(butter(order, f, btype="low", fs=SR, output="sos"), x)


def _hp(x, f, order=2):
    return sosfilt(butter(order, f, btype="high", fs=SR, output="sos"), x)


def applause(dur: float, seed: int = 0, peak: float = 0.5, att: float = 0.35, rel: float = 1.0, rate: float = 420) -> np.ndarray:
    """Аплодисменты зала: сотни коротких хлопков с разной окраской, нарастание и спад."""
    rnd = np.random.default_rng(seed)
    n = int(dur * SR); t = np.arange(n) / SR
    env = np.clip(t / att, 0, 1) ** 0.8 * np.clip((dur - t) / rel, 0, 1) ** 1.6 + 1e-6
    p = env / env.sum()
    chans = []
    for ch in range(2):
        out = np.zeros(n)
        for f0 in (700, 1000, 1400, 1900, 2600, 3500):
            m = int(0.03 * SR); tt = np.arange(m) / SR
            tpl = _bp(rnd.standard_normal(m), f0 / 1.7, min(f0 * 1.7, 20000)) * np.exp(-tt / rnd.uniform(0.003, 0.007))
            cnt = int(rate / 6 * env.sum() / SR)
            imp = np.zeros(n)
            np.add.at(imp, rnd.choice(n, size=cnt, p=p), rnd.uniform(0.25, 1.0, cnt))
            out += fftconvolve(imp, tpl)[:n]
        rv = rnd.standard_normal(int(0.5 * SR)) * np.exp(-np.arange(int(0.5 * SR)) / SR / 0.12)
        out = out + fftconvolve(out, rv)[:n] * 0.02
        chans.append(out)
    x = _st(chans[0], chans[1])
    return x / (np.abs(x).max() + 1e-9) * peak


def hit(pitch: float = 1.0, dur: float = 2.0, seed: int = 0, peak: float = 0.6, decay: float = 2.2) -> np.ndarray:
    """Драматический удар (оркестровый «стинг»): аккорд пил + литавра + тарелка."""
    rnd = np.random.default_rng(seed)
    n = int(dur * SR); t = np.arange(n) / SR
    out = []
    for ch in range(2):
        x = np.zeros(n)
        for f in (65.41, 98.0, 130.81, 155.56, 196.0, 261.6):
            for d in (-0.007, 0.0, 0.006 + 0.002 * ch):
                x += 2 * ((f * pitch * (1 + d) * t) % 1) - 1
        x = _lp(x, 1600) * (1 - np.exp(-t / 0.004)) * np.exp(-t * decay) * 0.12
        boom = np.sin(2 * np.pi * np.cumsum(48 * np.exp(-t * 3) + 36) / SR) * np.exp(-t * 2.6) * 0.8
        crash = _hp(rnd.standard_normal(n), 3000) * np.exp(-t * 3.5) * 0.12
        out.append(x + boom + crash)
    x = _st(out[0], out[1])
    return x / (np.abs(x).max() + 1e-9) * peak


def reverse_swell(dur: float = 0.7, seed: int = 0, peak: float = 0.35) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(dur * SR); t = np.arange(n) / SR
    x = _hp(rnd.standard_normal(n), 1800) * (t / dur) ** 3
    return _st(x / (np.abs(x).max() + 1e-9) * peak)


def heartbeat(beats: int = 3, period: float = 0.8, peak: float = 0.7) -> np.ndarray:
    n = int((beats * period + 0.4) * SR)
    x = np.zeros(n)
    for b in range(beats):
        for off, g in ((0.0, 1.0), (0.17, 0.7)):
            i = int((b * period + off) * SR); m = int(0.25 * SR); tt = np.arange(m) / SR
            th = np.sin(2 * np.pi * 52 * tt) * np.exp(-tt * 22) + np.sin(2 * np.pi * 85 * tt) * np.exp(-tt * 40) * 0.5
            x[i:i + m] += th[:n - i] * g
    return _st(x / np.abs(x).max() * peak)


def thud(peak: float = 0.8, seed: int = 0) -> np.ndarray:
    """Удар печати по бумаге."""
    rnd = np.random.default_rng(seed)
    n = int(0.35 * SR); t = np.arange(n) / SR
    x = np.sin(2 * np.pi * np.cumsum(140 * np.exp(-t * 30) + 65) / SR) * np.exp(-t * 20)
    x += _lp(rnd.standard_normal(n), 2500) * np.exp(-t * 70) * 0.6
    return _st(x / np.abs(x).max() * peak)


def tick(freq: float = 2600, peak: float = 0.3, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(0.04 * SR); t = np.arange(n) / SR
    x = np.sin(2 * np.pi * freq * t) * np.exp(-t * 350) + _hp(rnd.standard_normal(n), 2000) * np.exp(-t * 900) * 0.4
    return _st(x / np.abs(x).max() * peak)


def paper(dur: float = 0.35, peak: float = 0.3, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(dur * SR); t = np.arange(n) / SR
    x = _bp(rnd.standard_normal(n), 1200, 7000) * np.sin(np.pi * t / dur) ** 2
    x *= 1 + 0.5 * np.sin(2 * np.pi * 23 * t + rnd.uniform(0, 6))
    return _st(x / np.abs(x).max() * peak)


def flip(peak: float = 0.35, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(0.16 * SR); x = np.zeros(n)
    for off in (0.0, 0.06):
        i = int(off * SR); m = int(0.06 * SR); tt = np.arange(m) / SR
        x[i:i + m] += _lp(rnd.standard_normal(m), 3000) * np.exp(-tt * 70)
    return _st(x / np.abs(x).max() * peak)


def scribble(dur: float = 0.6, peak: float = 0.25, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(dur * SR); t = np.arange(n) / SR
    x = _bp(rnd.standard_normal(n), 2500, 6500) * np.abs(np.sin(2 * np.pi * 8.5 * t + 0.4 * np.sin(2 * np.pi * 3 * t)))
    x *= np.clip(t / 0.03, 0, 1) * np.clip((dur - t) / 0.05, 0, 1)
    return _st(x / np.abs(x).max() * peak)


def bell(dur: float = 1.1, peak: float = 0.22) -> np.ndarray:
    """Школьный звонок: металлический тон с ударами молоточка."""
    n = int(dur * SR); t = np.arange(n) / SR
    tone = sum(a * np.sin(2 * np.pi * 1150 * k * t) for k, a in ((1, 1.0), (2.76, 0.5), (5.4, 0.25)))
    ham = 0.55 + 0.45 * np.sign(np.sin(2 * np.pi * 21 * t))
    ham = _lp(ham, 200)
    x = tone * ham * np.clip(t / 0.01, 0, 1) * np.clip((dur - t) / 0.25, 0, 1)
    return _st(x / np.abs(x).max() * peak)


def shutter(peak: float = 0.45, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(0.12 * SR); t = np.arange(n) / SR
    x = _hp(rnd.standard_normal(n), 1500) * np.exp(-t * 60)
    x[int(0.05 * SR):] += _hp(rnd.standard_normal(n - int(0.05 * SR)), 2500) * np.exp(-t[:n - int(0.05 * SR)] * 90) * 0.7
    return _st(x / np.abs(x).max() * peak)
