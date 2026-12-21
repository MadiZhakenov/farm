"""Набор для ТВ-пародий ES YA (концепции 3 природа / 4 спорт / 5 магазин на диване).

Свой цикл сборки поверх основы es_ya_core: таймлайн из сегментов
  ("base", t0, t1)            — основа как есть (голос Егора, звуки основы);
  ("hold", t, dur)            — стоп-кадр основы в момент t (голос молчит, музыка идёт);
  ("replay", t0, t1, speed)   — повтор уже показанного куска основы (кэш кадров), замедленно;
  ("gen", dur, name)          — свои кадры: hooks.gen(name, i, n) -> torch half H×W×3.
Хуки концепции: plan_kw(), segments(P), overlay(fr, c), sfx_out(P, tm) -> [(T, вид|массив, громк.)], music, music_db,
bed(total_samples, P, tm) -> stereo массив (фон: толпа/природа) или None, cache(P) -> [(t0, t1)] для повторов.
Графика: спрайты RGBA готовятся один раз (PIL → torch half cuda, премультипл.), в кадре — только наложение / warp.
"""
from __future__ import annotations

import math
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as C
from es_ya_core import DEV, FPS, H, SR, W, Plan, frame_spec

ROOT = Path(__file__).resolve().parent
FONTS = {"heavy": "4_display-heavy", "bold": "4_display-bold", "medium": "4_display-medium", "regular": "4_display-regular",
         "t_reg": "4_text-regular", "t_med": "4_text-medium", "t_bold": "4_text-bold"}
SPF = SR // FPS  # 1600 сэмплов на кадр
RED, YEL, WHITE, BLACK = (252, 63, 29), (255, 204, 0), (255, 255, 255), (0, 0, 0)


@lru_cache(None)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ROOT / "fonts/ys_yandex" / (FONTS[name] + ".woff2")), size)


# ---------- спрайты ----------
class Spr:
    """RGBA-спрайт на видеокарте: pm — премультиплицированный цвет (h,w,3) 0..255, a — альфа (h,w) 0..1."""

    def __init__(self, im: Image.Image):
        x = torch.from_numpy(np.asarray(im.convert("RGBA"))).to(DEV).half()
        self.a = x[..., 3] / 255
        self.pm = x[..., :3] * self.a[..., None]
        self.h, self.w = self.a.shape


def over(fr, s: Spr, x: float, y: float, g: float = 1.0):
    """Наложение спрайта левым верхним углом в (x, y) с прозрачностью g."""
    if g <= 0.003:
        return fr
    x, y = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, y), min(H, y + s.h), max(0, x), min(W, x + s.w)
    if y0 >= y1 or x0 >= x1:
        return fr
    a = s.a[y0 - y:y1 - y, x0 - x:x1 - x, None] * g
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + s.pm[y0 - y:y1 - y, x0 - x:x1 - x] * g
    return fr


def overc(fr, s: Spr, cx: float, cy: float, g: float = 1.0, scale: float = 1.0, rot: float = 0.0):
    """Наложение по центру (cx, cy) с масштабом и поворотом (градусы) — warp на видеокарте."""
    if g <= 0.003 or scale <= 0.01:
        return fr
    if abs(scale - 1) < 1e-3 and abs(rot) < 1e-3:
        return over(fr, s, cx - s.w / 2, cy - s.h / 2, g)
    r = math.radians(rot)
    c, sn = math.cos(r), math.sin(r)
    bw = abs(s.w * c) + abs(s.h * sn)
    bh = abs(s.w * sn) + abs(s.h * c)
    ow, oh = max(2, int(bw * scale) + 2), max(2, int(bh * scale) + 2)
    theta = torch.tensor([[[c * ow / (scale * s.w), sn * oh / (scale * s.w), 0], [-sn * ow / (scale * s.h), c * oh / (scale * s.h), 0]]],
                         device=DEV, dtype=torch.float32)
    src = torch.cat([s.pm.permute(2, 0, 1), s.a[None] * 255], 0)[None].float()
    grid = F.affine_grid(theta, (1, 4, oh, ow), align_corners=False)
    o = F.grid_sample(src, grid, mode="bilinear", padding_mode="zeros", align_corners=False)[0].half()
    t = Spr.__new__(Spr)
    t.a = o[3] / 255
    t.pm = o[:3].permute(1, 2, 0)
    t.h, t.w = oh, ow
    return over(fr, t, cx - ow / 2, cy - oh / 2, g)


def text_im(lines, fnt, fill=WHITE, align="center", lh=1.12, shadow=0.55, sblur=9, soff=(0, 5), stroke=0, stroke_fill=None,
            extrude=0, extrude_fill=None, skew=0.0, pad=34) -> Image.Image:
    """Текст (строки — переносы по смыслу) → RGBA: тень, обводка, «объём» (extrude), наклон."""
    if isinstance(lines, str):
        lines = lines.split("\n")
    asc, desc = fnt.getmetrics()
    lp = int((asc + desc) * lh)
    ws = [fnt.getlength(l) for l in lines]
    tw, th = int(max(ws)), lp * len(lines)
    cw, ch = tw + 2 * pad + extrude + int(abs(skew) * th) + 2 * stroke, th + 2 * pad + extrude + 2 * stroke
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, (l, w) in enumerate(zip(lines, ws)):
        x = pad + stroke + (0 if align == "left" else (tw - w) / 2 if align == "center" else tw - w)
        y = pad + stroke + i * lp
        for k in range(extrude, 0, -1):
            d.text((x + k, y + k), l, font=fnt, fill=extrude_fill, stroke_width=stroke, stroke_fill=extrude_fill)
        d.text((x, y), l, font=fnt, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    if skew:
        im = im.transform(im.size, Image.AFFINE, (1, skew, -skew * ch / 2, 0, 1, 0), resample=Image.BICUBIC)
    if shadow:
        a = im.getchannel("A").filter(ImageFilter.GaussianBlur(sblur))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * shadow)))
        base = Image.new("RGBA", im.size, (0, 0, 0, 0))
        base.alpha_composite(sh, (soff[0], soff[1]))
        base.alpha_composite(im)
        im = base
    return im


def rrect_im(w, h, r, fill, outline=None, width=0, ss=2) -> Image.Image:
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], r * ss, fill=fill, outline=outline, width=width * ss)
    return im.resize((w, h), Image.LANCZOS)


def soft_shadow(im: Image.Image, blur=18, op=0.5, off=(0, 10), pad=40) -> Image.Image:
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    a = Image.new("L", out.size, 0)
    a.paste(im.getchannel("A"), (pad + off[0], pad + off[1]))
    sh.putalpha(a.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op)))
    out.alpha_composite(sh)
    out.alpha_composite(im, (pad, pad))
    return out


def star_im(r_out, r_in, n, fill, outline=None, width=0, ss=2) -> Image.Image:
    s = int(r_out * 2 + 8)
    im = Image.new("RGBA", (s * ss, s * ss), (0, 0, 0, 0))
    pts = []
    for i in range(2 * n):
        r = (r_out if i % 2 == 0 else r_in) * ss
        a = math.pi * i / n - math.pi / 2
        pts.append((s * ss / 2 + r * math.cos(a), s * ss / 2 + r * math.sin(a)))
    ImageDraw.Draw(im).polygon(pts, fill=fill, outline=outline, width=width * ss)
    return im.resize((s, s), Image.LANCZOS)


def paste_c(dst: Image.Image, src: Image.Image, cx, cy):
    dst.alpha_composite(src, (int(cx - src.width / 2), int(cy - src.height / 2)))


# ---------- анимация ----------
def ease(x):
    return C.ease(x)


def eob(x, s=1.70158):
    """easeOutBack — «выстрел» с перелётом."""
    x = min(1.0, max(0.0, x)) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def eo(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def win(T, a, b, fi=0.18, fo=0.18):
    """Прозрачность окна [a, b] с появлением/исчезновением."""
    if T < a or T > b:
        return 0.0
    return min(1.0, (T - a) / fi if fi else 1.0, (b - T) / fo if fo else 1.0)


# ---------- звук ----------
def _st(x):
    return np.stack([x, x], 1).astype(np.float32)


def band(x, sr, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    m = np.clip((f - lo * 0.8) / (lo * 0.4 + 1e-9), 0, 1) * np.clip((hi * 1.2 - f) / (hi * 0.4), 0, 1)
    return np.fft.irfft(X * m, len(x))


def snd(kind: str, rnd: np.random.Generator, dur: float | None = None) -> np.ndarray:
    """Синтез звуков жанров (стерео float32 48 кГц)."""
    if kind == "whistle":       # судейский свисток с «горошиной»
        d = dur or 0.35
        n = int(d * SR); t = np.arange(n) / SR
        f = 2950 + 60 * np.sin(2 * np.pi * 5 * t)
        ph = 2 * np.pi * np.cumsum(f) / SR
        am = 0.65 + 0.35 * np.sin(2 * np.pi * 31 * t)
        env = np.minimum(1, t / 0.012) * np.minimum(1, (d - t) / 0.04)
        x = (np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.05 * rnd.standard_normal(n)) * am * env * 0.32
        return _st(x)
    if kind == "crowd":         # гул стадиона
        d = dur or 2.0
        n = int(d * SR)
        x = band(rnd.standard_normal(n), SR, 250, 2600)
        voices = np.zeros(n); t = np.arange(n) / SR
        for _ in range(14):
            f0 = rnd.uniform(160, 420)
            v = np.sign(np.sin(2 * np.pi * np.cumsum(f0 * (1 + 0.03 * np.sin(2 * np.pi * rnd.uniform(3, 7) * t + rnd.uniform(0, 6)))) / SR))
            voices += v * (0.5 + 0.5 * np.sin(2 * np.pi * rnd.uniform(0.2, 0.9) * t + rnd.uniform(0, 6)))
        voices = band(voices, SR, 400, 1800)
        x = x / (np.abs(x).max() + 1e-9) * 0.6 + voices / (np.abs(voices).max() + 1e-9) * 0.4
        return _st(x * 0.5)
    if kind == "horn":          # дудка стадиона
        n = int(0.7 * SR); t = np.arange(n) / SR
        x = sum(((2 * ((f * t) % 1) - 1)) for f in (233, 294, 349)) / 3
        x = band(x, SR, 150, 3000) * np.minimum(1, t / 0.03) * np.minimum(1, (0.7 - t) / 0.1) * 0.35
        return _st(x)
    if kind == "kick":
        n = int(0.18 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * np.cumsum(140 * np.exp(-t * 25) + 55) / SR) * np.exp(-t * 22) * 0.9 + rnd.standard_normal(n) * np.exp(-t * 200) * 0.3
        return _st(x)
    if kind == "shutter":       # затвор камеры
        n = int(0.16 * SR); t = np.arange(n) / SR
        x = np.zeros(n)
        for t0, a in ((0.0, 0.5), (0.07, 0.35)):
            m = t >= t0
            x[m] += band(rnd.standard_normal(m.sum()), SR, 1500, 7000) * np.exp(-(t[m] - t0) * 120) * a
        return _st(x)
    if kind == "birds":         # щебет
        d = dur or 2.0
        n = int(d * SR); x = np.zeros(n)
        tt = 0.05
        while tt < d - 0.2:
            for k in range(rnd.integers(2, 5)):
                m = int(rnd.uniform(0.05, 0.09) * SR); t = np.arange(m) / SR
                f = rnd.uniform(3200, 4800) + rnd.uniform(-1500, 1500) * (t / t[-1])
                c = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / t[-1]) ** 2 * 0.12
                i = int((tt + k * 0.11) * SR)
                x[i:i + m] += c[:max(0, min(m, n - i))]
            tt += rnd.uniform(0.5, 1.1)
        return _st(x)
    if kind == "wind":
        d = dur or 2.0
        n = int(d * SR); t = np.arange(n) / SR
        x = band(rnd.standard_normal(n), SR, 80, 700) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.23 * t))
        return _st(x / (np.abs(x).max() + 1e-9) * 0.25)
    if kind == "paper":
        n = int(0.3 * SR); t = np.arange(n) / SR
        x = band(rnd.standard_normal(n), SR, 1200, 8000) * np.sin(np.pi * t / t[-1]) ** 1.5 * 0.35
        return _st(x)
    if kind == "stamp":
        n = int(0.3 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 85 * t) * np.exp(-t * 18) * 0.9 + rnd.standard_normal(n) * np.exp(-t * 90) * 0.35
        return _st(x)
    if kind == "sparkle":
        n = int(0.9 * SR); t = np.arange(n) / SR; x = np.zeros(n)
        for i, f in enumerate((1047, 1319, 1568, 2093, 2637)):
            m = t >= i * 0.055
            tt = t[m] - i * 0.055
            x[m] += (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * np.exp(-tt * 6) * 0.12
        return _st(x)
    if kind == "tada":          # «та-да!» медь
        n = int(1.0 * SR); t = np.arange(n) / SR; x = np.zeros(n)
        for t0, ln, g in ((0.0, 0.1, 0.7), (0.14, 0.86, 1.0)):
            m = (t >= t0) & (t < t0 + ln)
            tt = t[m] - t0
            s = sum(((2 * ((f * tt) % 1) - 1)) for f in (523, 659, 784, 1047)) / 4
            x[m] += s * np.minimum(1, tt / 0.01) * np.exp(-tt * (12 if ln < 0.2 else 2.5)) * g * 0.35
        return _st(band(x, SR, 200, 5000))
    if kind == "scribble":      # маркер зачёркивает
        n = int(0.4 * SR); t = np.arange(n) / SR
        x = band(rnd.standard_normal(n), SR, 900, 5000) * (0.5 + 0.5 * np.abs(np.sin(2 * np.pi * 9 * t))) * np.sin(np.pi * t / t[-1]) * 0.4
        return _st(x)
    if kind == "boing":
        n = int(0.4 * SR); t = np.arange(n) / SR
        f = 220 + 180 * np.exp(-t * 6) * np.sin(2 * np.pi * 14 * t)
        return _st(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7) * 0.4)
    return C.sfx(kind, rnd)


# ---------- сборка ----------
class Timeline:
    """Сегменты в кадрах; T(t) — где кадр основы t оказывается в ролике."""

    def __init__(self, segs):
        self.items, F0 = [], 0
        for s in segs:
            k = s[0]
            if k == "base":
                f0, f1 = round(s[1] * FPS), round(s[2] * FPS); n = f1 - f0
                it = dict(kind=k, f0=f0, n=n)
            elif k == "hold":
                it = dict(kind=k, f0=round(s[1] * FPS), n=round(s[2] * FPS), name=s[3] if len(s) > 3 else "")
            elif k == "replay":
                f0, f1 = round(s[1] * FPS), round(s[2] * FPS)
                it = dict(kind=k, f0=f0, f1=f1, speed=s[3], n=int((f1 - f0) / s[3]), name=s[4] if len(s) > 4 else "")
            else:
                it = dict(kind="gen", n=round(s[1] * FPS), name=s[2])
            it["F0"] = F0
            F0 += it["n"]
            self.items.append(it)
        self.N = F0

    def T(self, t: float) -> float:
        f = t * FPS
        for it in self.items:
            if it["kind"] == "base" and it["f0"] <= f <= it["f0"] + it["n"]:
                return (it["F0"] + f - it["f0"]) / FPS
        raise ValueError(t)

    def start(self, name) -> float:
        for it in self.items:
            if it.get("name") == name:
                return it["F0"] / FPS
        raise KeyError(name)


class Ctx:
    __slots__ = ("T", "t", "kind", "i", "n", "name")


class Base:
    def __init__(self, P, st, cache_rng):
        self.P, self.st, self.dev = P, st, C.Device()
        self.rd_a = C.Reader(0.0, 21.0 + P.t_find)
        self.rd_b = None
        self.bc = {}
        self.rng = [(round(a * FPS), round(b * FPS)) for a, b in cache_rng]
        self.cache = {}

    def frame(self, f: int):
        t = f / FPS
        s = frame_spec(t, self.P, self.st)
        if s["bg"] < 32.0:
            src = self.rd_a.at(s["bg"])
        else:
            self.rd_b = self.rd_b or C.Reader(32.4, 35.6)
            src = self.rd_b.at(s["bg"])
        fr = src.half()
        if s.get("blur", 0) > 0:
            key = (s["bg"] >= 32.0, round(s["bg"] * C.SRC_FPS))
            if key not in self.bc:
                self.bc.clear()
                self.bc[key] = C.blur(src) * 0.62
            fr = fr * (1 - s["blur"]) + self.bc[key] * s["blur"]
        if s.get("phone") is not None:
            fr = self.dev.paste(fr, s["phone"], s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
        if any(a <= f < b for a, b in self.rng):
            self.cache[f] = fr.clamp(0, 255).byte().cpu()
        return fr

    def close(self):
        self.rd_a.close()
        self.rd_b and self.rd_b.close()


def base_audio(P: Plan, st: dict, n_frames: int, seed: int = 0):
    """Голос Егора и звуки основы на времени основы (как build_audio, без музыки и нормализации)."""
    rnd = np.random.default_rng(seed)
    total = (n_frames + 30) * SPF
    voice = np.zeros((total, 2), np.float32)
    fx = np.zeros_like(voice)

    def put(buf, x, t):
        i = int(t * SR); j = min(len(buf), i + len(x))
        if j > i:
            buf[i:j] += x[:j - i]

    def piece(a, b, t, fi=0.01, fo=0.04):
        x = C._wav(C.VOC, a, b - a)
        n1, n2 = int(fi * SR), int(fo * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]; x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put(voice, x, t)

    piece(0.0, 20.55, 0.0)
    piece(26.0, 31.95, P.t_find)
    piece(32.4, 35.55, P.t_out)
    for t, k in [(11.75, "whoosh"), (14.88, "whoosh"), (20.6, "whoosh"), (P.t_out, "whoosh"), (17.3, "tap"), (P.t_find + 0.95, "tap"), (P.t_full, "ding")]:
        put(fx, C.sfx(k, rnd) * (0.8 if k == "whoosh" else 1.0), t)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put(fx, C.sfx("click", rnd) * 0.7, P.t_type + f / FPS)
    return voice, fx


def mix_audio(hk, P, st, tm: Timeline, out_wav: Path, seed=0):
    voice_b, fx_b = base_audio(P, st, int(P.t_end * FPS) + 2, seed)
    total = (tm.N + 10) * SPF
    voice = np.zeros((total, 2), np.float32)
    fx = np.zeros_like(voice)
    fade = int(0.008 * SR)
    for it in tm.items:
        if it["kind"] != "base":
            continue
        a, b, A = it["f0"] * SPF, (it["f0"] + it["n"]) * SPF, it["F0"] * SPF
        for src, dst in ((voice_b, voice), (fx_b, fx)):
            seg = src[a:b].copy()
            seg[:fade] *= np.linspace(0, 1, fade)[:, None]; seg[-fade:] *= np.linspace(1, 0, fade)[:, None]
            dst[A:A + len(seg)] += seg
    rnd = np.random.default_rng(seed + 7)
    extra = np.zeros_like(voice)
    for ev in hk.sfx_out(P, tm):
        T, k = ev[0], ev[1]
        g = ev[2] if len(ev) > 2 else 1.0
        x = k if isinstance(k, np.ndarray) else snd(k, rnd)
        i = int(T * SR); j = min(total, i + len(x))
        if j > i:
            extra[i:j] += x[:j - i] * g
    mix = voice + fx * 0.6 + extra
    bed = hk.bed(total, P, tm) if hasattr(hk, "bed") else None
    if bed is not None:
        mix += bed[:total]
    music = getattr(hk, "music", None)
    if music:
        m = C._wav(Path(music), getattr(hk, "music_t0", 0.0))
        m = np.tile(m, (int(math.ceil(total / len(m))), 1))[:total]
        env = np.abs(voice).max(1)
        k = int(0.25 * SR)
        c = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
        idx = np.arange(len(env))
        lo, hi = np.clip(idx - k // 2, 0, len(env)), np.clip(idx + k // 2, 0, len(env))
        env = ((c[hi] - c[lo]) / np.maximum(1, hi - lo)).astype(np.float32)
        duck = 1 - 0.55 * np.clip(env / 0.05, 0, 1)
        g = 10 ** (getattr(hk, "music_db", -22) / 20)
        fd = np.ones(total, np.float32); nf = int(1.0 * SR); end = tm.N * SPF
        fd[end - nf:end] = np.linspace(1, 0, nf); fd[end:] = 0
        fi = int(0.05 * SR); fd[:fi] *= np.linspace(0, 1, fi)
        mix += m * (g * duck * fd)[:, None] / max(1e-6, np.abs(m).max())
    mix = np.clip(mix[:tm.N * SPF], -1, 1).astype(np.float32)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), str(out_wav)], input=mix.tobytes(), check=True)


def render(a: dict, st: dict, out: Path, hk, seed: int = 0) -> Path:
    P = Plan(typing_s=len(st["plan"]) / FPS, **hk.plan_kw())
    tm = Timeline(hk.segments(P))
    hk.tm = tm
    if hasattr(hk, "prepare"):
        hk.prepare(P, tm)
    wav = out.with_suffix(".wav")
    mix_audio(hk, P, st, tm, wav, seed)
    base = Base(P, st, hk.cache(P) if hasattr(hk, "cache") else [])
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(wav), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                            "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                            "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    c = Ctx()
    for it in tm.items:
        c.kind, c.n, c.name = it["kind"], it["n"], it.get("name", "")
        hold = None
        for i in range(it["n"]):
            c.i, c.T = i, (it["F0"] + i) / FPS
            if it["kind"] == "base":
                f = it["f0"] + i
                c.t = f / FPS
                fr = base.frame(f)
            elif it["kind"] == "hold":
                c.t = it["f0"] / FPS
                if hold is None:
                    hold = base.frame(it["f0"]).clone()
                fr = hold.clone()
            elif it["kind"] == "replay":
                x = it["f0"] + i * it["speed"]
                f0 = int(x); k = x - f0
                A = base.cache.get(f0); B = base.cache.get(min(f0 + 1, it["f1"] - 1), A)
                fr = (A.to(DEV).half() * (1 - k) + B.to(DEV).half() * k)
                c.t = x / FPS
            else:
                c.t = -1
                fr = hk.gen(it["name"], i, it["n"], P)
            fr = hk.overlay(fr, c, P)
            enc.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())
    enc.stdin.close(); enc.wait()
    base.close()
    wav.unlink(missing_ok=True)
    torch.cuda.empty_cache()
    return out


def main(Hooks, argv):
    """python es_ya_c_<имя>.py <answers.json> <idx> <out.mp4>"""
    import json, time
    from es_ya_phone import Phone
    ans = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    a = ans[int(argv[2])] if isinstance(ans, list) else ans
    t0 = time.time()
    ph = Phone(); st = ph.states(a); ph.close()
    t1 = time.time()
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        hk = Hooks(a)
        render(a, st, Path(argv[3]), hk)
    print(f"screens {t1 - t0:.1f}s, render {time.time() - t1:.1f}s")
