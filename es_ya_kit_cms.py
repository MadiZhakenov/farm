"""Общие помощники концепций ES YA #23 chat, #35 myth, #44 sendto: спрайты на видеокарте, текст YS, иконки, звуки.

Графика рисуется один раз (PIL ×2 → уменьшение, RGBA → torch half cuda, предумноженная), в кадре — только наложение срезами.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as core
from core.safe_zones import check_box

ROOT = core.ROOT
FD = ROOT / "fonts/ys_yandex"
W, H, FPS, SR, DEV = core.W, core.H, core.FPS, core.SR, core.DEV
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (16, 16, 18), (255, 255, 255)
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
SAFE = (140, 200, 940, 1540)
SS = 2  # рисуем вдвое крупнее → ровные края

_fonts: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    k = (name, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)
    return _fonts[k]


# ---------- движение ----------
def clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def ease_out(x: float) -> float:
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x: float) -> float:
    x = clamp01(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_in(x: float) -> float:
    x = clamp01(x)
    return x ** 3


def pop(dt: float, dur: float = 0.26, s0: float = 0.55, over: float = 0.07) -> float:
    """Масштаб «выскакивания»: s0 → 1+over → 1 за dur."""
    if dt <= 0:
        return s0
    x = dt / dur
    if x >= 1:
        return 1.0
    if x < 0.6:
        return s0 + (1 + over - s0) * ease_out(x / 0.6)
    return 1 + over - over * ease_in_out((x - 0.6) / 0.4)


# ---------- спрайты ----------
class Spr:
    """RGBA → torch half на видеокарте, цвет предумножен на альфу."""

    def __init__(self, img: Image.Image | None = None, x: float = 0, y: float = 0, p=None, a=None):
        if img is not None:
            arr = np.asarray(img.convert("RGBA"), dtype=np.float32)
            al = arr[..., 3:4] / 255.0
            p = torch.from_numpy(arr[..., :3] * al).to(DEV).half()
            a = torch.from_numpy(al[..., 0].copy()).to(DEV).half()
        self.p, self.a = p, a
        self.x, self.y = float(x), float(y)
        self.h, self.w = self.a.shape

    def at(self, x: float, y: float) -> "Spr":
        self.x, self.y = float(x), float(y)
        return self

    @property
    def box(self):
        return int(self.x), int(self.y), int(self.x + self.w), int(self.y + self.h)


def put(fr: torch.Tensor, s: Spr, x: float | None = None, y: float | None = None, scale: float = 1.0, alpha: float = 1.0,
        anchor=(0.5, 0.5), clip=None, crop_w: float = 1.0) -> torch.Tensor:
    """Наложение спрайта срезом (на месте). x, y — левый верх при масштабе 1; масштаб — вокруг точки anchor (доли спрайта);
    clip=(y_top, y_bottom) — обрезка по высоте; crop_w — показать левую долю ширины (прорисовка линии)."""
    if alpha <= 0.003 or scale <= 0.02:
        return fr
    x = s.x if x is None else x
    y = s.y if y is None else y
    p, a = s.p, s.a
    if crop_w < 1.0:
        cw = int(round(s.w * clamp01(crop_w)))
        if cw <= 0:
            return fr
        p, a = p[:, :cw], a[:, :cw]
    if abs(scale - 1) > 1e-3:
        h2, w2 = max(2, round(a.shape[0] * scale)), max(2, round(a.shape[1] * scale))
        t = torch.cat([p, a[..., None]], 2).permute(2, 0, 1)[None].float()
        t = F.interpolate(t, size=(h2, w2), mode="bilinear", align_corners=False, antialias=scale < 1)[0].permute(1, 2, 0).half()
        p, a = t[..., :3], t[..., 3]
        x, y = x + anchor[0] * s.w * (1 - scale), y + anchor[1] * s.h * (1 - scale)
    x, y = int(round(x)), int(round(y))
    h, w = a.shape
    ylo, yhi = (0, H) if clip is None else (max(0, int(clip[0])), min(H, int(clip[1])))
    y0, y1, x0, x1 = max(ylo, y), min(yhi, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + p[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    return fr


def down(img: Image.Image) -> Image.Image:
    """Уменьшение картинки, нарисованной в SS раз крупнее."""
    return img.resize((max(1, img.width // SS), max(1, img.height // SS)), Image.LANCZOS)


def with_shadow(img: Image.Image, blur: int = 14, op: float = 0.55, off=(0, 6), pad: int = 30) -> tuple[Image.Image, int]:
    """Мягкая тень под содержимым → (картинка с полями pad, pad)."""
    big = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    big.alpha_composite(img, (pad, pad))
    a = big.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    sh = Image.new("RGBA", big.size, (0, 0, 0, 255))
    sh.putalpha(a)
    out = Image.new("RGBA", big.size, (0, 0, 0, 0))
    out.alpha_composite(sh, off)
    out.alpha_composite(big)
    return out, pad


def text_block(lines, fname: str, size: int, color=WHT, lh: float = 1.12, align: str = "center", shadow: bool = True,
               accent: dict | None = None, track: float = 0.0):
    """Строки текста (каждая — строка или список (кусок, цвет)) → (RGBA, pad, (x0,y0,x1,y1) текста внутри картинки).
    accent: {слово: цвет} — подсветка слов."""
    f = font(fname, size * SS)
    segs = []
    for ln in lines:
        if isinstance(ln, str):
            parts = []
            words = ln.split(" ")
            for i, wd in enumerate(words):
                col = (accent or {}).get(wd.strip("?!,.:;«»—"), color)
                parts.append((wd + (" " if i < len(words) - 1 else ""), col))
            segs.append(parts)
        else:
            segs.append(ln)
    widths = [sum(f.getlength(t) for t, _ in ln) for ln in segs]
    asc, desc = f.getmetrics()
    L = lh * size * SS
    w = int(max(widths)) + 8
    h = int(L * (len(segs) - 1) + asc + desc) + 8
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, (ln, lw) in enumerate(zip(segs, widths)):
        x = 4 + ((w - 8 - lw) / 2 if align == "center" else (w - 8 - lw if align == "right" else 0))
        for t, col in ln:
            d.text((x, 4 + i * L), t, font=f, fill=col)
            x += f.getlength(t)
    img = down(img)
    bb = img.getbbox() or (0, 0, img.width, img.height)
    if shadow:
        img, pad = with_shadow(img, blur=10, op=0.5, off=(0, 4), pad=24)
    else:
        pad = 0
    return img, pad, (bb[0] + pad, bb[1] + pad, bb[2] + pad, bb[3] + pad)


def rrect_img(w: int, h: int, r: float, fill, small_corner: str | None = None, r_small: float = 10,
              outline=None, width: int = 0) -> Image.Image:
    """Скруглённый прямоугольник (SS внутри); small_corner 'bl'/'br'/'tl'/'tr' — один угол острее (пузырь чата)."""
    img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    R, rs = r * SS, r_small * SS
    d.rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], R, fill=fill, outline=outline, width=width * SS)
    if small_corner:
        cx = 0 if small_corner[1] == "l" else w * SS - 2 * R
        cy = 0 if small_corner[0] == "t" else h * SS - 2 * R
        d.rounded_rectangle([cx, cy, cx + 2 * R - 1, cy + 2 * R - 1], rs, fill=fill)
    return down(img)


def circle_img(d_px: int, fill=None, grad=None, outline=None, width: int = 0) -> Image.Image:
    """Круг; grad=(цвет1, цвет2) — диагональный градиент."""
    n = d_px * SS
    m = Image.new("L", (n, n), 0)
    ImageDraw.Draw(m).ellipse([0, 0, n - 1, n - 1], fill=255)
    if grad:
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        k = ((xx + yy) / (2 * n))[..., None]
        arr = np.array(grad[0], np.float32) * (1 - k) + np.array(grad[1], np.float32) * k
        img = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).convert("RGBA")
    else:
        img = Image.new("RGBA", (n, n), fill)
    img.putalpha(m)
    if outline:
        ImageDraw.Draw(img).ellipse([width * SS / 2, width * SS / 2, n - 1 - width * SS / 2, n - 1 - width * SS / 2],
                                    outline=outline, width=width * SS)
    return down(img)


def share_icon(size: int, color=WHT, stroke: float = 0.15) -> Image.Image:
    """Своя иконка «переслать»: дуга снизу-слева вверх + наконечник вправо."""
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sw = int(n * stroke)
    cx, cy, r = n * 0.60, n * 0.98, n * 0.50
    d.arc([cx - r, cy - r, cx + r, cy + r], 180, 270, fill=color, width=sw)
    top = cy - r + sw / 2
    d.polygon([(n * 0.56, top - n * 0.25), (n * 0.95, top), (n * 0.56, top + n * 0.25)], fill=color)
    # скруглённый хвост
    d.ellipse([cx - r - 1, cy - sw * 0.5 - 1, cx - r + sw + 1, cy + sw * 0.5], fill=color)
    return down(img)


def check_img(size: int, frac: float, color=BLK, stroke: float = 0.13) -> Image.Image:
    """Галочка, прорисованная на долю frac (0..1)."""
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(0.22, 0.53), (0.42, 0.72), (0.79, 0.32)]
    pts = [(x * n, y * n) for x, y in pts]
    seg = [math.dist(pts[0], pts[1]), math.dist(pts[1], pts[2])]
    L = sum(seg) * clamp01(frac)
    sw = int(n * stroke)
    out = [pts[0]]
    if L <= seg[0]:
        k = L / seg[0]
        out.append((pts[0][0] + (pts[1][0] - pts[0][0]) * k, pts[0][1] + (pts[1][1] - pts[0][1]) * k))
    else:
        k = (L - seg[0]) / seg[1]
        out += [pts[1], (pts[1][0] + (pts[2][0] - pts[1][0]) * k, pts[1][1] + (pts[2][1] - pts[1][1]) * k)]
    if L > 1:
        d.line(out, fill=color, width=sw, joint="curve")
        for p in (out[0], out[-1]):
            d.ellipse([p[0] - sw / 2, p[1] - sw / 2, p[0] + sw / 2, p[1] + sw / 2], fill=color)
    return down(img)


def heart_img(size: int, color=RED) -> Image.Image:
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = n * 0.26
    d.ellipse([n * 0.5 - 2 * r, n * 0.12, n * 0.5, n * 0.12 + 2 * r], fill=color)
    d.ellipse([n * 0.5, n * 0.12, n * 0.5 + 2 * r, n * 0.12 + 2 * r], fill=color)
    d.polygon([(n * 0.5 - 2 * r + n * 0.012, n * 0.12 + r * 1.25), (n * 0.5 + 2 * r - n * 0.012, n * 0.12 + r * 1.25),
               (n * 0.5, n * 0.9)], fill=color)
    return down(img)


# ---------- кадры исходника ----------
def first_frame() -> torch.Tensor:
    """Ровно первый кадр основы (тот же путь распаковки, что в render)."""
    r = core.Reader(0.0, 0.4)
    f = r.at(0.0).clone()
    r.close()
    return f


def last_frame(P) -> torch.Tensor:
    """Ровно последний кадр основы."""
    n = int(P.t_end * FPS)
    t = (n - 1) / FPS
    src_t = 32.4 + (t - P.t_out)
    r = core.Reader(32.4, 35.6)
    f = r.at(src_t).clone()
    r.close()
    return f


def rrect_mask(h: int, w: int, r: float) -> torch.Tensor:
    return core._rrect(h, w, max(0.5, r)).half()


def blit_rect(fr: torch.Tensor, src: torch.Tensor, x: float, y: float, w: float, h: float, r: float, alpha: float = 1.0):
    """Кадр src (H×W×3) вписать в прямоугольник со скруглением r (видео-пузырь, раскрытие на весь экран)."""
    w, h = max(2, int(round(w))), max(2, int(round(h)))
    x, y = int(round(x)), int(round(y))
    if (w, h) == (W, H):
        img = src.half()
    else:
        img = F.interpolate(src.permute(2, 0, 1)[None].float(), size=(h, w), mode="bilinear", align_corners=False,
                            antialias=True)[0].permute(1, 2, 0).half()
    m = rrect_mask(h, w, r) * alpha
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    mm = m[y0 - y:y1 - y, x0 - x:x1 - x, None]
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - mm) + img[y0 - y:y1 - y, x0 - x:x1 - x] * mm
    return fr


def soft_shadow_rect(fr: torch.Tensor, x, y, w, h, r, op=0.5, spread=40, dy=18):
    """Мягкая тень под прямоугольником (дёшево: маска на 1/4 и размытие)."""
    x, y, w, h = int(x), int(y + dy), int(w), int(h)
    s = 4
    hh, ww = (h + 2 * spread) // s, (w + 2 * spread) // s
    m = torch.zeros(hh, ww, device=DEV)
    m[spread // s:spread // s + h // s, spread // s:spread // s + w // s] = core._rrect(h // s, w // s, r / s)
    k = max(3, spread // s | 1)
    m = F.avg_pool2d(m[None, None], k, stride=1, padding=k // 2)
    m = F.avg_pool2d(m, k, stride=1, padding=k // 2)[0, 0]
    m = F.interpolate(m[None, None], size=(hh * s, ww * s), mode="bilinear", align_corners=False)[0, 0].half() * op
    X, Y = x - spread, y - spread
    y0, y1, x0, x1 = max(0, Y), min(H, Y + m.shape[0]), max(0, X), min(W, X + m.shape[1])
    if y0 < y1 and x0 < x1:
        fr[y0:y1, x0:x1] *= (1 - m[y0 - Y:y1 - Y, x0 - X:x1 - X, None])
    return fr


# ---------- звук ----------
def _st(x: np.ndarray, gain: float = 1.0) -> np.ndarray:
    return (np.stack([x, x], 1) * gain).astype(np.float32)


def snd(kind: str, seed: int = 0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    if kind == "msg_in":       # мягкий двухтоновый сигнал входящего
        out = []
        for f0, d in ((740, 0.07), (1110, 0.16)):
            t = np.arange(int(d * SR)) / SR
            out.append(np.sin(2 * np.pi * f0 * t) * np.exp(-t * 26) * np.minimum(1, t * 400))
        return _st(np.concatenate(out), 0.32)
    if kind == "msg_out":      # короткий «вжик» отправки
        n = int(0.16 * SR); t = np.arange(n) / SR
        f = 500 + 1400 * (t / t[-1]) ** 1.5
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / t[-1]) ** 2
        return _st(x, 0.22)
    if kind == "scribble":     # маркер по бумаге
        n = int(0.42 * SR); t = np.arange(n) / SR
        x = rnd.standard_normal(n)
        x = np.diff(np.concatenate([[0], x]))  # «шершавость»
        trem = 0.6 + 0.4 * np.sin(2 * np.pi * 22 * t)
        env = np.minimum(1, t * 40) * np.minimum(1, (t[-1] - t) * 30)
        return _st(x * trem * env, 0.16)
    if kind == "stamp":
        n = int(0.35 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * (90 + 60 * np.exp(-t * 30)) * t) * np.exp(-t * 14) * 0.8 + rnd.standard_normal(n) * np.exp(-t * 60) * 0.35
        return _st(x, 0.7)
    if kind == "sparkle":
        n = int(0.7 * SR); t = np.arange(n) / SR
        x = sum(np.sin(2 * np.pi * f * t) * np.exp(-(t - d) * 9) * (t >= d) for f, d in ((1568, 0), (2093, 0.06), (2637, 0.12)))
        return _st(x, 0.12)
    return core.sfx(kind, rnd)


def check_safe(boxes: list) -> list[str]:
    """boxes: [(имя, (x0,y0,x1,y1))] → список нарушений рамки 9:16."""
    bad = []
    for name, b in boxes:
        e = check_box(W, H, tuple(int(v) for v in b))
        if e:
            bad.append(f"{name}: {e}")
    return bad
