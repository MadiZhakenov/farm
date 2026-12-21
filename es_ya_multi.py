"""Яндекс «ES YA»: общие детали концепций с несколькими вопросами (21 Новый год, 22 Один день, 37 Топ-3).
Спрайты (PIL RGBA → torch half cuda, готовятся один раз), текст брендовым шрифтом с мягкой тенью, наложение срезами;
быстрые ответы — экраны es_ya_phone.Phone().states(ответ) (кэш на диске), телефон влетает → допечатка → «Найти» → ответ.
Основу (es_ya_core / es_ya_phone / es_ya_screen) не трогаем.
"""
from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as C

ROOT = C.ROOT
WORK = ROOT / "output/_work/es_ya"
CACHE = WORK / "cache"
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID"
DEV, W, H, FPS = C.DEV, C.W, C.H, C.FPS
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (0, 0, 0), (255, 255, 255)
FONTS = dict(heavy="4_display-heavy.woff2", bold="4_display-bold.woff2", medium="4_display-medium.woff2",
             tbold="4_text-bold.woff2", tmedium="4_text-medium.woff2", tregular="4_text-regular.woff2")
_F: dict = {}


def font(kind: str, size: int):
    if (kind, size) not in _F:
        _F[kind, size] = ImageFont.truetype(str(ROOT / "fonts/ys_yandex" / FONTS[kind]), size)
    return _F[kind, size]


def answer(q: str) -> dict:
    A = json.loads((WORK / "es_ya_answers.json").read_text(encoding="utf-8"))
    return next(a for a in A if a["q"] == q)


# ---------- easing ----------
def clamp01(x): return min(1.0, max(0.0, x))
def e_out(x): x = clamp01(x); return 1 - (1 - x) ** 3
def e_in(x): x = clamp01(x); return x * x * x
def e_back(x, s=1.7):
    x = clamp01(x); x -= 1
    return x * x * ((s + 1) * x + s) + 1


# ---------- картинки ----------
def _parse(line: str):
    out, acc = [], False
    for i, part in enumerate(line.split("*")):
        if part:
            out.append((part, i % 2 == 1))
    return out


def text_img(text: str, kind="heavy", size=80, fill=WHT, accent=YEL, shadow=0.55, sblur=12, sdy=5, lh=1.08, align="center",
             pad=36) -> Image.Image:
    """Текст (строки через \\n, *слово* — акцентным цветом) с мягкой тенью."""
    fnt = font(kind, size)
    dd = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = [_parse(l) for l in text.split("\n")]
    wid = [sum(dd.textlength(s, font=fnt) for s, _ in l) for l in lines]
    asc, desc = fnt.getmetrics()
    lhp = int(size * lh)
    mw = int(max(wid)) + 2
    iw, ih = mw + 2 * pad, lhp * (len(lines) - 1) + asc + desc + 2 * pad
    img = Image.new("RGBA", (iw, ih), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    m = Image.new("L", (iw, ih), 0); dm = ImageDraw.Draw(m)
    for i, l in enumerate(lines):
        x = pad + ((mw - wid[i]) / 2 if align == "center" else (mw - wid[i] if align == "right" else 0))
        y = pad + i * lhp
        for s, a in l:
            d.text((x, y), s, font=fnt, fill=(accent if a else fill) + (255,))
            dm.text((x, y), s, font=fnt, fill=255)
            x += dd.textlength(s, font=fnt)
    if shadow <= 0:
        return img
    sh = m.filter(ImageFilter.GaussianBlur(sblur)).point(lambda v: int(v * shadow))
    base = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
    sl = Image.new("RGBA", (iw, ih), (0, 0, 0, 255)); sl.putalpha(sh)
    base.paste(sl, (0, sdy), sl)
    return Image.alpha_composite(base, img)


def rrect_img(w, h, r, fill, outline=None, width=0, ss=3) -> Image.Image:
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], r * ss, fill=fill, outline=outline, width=width * ss)
    return im.resize((w, h), Image.LANCZOS)


def icon_img(kind: str, sz: int, color=WHT, bg=None, ss=4) -> Image.Image:
    """check / cross / clock / sun / moon / star — векторные значки (без эмодзи)."""
    S = sz * ss
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = color + (255,)
    if bg:
        d.ellipse([0, 0, S - 1, S - 1], fill=bg + (255,))
    lw = max(2, int(S * 0.1))
    if kind == "check":
        d.line([(S * .27, S * .52), (S * .44, S * .69), (S * .74, S * .34)], fill=c, width=lw, joint="curve")
    elif kind == "cross":
        a, b = S * .32, S * .68
        d.line([(a, a), (b, b)], fill=c, width=lw); d.line([(a, b), (b, a)], fill=c, width=lw)
    elif kind == "clock":
        d.ellipse([S * .08, S * .08, S * .92, S * .92], outline=c, width=lw)
        d.line([(S * .5, S * .5), (S * .5, S * .25)], fill=c, width=lw); d.line([(S * .5, S * .5), (S * .68, S * .6)], fill=c, width=lw)
    elif kind == "sun":
        import math
        d.ellipse([S * .28, S * .28, S * .72, S * .72], fill=c)
        for k in range(8):
            a = k * math.pi / 4
            d.line([(S / 2 + math.cos(a) * S * .33, S / 2 + math.sin(a) * S * .33), (S / 2 + math.cos(a) * S * .46, S / 2 + math.sin(a) * S * .46)],
                   fill=c, width=lw)
    elif kind == "moon":
        m = Image.new("L", (S, S), 0); dm = ImageDraw.Draw(m)
        dm.ellipse([S * .12, S * .12, S * .88, S * .88], fill=255); dm.ellipse([S * .34, S * .02, S * 1.04, S * .72], fill=0)
        col = Image.new("RGBA", (S, S), c); im.paste(col, (0, 0), m)
    return im.resize((sz, sz), Image.LANCZOS)


def pill_img(text, kind="bold", size=44, bg=(0, 0, 0, 150), fg=WHT, icon=None, icon_bg=None, icon_fg=WHT, h=None, padx=30, r=None):
    """Плашка: [значок] текст, скруглённая."""
    t = text_img(text, kind, size, fill=fg, shadow=0, pad=0)
    h = h or int(size * 1.9)
    isz = int(h * 0.62) if icon else 0
    w = padx * 2 + t.width + (isz + 16 if icon else 0)
    im = rrect_img(w, h, r if r is not None else h // 2, bg)
    x = padx
    if icon:
        im.alpha_composite(icon_img(icon, isz, icon_fg, icon_bg), (x - 6, (h - isz) // 2)); x += isz + 10
    asc, desc = font(kind, size).getmetrics()
    im.alpha_composite(t, (x, (h - (asc + desc)) // 2 + 2))
    return im


def soft_shadow(img: Image.Image, op=0.45, blur=18, dy=8, pad=30) -> Image.Image:
    a = img.split()[3]
    out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    m = Image.new("L", out.size, 0); m.paste(a, (pad, pad + dy))
    m = m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    sl = Image.new("RGBA", out.size, (0, 0, 0, 255)); sl.putalpha(m)
    out = Image.alpha_composite(out, sl)
    out.alpha_composite(img, (pad, pad))
    return out


class Sprite:
    """RGBA → torch half cuda один раз; масштабы — кэш (≤ 24)."""

    def __init__(self, img: Image.Image):
        t = torch.from_numpy(np.asarray(img.convert("RGBA"), dtype=np.uint8).copy()).to(DEV)
        self.rgb, self.a = t[..., :3].half(), (t[..., 3:4].half() / 255)
        self.h, self.w = t.shape[:2]
        self._sc: dict = {}

    def scaled(self, s: float):
        s = round(s, 2)
        if abs(s - 1) < 1e-3:
            return self.rgb, self.a
        if s not in self._sc:
            hh, ww = max(1, round(self.h * s)), max(1, round(self.w * s))
            pm = torch.cat([self.rgb * self.a, self.a], 2).permute(2, 0, 1)[None].float()
            r = F.interpolate(pm, size=(hh, ww), mode="bilinear", align_corners=False, antialias=s < 1)[0].permute(1, 2, 0)
            a = r[..., 3:4].clamp(0, 1)
            self._sc[s] = ((r[..., :3] / a.clamp(min=1e-3)).clamp(0, 255).half(), a.half())
            if len(self._sc) > 24:
                self._sc.pop(next(iter(self._sc)))
        return self._sc[s]


def put(fr, sp: Sprite, cx, cy, alpha=1.0, scale=1.0, left=None):
    """Наложение спрайта по центру (cx, cy) (или левым краем left)."""
    if alpha <= 0.004 or scale <= 0.01:
        return fr
    rgb, a = sp.scaled(scale)
    h, w = a.shape[:2]
    x = int(round(left if left is not None else cx - w / 2)); y = int(round(cy - h / 2))
    y0, y1, x0, x1 = max(0, y), min(fr.shape[0], y + h), max(0, x), min(fr.shape[1], x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + rgb[y0 - y:y1 - y, x0 - x:x1 - x] * aa
    return fr


def gradient(top, bottom, glow=None) -> torch.Tensor:
    k = torch.linspace(0, 1, H, device=DEV)[:, None, None]
    g = torch.tensor(top, device=DEV).float() * (1 - k) + torch.tensor(bottom, device=DEV).float() * k
    g = g.expand(H, W, 3).clone()
    if glow:  # (cx, cy, r, color, strength)
        for cx, cy, r, col, s in glow:
            yy = torch.arange(H, device=DEV).float()[:, None]; xx = torch.arange(W, device=DEV).float()[None]
            m = torch.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))[..., None] * s
            g = g * (1 - m) + torch.tensor(col, device=DEV).float() * m
    return g.half()


def dots_tex(n, rmin, rmax, seed, blur=2.0) -> torch.Tensor:
    """Альфа-текстура точек (снег / звёзды) H×W half."""
    rnd = np.random.default_rng(seed)
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im)
    for _ in range(n):
        x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(rmin, rmax)
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(rnd.uniform(120, 255)))
    im = im.filter(ImageFilter.GaussianBlur(blur))
    return (torch.from_numpy(np.asarray(im).copy()).to(DEV).half() / 255)[..., None]


def add_white(fr, a, op):
    return fr * (1 - a * op) + 255 * a * op


def flash(fr, k):
    """Белая вспышка k 0..1."""
    return fr if k <= 0 else fr * (1 - k) + 255 * k


def shake(fr, dx, dy):
    if dx == 0 and dy == 0:
        return fr
    p = max(abs(dx), abs(dy))
    x = F.pad(fr.permute(2, 0, 1)[None].float(), (p, p, p, p), mode="replicate")
    x = x[..., p - dy:p - dy + H, p - dx:p - dx + W]
    return x[0].permute(1, 2, 0).half().contiguous()


def zoom(fr, s):
    """Наезд от центра (s ≥ 1)."""
    if s <= 1.001:
        return fr
    hh, ww = int(H / s) // 2 * 2, int(W / s) // 2 * 2
    y0, x0 = (H - hh) // 2, (W - ww) // 2
    x = fr[y0:y0 + hh, x0:x0 + ww].permute(2, 0, 1)[None].float()
    return F.interpolate(x, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


# ---------- быстрые ответы ----------
def quick_states(answers: list[dict]) -> list[dict]:
    """Экраны Phone().states() для нескольких ответов; кэш на диске (повторный рендер — без браузера)."""
    out, need = [], []
    for a in answers:
        key = hashlib.md5(json.dumps(a, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
        p = CACHE / f"multi_{key}.pkl"
        out.append(pickle.loads(p.read_bytes()) if p.exists() else None)
        if out[-1] is None:
            need.append((len(out) - 1, a, p))
    if need:
        from es_ya_phone import Phone
        ph = Phone()
        for i, a, p in need:
            out[i] = ph.states(a)
            CACHE.mkdir(parents=True, exist_ok=True); p.write_bytes(pickle.dumps(out[i]))
        ph.close()
    return out


class Quick:
    """Быстрый настоящий ответ: телефон влетает снизу, вопрос допечатывается, «Найти», «Готовлю ответ…», ответ по словам,
    целиком (ding), улёт вверх с размытием."""

    def __init__(self, st, dev, scale=0.74, top=500, dur=2.6, t_in=0.28, t_type=0.78, typed0=0.35):
        self.st, self.dev, self.scale, self.top, self.dur = st, dev, scale, top, dur
        self.t_in, self.t_type, self.typed0 = t_in, t_type, typed0
        self.t_find, self.t_load = t_type, t_type + 0.14
        self.t_stream = t_type + 0.34
        self.t_full = t_type + 0.72
        self.t_out = dur - 0.24

    def spec(self, t):
        T, sc = self.top, self.scale
        if t < self.t_in:
            k = t / self.t_in
            top = 1920 + (T - 1920) * e_out(k)
            vy = (T - 1920) * 3 * (1 - k) ** 2 / self.t_in / FPS
        elif t > self.t_out:
            k = (t - self.t_out) / (self.dur - self.t_out)
            end = -C.DH * sc - 150
            top, vy = T + (end - T) * k * k, (end - T) * 2 * k / (self.dur - self.t_out) / FPS
        else:
            top, vy = T, 0.0
        st = self.st
        if t < self.t_find:
            n = len(st["input"])
            fr = self.typed0 + (1 - self.typed0) * clamp01(t / self.t_type)
            png = st["input"][min(n - 1, int(round(fr * (n - 1))))]
        elif t < self.t_load:
            png = st["find"]
        elif t < self.t_stream:
            png = st["loading"]
        elif t < self.t_full:
            s = st["stream"]
            png = s[min(len(s) - 1, 3 + int((t - self.t_stream) / (self.t_full - self.t_stream) * (len(s) - 3)))]
        else:
            png = st["full"]
        return png, top, vy

    def paste(self, fr, t):
        png, top, vy = self.spec(t)
        return self.dev.paste(fr, png, top, vy, scale=self.scale)

    def sfx(self, t0):
        ev = [(t0, "whoosh"), (t0 + self.t_find + 0.02, "tap"), (t0 + self.t_full, "ding"), (t0 + self.t_out, "whoosh")]
        ev += [(t0 + 0.05 + i * 2 / FPS, "click") for i in range(int((self.t_type - 0.05) * FPS / 2))]
        return ev


# ---------- звуки ----------
SR = C.SR


def tock(rnd, f=1700, amp=0.35):
    n = int(0.05 * SR); t = np.arange(n) / SR
    x = np.sin(2 * np.pi * f * t) * np.exp(-t * 160) * amp + rnd.standard_normal(n) * np.exp(-t * 500) * 0.08
    return np.stack([x, x], 1).astype(np.float32)


def firework(rnd, amp=0.6):
    """Свист + хлопок + треск."""
    n1 = int(0.45 * SR); t = np.arange(n1) / SR
    f = 900 + 1800 * t / t[-1]
    wh = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.06 * (t / t[-1])
    n2 = int(1.4 * SR); t2 = np.arange(n2) / SR
    bang = rnd.standard_normal(n2) * np.exp(-t2 * 9) * 0.7 + np.sin(2 * np.pi * 60 * t2) * np.exp(-t2 * 6) * 0.6
    cr = np.zeros(n2)
    for _ in range(60):
        i = int(rnd.uniform(0.15, 1.2) * SR); m = int(0.006 * SR)
        cr[i:i + m] += rnd.standard_normal(m) * 0.35 * np.exp(-np.arange(m) / m * 3)
    x = np.concatenate([wh, (bang + cr)]) * amp
    return np.stack([x, x * 0.95], 1).astype(np.float32)


# ---------- салют ----------
class Fireworks:
    """Частицы на видеокарте: точки в половинном разрешении + хвосты (затухание) + свечение."""

    def __init__(self, bursts, seed=0):
        g = torch.Generator(device="cpu").manual_seed(seed)
        self.b = []
        for t0, cx, cy, col in bursts:
            n = 140
            ang = torch.rand(n, generator=g) * 6.2832
            sp = 260 + torch.rand(n, generator=g) * 420
            self.b.append((t0, cx, cy, torch.tensor(col, dtype=torch.float32, device=DEV),
                           (torch.cos(ang) * sp).to(DEV), (torch.sin(ang) * sp).to(DEV)))
        self.acc = torch.zeros(3, H // 2, W // 2, device=DEV)

    def step(self, t):
        self.acc *= 0.74
        for t0, cx, cy, col, vx, vy in self.b:
            dt = t - t0
            if dt < 0 or dt > 1.7:
                continue
            drag = (1 - torch.exp(torch.tensor(-2.2 * dt))) / 2.2
            x = (cx + vx * drag) / 2; y = (cy + vy * drag + 260 * dt * dt) / 2
            ok = (x >= 0) & (x < W // 2 - 1) & (y >= 0) & (y < H // 2 - 1)
            xi, yi = x[ok].long(), y[ok].long()
            v = (1 - dt / 1.7) ** 1.4 * 2.5
            for c in range(3):
                self.acc[c].index_put_((yi, xi), torch.full_like(xi, 1, dtype=torch.float32) * col[c] / 255 * v, accumulate=True)

    def draw(self, fr):
        a = self.acc[None]
        g = F.avg_pool2d(F.avg_pool2d(a, 5, 1, 2), 9, 1, 4) * 6
        m = (a + g).clamp(0, 1.6)
        up = F.interpolate(m, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
        return (fr + up * 255).clamp(0, 255)


def run(name: str, out: str):
    """Сборка концепции: экраны всех вопросов из кэша (браузер — только при первом запуске), очередь gpu_slot, основа render."""
    import importlib
    from core.gpu_slots import gpu_slot
    ans = json.loads((WORK / f"tests/ans_{name}.json").read_text(encoding="utf-8"))
    st = quick_states([ans[0]])[0]
    hooks = importlib.import_module("es_ya_c_" + name).Hooks(ans[0])
    with gpu_slot():
        C.render(ans[0], st, Path(out), hooks=hooks)


if __name__ == "__main__":
    import sys
    run(sys.argv[1], sys.argv[2])
