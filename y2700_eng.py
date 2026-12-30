"""POST-2700 Яндекс 1 · новые макеты — движок.

Егор (исходник ES YA) вырезан из фона (маска RVM, output/_work/2700/matte), экраны телефона — из кэша ES YA. Каждый кадр
собирается слоями в torch на видеокарте (фон → крупный текст → Егор → окна/телефон → подписи), yuv420p → NVENC.
Время и голос — как в основе ES YA (es_ya_core.Plan / build_audio): речь Егора не трогаем.
"""
from __future__ import annotations

import io
import math
import os
import queue
import subprocess
import threading
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import core.qos  # noqa: F401

torch.set_num_threads(2)                                             # расчёт — на видеокарте; потоки процессора по умолчанию только мешают копиям
import es_ya_cache as EC
import es_ya_core as C
import es_ya_home as HM

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output/_work/2700"
MATTE = WORK / "matte" / "a_rvm_resnet50_fp32.u8"
FONTS = ROOT / "fonts/ys_yandex"
DEV = C.DEV
W, H, FPS, SRC_FPS, NFR = 1080, 1920, 30, 25, 900
AA = DEV.type == "cuda"                    # сглаженное уменьшение есть только на CUDA; на Arc (xpu) его нет — там обычное уменьшение
SW, SH, BEZ = C.SW, C.SH, C.BEZ
SAFE = (140, 200, 940, 1540)                      # core/safe_zones.py: 9:16
MUSIC = ROOT / "output/_work/own_music"


# ---------- плавность ----------
def cl(x: float) -> float:
    return min(1.0, max(0.0, x))


def ease(x: float) -> float:
    x = cl(x)
    return x * x * (3 - 2 * x)


def eout(x: float) -> float:
    return 1 - (1 - cl(x)) ** 3


def back(x: float, k: float = 1.6) -> float:
    x = cl(x) - 1
    return 1 + (k + 1) * x ** 3 + k * x * x


def lerp(a, b, k):
    return a + (b - a) * k


def lrect(a, b, k):
    return tuple(lerp(p, q, k) for p, q in zip(a, b))


def seg(t: float, a: float, d: float) -> float:
    """0..1 на отрезке [a, a+d]."""
    return cl((t - a) / max(1e-6, d))


# ---------- маски, тени, вставка ----------
_MC: dict = {}


def rr(w: int, h: int, r: float) -> torch.Tensor:
    """Скруглённый прямоугольник w×h (сглаженный край)."""
    key = (w, h, int(r))
    m = _MC.get(key)
    if m is None:
        if len(_MC) > 160:
            _MC.clear()
        r = max(0.0, min(float(r), w / 2, h / 2))
        x = torch.arange(w, device=DEV, dtype=torch.float32) + 0.5
        y = torch.arange(h, device=DEV, dtype=torch.float32) + 0.5
        dx = (torch.abs(x - w / 2) - (w / 2 - r)).clamp(min=0)[None, :]
        dy = (torch.abs(y - h / 2) - (h / 2 - r)).clamp(min=0)[:, None]
        m = (r - torch.sqrt(dx * dx + dy * dy) + 0.5).clamp(0, 1).half()
        _MC[key] = m
    return m


_SC: dict = {}


def shadow(cv: torch.Tensor, x: float, y: float, w: float, h: float, r: float, blur: int = 56, a: float = 0.36, dy: int = 26) -> None:
    """Мягкая тень под карточкой (считается в 1/8 размера)."""
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    key = (w, h, int(r), blur)
    m = _SC.get(key)
    if m is None:
        if len(_SC) > 60:
            _SC.clear()
        pad = blur * 2
        lw, lh, lp = max(2, w // 8), max(2, h // 8), pad // 8
        base = F.pad(rr(lw, lh, r / 8).float()[None, None], (lp, lp, lp, lp))
        k = max(3, (blur // 8) | 1)
        for _ in range(3):
            base = F.avg_pool2d(base, k, stride=1, padding=k // 2)
        m = F.interpolate(base, size=(h + 2 * pad, w + 2 * pad), mode="bilinear", align_corners=False)[0, 0].half()
        _SC[key] = m
    pad = (m.shape[0] - h) // 2
    _mul(cv, m, x - pad, y - pad + dy, a)


def _clip(x: int, y: int, w: int, h: int):
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _mul(cv, m, x, y, a):
    h, w = m.shape
    c = _clip(x, y, w, h)
    if c:
        x0, y0, x1, y1 = c
        cv[y0:y1, x0:x1] *= (1 - a * m[y0 - y:y1 - y, x0 - x:x1 - x])[..., None]


def put(cv: torch.Tensor, img: torch.Tensor, x: float, y: float, m: torch.Tensor | None = None, op: float = 1.0) -> None:
    """Вставка картинки (h,w,3) с маской (h,w) в кадр."""
    x, y = int(round(x)), int(round(y))
    h, w = img.shape[:2]
    c = _clip(x, y, w, h)
    if not c or op <= 0:
        return
    x0, y0, x1, y1 = c
    src = img[y0 - y:y1 - y, x0 - x:x1 - x]
    if m is None and op >= 1:
        cv[y0:y1, x0:x1] = src
        return
    a = (m[y0 - y:y1 - y, x0 - x:x1 - x] * op if m is not None else torch.full((y1 - y0, x1 - x0), op, device=DEV, dtype=cv.dtype))[..., None]
    cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + src * a


def fill(cv: torch.Tensor, x: float, y: float, w: float, h: float, r: float, col, op: float = 1.0) -> None:
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    if w < 2 or h < 2:
        return
    m = rr(w, h, r)
    c = _clip(x, y, w, h)
    if not c:
        return
    x0, y0, x1, y1 = c
    a = (m[y0 - y:y1 - y, x0 - x:x1 - x] * op)[..., None]
    cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + torch.tensor(col, device=DEV, dtype=cv.dtype) * a


def stroke(cv, x, y, w, h, r, col, t: int = 3, op: float = 1.0) -> None:
    """Обводка скруглённого прямоугольника толщиной t внутрь."""
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    if w < 2 * t + 2 or h < 2 * t + 2:
        return
    m = rr(w, h, r).clone()
    m[t:h - t, t:w - t] -= rr(w - 2 * t, h - 2 * t, max(0, r - t))
    c = _clip(x, y, w, h)
    if c:
        x0, y0, x1, y1 = c
        a = (m[y0 - y:y1 - y, x0 - x:x1 - x].clamp(0, 1) * op)[..., None]
        cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + torch.tensor(col, device=DEV, dtype=cv.dtype) * a


# ---------- спрайты и текст ----------
class Sprite:
    def __init__(self, im: Image.Image):
        arr = torch.from_numpy(np.asarray(im.convert("RGBA")).copy()).to(DEV).float()
        self.a = (arr[..., 3] / 255).half()
        self.rgb = (arr[..., :3] * (arr[..., 3:4] / 255)).half()     # цвет уже умножен на прозрачность
        self.h, self.w = self.a.shape


def blit(cv: torch.Tensor, s: Sprite, x: float, y: float, op: float = 1.0) -> None:
    x, y = int(round(x)), int(round(y))
    c = _clip(x, y, s.w, s.h)
    if not c or op <= 0:
        return
    x0, y0, x1, y1 = c
    a = (s.a[y0 - y:y1 - y, x0 - x:x1 - x] * op)[..., None]
    cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + s.rgb[y0 - y:y1 - y, x0 - x:x1 - x] * op


def blit_c(cv: torch.Tensor, s: Sprite, cx: float, cy: float, sc: float = 1.0, op: float = 1.0) -> None:
    """Спрайт по центру (cx, cy) с масштабом."""
    if op <= 0 or sc <= 0.02:
        return
    if abs(sc - 1) < 1e-3:
        return blit(cv, s, cx - s.w / 2, cy - s.h / 2, op)
    h, w = max(1, int(round(s.h * sc))), max(1, int(round(s.w * sc)))
    t = torch.cat([s.rgb, s.a[..., None]], -1).permute(2, 0, 1)[None].float()
    t = F.interpolate(t, size=(h, w), mode="bilinear", align_corners=False, antialias=AA and sc < 1)[0]
    x, y = int(round(cx - w / 2)), int(round(cy - h / 2))
    c = _clip(x, y, w, h)
    if not c:
        return
    x0, y0, x1, y1 = c
    a = (t[3, y0 - y:y1 - y, x0 - x:x1 - x] * op)[..., None].half()
    cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + (t[:3, y0 - y:y1 - y, x0 - x:x1 - x].permute(1, 2, 0) * op).half()


_FC: dict = {}


def fnt(name: str, px: int) -> ImageFont.FreeTypeFont:
    key = (name, px)
    if key not in _FC:
        _FC[key] = ImageFont.truetype(str(FONTS / f"4_{name}.woff2"), px)
    return _FC[key]


def wrap(text: str, f, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and f.getlength(t) > maxw:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + [cur] if cur else out


def text_im(lines, name: str = "display-bold", px: int = 72, fill=(255, 255, 255), align: str = "center", lh: float = 1.06,
            sh: float = 0.0, sh_blur: int = 14, sh_dy: int = 6, pad: int = 28, cols: dict | None = None) -> Image.Image:
    """Текст строками; cols — {номер строки: цвет}. sh — плотность мягкой тени (правило: белый текст без обводки — с тенью)."""
    if isinstance(lines, str):
        lines = lines.split("\n")
    f = fnt(name, px)
    asc, desc = f.getmetrics()
    step = int(round(px * lh))
    ws = [f.getlength(s) for s in lines]
    w, h = int(max(ws)) + 2 * pad, step * (len(lines) - 1) + asc + desc + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        x = pad if align == "left" else (w - ws[i]) / 2 if align == "center" else w - pad - ws[i]
        d.text((x, pad + i * step), s, font=f, fill=tuple((cols or {}).get(i, fill)) + (255,))
    if sh > 0:
        a = im.split()[3].point(lambda v: int(v * sh))
        s2 = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        s2.paste((0, 0, 0, 255), (0, sh_dy), a)
        s2 = s2.filter(ImageFilter.GaussianBlur(sh_blur))
        im = Image.alpha_composite(s2, im)
    return im


def text(lines, **kw) -> Sprite:
    return Sprite(text_im(lines, **kw))


def pill_im(txt: str, name: str = "text-bold", px: int = 34, fg=(255, 255, 255), bg=(20, 20, 22), padx: int = 26, pady: int = 14,
            r: int | None = None, ss: int = 3) -> Image.Image:
    """Плашка-ярлык со скруглением (рисуется крупнее и уменьшается — ровный край)."""
    f = fnt(name, px * ss)
    asc, desc = f.getmetrics()
    tw = f.getlength(txt)
    w, h = int(tw + 2 * padx * ss), int(asc + desc * 0.55 + 2 * pady * ss)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=(r * ss if r is not None else h // 2), fill=tuple(bg) + (255,))
    d.text((padx * ss, pady * ss - desc * 0.12), txt, font=f, fill=tuple(fg) + (255,))
    return im.resize((w // ss, h // ss), Image.LANCZOS)


def ring_im(d: int, col=(255, 255, 255), wd: int = 8, ss: int = 3) -> Image.Image:
    im = Image.new("RGBA", (d * ss, d * ss), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((wd * ss / 2, wd * ss / 2, d * ss - wd * ss / 2, d * ss - wd * ss / 2), outline=tuple(col) + (255,), width=wd * ss)
    return im.resize((d, d), Image.LANCZOS)


def dot_im(d: int, col=(255, 255, 255), ss: int = 3) -> Image.Image:
    im = Image.new("RGBA", (d * ss, d * ss), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, d * ss - 1, d * ss - 1), fill=tuple(col) + (255,))
    return im.resize((d, d), Image.LANCZOS)


def check_im(d: int, bg=(20, 20, 22), fg=(255, 255, 255), ss: int = 3) -> Image.Image:
    """Кружок с галочкой."""
    n = d * ss
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, n - 1, n - 1), fill=tuple(bg) + (255,))
    dr.line([(n * 0.27, n * 0.52), (n * 0.44, n * 0.68), (n * 0.74, n * 0.34)], fill=tuple(fg) + (255,), width=max(2, int(n * 0.1)), joint="curve")
    return im.resize((d, d), Image.LANCZOS)


# ---------- фон ----------
_GRID = None


def _grid():
    global _GRID
    if _GRID is None:
        y = torch.linspace(0, 1, H, device=DEV)[:, None]
        x = torch.linspace(0, 1, W, device=DEV)[None, :]
        _GRID = (x, y)
    return _GRID


def bg_light(col, col2, cx: float = 0.5, cy: float = 0.36, rad: float = 0.75, gain: float = 0.16) -> torch.Tensor:
    """Ровный цветной фон «циклорама»: пятно света за героем, к низу — второй цвет."""
    x, y = _grid()
    c1 = torch.tensor(col, device=DEV, dtype=torch.float32)
    c2 = torch.tensor(col2, device=DEV, dtype=torch.float32)
    k = (y ** 1.6)[..., None]
    img = c1 * (1 - k) + c2 * k
    d = torch.sqrt(((x - cx) * W / H) ** 2 + (y - cy) ** 2) / rad
    img = img + (255 - img) * (gain * torch.exp(-d * d * 2.2))[..., None]
    return _dither(img).half()


def _dither(img: torch.Tensor) -> torch.Tensor:
    g = torch.Generator(device="cpu").manual_seed(7)
    n = (torch.rand((H, W, 1), generator=g) - 0.5).to(DEV) * 1.2          # против полос на плавных переходах
    return (img + n).clamp(0, 255)


class Mesh:
    """Живой градиент: несколько цветных пятен плавают по тёмной/светлой основе (считается в 1/16 размера)."""

    def __init__(self, base, cols: list, seed: int = 0, speed: float = 1.0):
        r = np.random.default_rng(seed)
        self.base = torch.tensor(base, device=DEV, dtype=torch.float32)
        self.cols = [torch.tensor(c, device=DEV, dtype=torch.float32) for c in cols]
        self.p = [(r.uniform(0.15, 0.85), r.uniform(0.1, 0.9), r.uniform(0.25, 0.4), r.uniform(0, 6.28), r.uniform(0.5, 1.1) * speed,
                   r.uniform(0.12, 0.26)) for _ in cols]
        self.h, self.w = H // 16, W // 16 + 1
        self.y = torch.linspace(0, 1, self.h, device=DEV)[:, None]
        self.x = torch.linspace(0, 1, self.w, device=DEV)[None, :]
        g = torch.Generator(device="cpu").manual_seed(11)
        self.n = ((torch.rand((H, W, 1), generator=g) - 0.5) * 1.4).to(DEV)

    def at(self, t: float) -> torch.Tensor:
        img = self.base.expand(self.h, self.w, 3).clone()
        for c, (px, py, rad, ph, sp, amp) in zip(self.cols, self.p):
            cx = px + amp * math.sin(ph + t * 0.23 * sp)
            cy = py + amp * math.cos(ph * 1.7 + t * 0.19 * sp)
            d = (((self.x - cx) * W / H) ** 2 + (self.y - cy) ** 2) / (rad * rad)
            img = img + (c - img) * torch.exp(-d * 1.4)[..., None] * 0.9
        up = F.interpolate(img.permute(2, 0, 1)[None], size=(H, W), mode="bicubic", align_corners=False)[0].permute(1, 2, 0)
        return (up + self.n).clamp(0, 255).half()


_BD: dict = {}


def backdrop(w: int, h: int, col, col2, cy: float = 0.34) -> torch.Tensor:
    """Цветная стена внутри окна: свет за головой, темнее к низу."""
    key = (w, h, tuple(col), tuple(col2))
    b = _BD.get(key)
    if b is None:
        if len(_BD) > 120:
            _BD.clear()
        y = torch.linspace(0, 1, h, device=DEV)[:, None]
        x = torch.linspace(0, 1, w, device=DEV)[None, :]
        c1 = torch.tensor(col, device=DEV, dtype=torch.float32)
        c2 = torch.tensor(col2, device=DEV, dtype=torch.float32)
        k = (y ** 1.5)[..., None]
        img = c1 * (1 - k) + c2 * k
        d = torch.sqrt(((x - 0.5) * w / max(w, h)) ** 2 + ((y - cy) * h / max(w, h)) ** 2) / 0.55
        img = img + (255 - img) * (0.2 * torch.exp(-d * d * 2.0))[..., None]
        b = img.clamp(0, 255).half()
        _BD[key] = b
    return b


# ---------- Егор: кадры исходника + маска ----------
_PRESENT = None


def present() -> np.ndarray:
    """По кадрам исходника: виден ли Егор (в голове кадра есть маска)."""
    global _PRESENT
    if _PRESENT is None:
        p = WORK / "matte" / "present.npy"
        if not p.exists():
            mm = np.memmap(MATTE, np.uint8, "r", shape=(NFR, H, W))
            np.save(p, np.array([mm[i, 180:560:4, 380:700:4].mean() > 140 for i in range(NFR)]))
        _PRESENT = np.load(p)
    return _PRESENT


RGB = WORK / "matte" / "rgb_1400.u8"      # кадры исходника, строки 0–1400 (ниже — вшитые подписи, Егора не берём): общий кэш всех сборок
FH = 1400


# Егор в середине ролика (телефон в руках) у всех роликов один и тот же: готовый вырез (окно, размер) держим в видеопамяти —
# без чтения файла, загрузки и масштабирования на каждом кадре (было 3,8 из 6,3 мс кадра). Включает сборщик на время своих кадров.
_TL = threading.local()                                # .ego — включено у потока, который сейчас собирает середину ролика
EGO_CAP = int(float(os.environ.get("Y2700_EGO_MB", "850")) * 1e6)
_EGO: dict = {}
_EGO_B = [0]


def _local(p: Path) -> Path:
    """На ноутбуке файлы кадров читаем со своего диска: отображение файла из общей папки в память роняет процесс при сбое сети
    (30.12: копия ноутбука упала на чтении кадра)."""
    lw = os.environ.get("FARM_LOCAL_WORK")
    if not lw or not str(p).startswith("\\\\"):
        return p
    import shutil
    q = Path(lw) / "y2700" / p.name
    if not q.exists() or q.stat().st_size != p.stat().st_size:
        q.parent.mkdir(parents=True, exist_ok=True)
        tmp = q.with_name(f"{q.name}.{os.getpid()}.tmp")
        shutil.copyfile(p, tmp)
        os.replace(tmp, q)
    return q


class Src:
    """Кадр исходника и маска Егора к нему — из общих файлов в памяти (страницы делят все процессы сборки)."""

    def __init__(self):
        if not RGB.exists():
            tmp = RGB.with_suffix(".tmp")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(C.SRC), "-vf", f"crop={W}:{FH}:0:0", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            str(tmp)], check=True)
            tmp.replace(RGB)
        self.rgb = np.memmap(_local(RGB), np.uint8, "r", shape=(NFR, FH, W, 3))
        self.mm = np.memmap(_local(MATTE), np.uint8, "r", shape=(NFR, H, W))
        self.idx = -1
        self.frame = self.alpha = None
        self.b_rgb, self.b_a = torch.empty((FH, W, 3), dtype=torch.uint8), torch.empty((FH, W), dtype=torch.uint8)
        if DEV.type == "cuda":
            self.b_rgb, self.b_a = self.b_rgb.pin_memory(), self.b_a.pin_memory()

    def at(self, idx: int):
        idx = min(NFR - 1, max(0, idx))
        if idx == self.idx:
            return
        np.copyto(self.b_rgb.numpy(), self.rgb[idx])
        np.copyto(self.b_a.numpy(), self.mm[idx, :FH])
        self.frame, self.alpha = self.b_rgb.to(DEV), self.b_a.to(DEV)
        self.idx = idx

    def ego(self, idx: int, crop: tuple, size: tuple, cut: float | None = None):
        """Егор из окна исходника crop=(x0,y0,x1,y1) в размере size=(w,h): цвет (h,w,3) 0..255 и маска (h,w) 0..1.
        cut — ниже этой строки исходника маска обнуляется (там телефон исходника)."""
        idx = min(NFR - 1, max(0, idx))
        x0, y0, x1, y1 = (int(round(v)) for v in crop)
        w, h = int(size[0]), int(size[1])
        key = (idx, x0, y0, x1, y1, w, h, None if cut is None else round(float(cut), 2))
        ego_on = getattr(_TL, "ego", False)
        if ego_on:
            hit = _EGO.get(key)
            if hit is not None:
                return hit[0].half(), hit[1].half() * (1 / 255)
        self.at(idx)
        cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W, x1), min(FH, y1)
        t = torch.cat([self.frame[cy0:cy1, cx0:cx1].float(), self.alpha[cy0:cy1, cx0:cx1].float()[..., None]], -1)
        if cut is not None and cut < cy1:
            k = int(max(0, cut - cy0))
            t[k:, :, 3] = 0
            if k >= 8:
                t[k - 8:k, :, 3] *= torch.linspace(1, 0, 8, device=DEV)[:, None]
        if (cx0, cy0, cx1, cy1) != (x0, y0, x1, y1):
            t = F.pad(t.permute(2, 0, 1), (cx0 - x0, x1 - cx1, cy0 - y0, y1 - cy1)).permute(1, 2, 0)
        t = F.interpolate(t.permute(2, 0, 1)[None], size=(h, w), mode="bilinear", align_corners=False,
                          antialias=AA and h < (y1 - y0) * 0.98)[0]                  # сглаживание нужно только при уменьшении (при увеличении — лишняя работа)
        a = ((t[3] / 255 - 0.06) / 0.9).clamp(0, 1)
        if ego_on and _EGO_B[0] + w * h * 4 <= EGO_CAP:
            hit = (t[:3].permute(1, 2, 0).round().clamp(0, 255).byte().contiguous(), (a * 255).round().byte())
            _EGO[key] = hit
            _EGO_B[0] += w * h * 4
            return hit[0].half(), hit[1].half() * (1 / 255)      # тот же вид, что вернётся из кэша следующим роликам
        return t[:3].permute(1, 2, 0).half(), a.half()

    def close(self):
        self.rgb = self.mm = None


def ego_over(bg: torch.Tensor, rgb: torch.Tensor, a: torch.Tensor, sh: float = 0.26, dx: int = 16, dy: int = 12) -> torch.Tensor:
    """Егор поверх фона того же размера, с мягкой тенью от него на стене."""
    out = bg.clone()
    if sh > 0:
        h, w = a.shape
        s = F.avg_pool2d(a[None, None].float(), 8)
        for _ in range(2):
            s = F.avg_pool2d(s, 7, stride=1, padding=3)
        s = F.interpolate(s, size=(h, w), mode="bilinear", align_corners=False)[0, 0]
        s = F.pad(s[None, None], (dx, 0, dy, 0))[0, 0, :h, :w]              # сдвиг без переноса через край
        out = out * (1 - sh * s.half())[..., None]
    return out * (1 - a[..., None]) + rgb * a[..., None]


# ---------- телефон ----------
_SHARED: dict = {}                                   # экраны, общие для всех роликов: запись Safari и главная Яндекса


def _dec(png: bytes, fix: bool) -> np.ndarray:
    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    return np.ascontiguousarray(HM.fix_screen(arr) if fix else arr)


def _decode_many(pngs: list, fix: bool) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as ex:
        arrs = list(ex.map(lambda q: _dec(q, fix), pngs))
    return {id(q): (a, q) for q, a in zip(pngs, arrs)}


_DPOOL = None


def _dpool():
    global _DPOOL
    if _DPOOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _DPOOL = ThreadPoolExecutor(6)
    return _DPOOL


def shared_screens() -> dict:
    if not _SHARED:
        _SHARED.update(_decode_many([q for _, q in HM.safari_seq()] + [HM.home_png()] + list(HM.safari_pngs().values()), False))
    return _SHARED


class Phone:
    def __init__(self, st: dict):
        self.st = st
        self.dev = C.Device()
        sh = shared_screens()
        own = {}
        for v in list(st["input"]) + list(st["stream"]) + [st["find"], st["loading"], st["full"], st["safari_home"]]:
            if id(v) not in sh:
                own[id(v)] = v
        ex = _dpool()                                         # экраны этого ролика распаковываются в фоне в порядке показа: кадры не ждут все сразу
        self._own = own                                       # держим сами PNG: ключ — id объекта
        self.np = {k: ex.submit(_dec, v, True) for k, v in own.items()}
        self._s: dict = {}
        self._dk, self._dimg, self._ms = None, None, {}

    def screen(self, png: bytes) -> torch.Tensor:
        """Экран 964×2088 без корпуса (на видеокарте)."""
        key = id(png)
        if key not in self._s:
            if len(self._s) > 8:
                self._s.pop(next(iter(self._s)))
            fut = self.np.get(key)
            if fut is not None:
                arr = fut.result()
            else:
                hit = _SHARED.get(key)
                arr = hit[0] if hit else _dec(png, not HM.is_raw(png))
            self._s[key] = (torch.from_numpy(arr).to(DEV), png)
        return self._s[key][0]

    def _masks(self, scale: float):
        key = round(scale, 4)
        if key not in self._ms:
            if len(self._ms) > 8:
                self._ms.pop(next(iter(self._ms)))
            d = self.dev
            rs = lambda x, k: F.interpolate(x[None, None].float(), size=(int(round(x.shape[0] * k)), int(round(x.shape[1] * k))), mode="area")[0, 0].half()
            self._ms[key] = (rs(d.alpha, scale), rs(d.shadow, scale))
        return self._ms[key]

    def device(self, cv: torch.Tensor, png: bytes, cx: float, top: float, scale: float, op: float = 1.0) -> None:
        """Телефон с корпусом и тенью; cx — центр по x."""
        scale = round(scale, 4)
        al, sh = self._masks(scale)
        key = (id(png), scale)
        if key != self._dk:
            d = self.dev
            full = d.body.clone()
            m = d.scr_mask[BEZ:BEZ + SH, BEZ:BEZ + SW, None]
            full[BEZ:BEZ + SH, BEZ:BEZ + SW] = full[BEZ:BEZ + SH, BEZ:BEZ + SW] * (1 - m) + self.screen(png).half() * m
            full = full * (1 - d.island[..., None])
            self._dimg = F.interpolate(full.permute(2, 0, 1)[None].float(), size=al.shape, mode="area")[0].permute(1, 2, 0).half()
            self._dk = key
        img = self._dimg
        left = int(round(cx - al.shape[1] / 2))
        pad = (sh.shape[1] - al.shape[1]) // 2
        y = int(round(top))
        self.dev._blend(cv, None, sh * op if op < 1 else sh, y - pad + int(26 * scale), left - pad)
        self.dev._blend(cv, img, al * op if op < 1 else al, y, left)

    def bands(self, png: bytes, w: int, h: int, bands: list) -> torch.Tensor:
        """Полосы экрана [(y0, y1), …] во всю ширину, поставленные одна под другой → картинка w×h."""
        scr = self.screen(png)
        k = w / SW
        parts, used = [], 0
        for i, (y0, y1) in enumerate(bands):
            hh = h - used if i == len(bands) - 1 else int(round((y1 - y0) * k))
            y1 = min(SH, y0 + hh / k) if i == len(bands) - 1 else y1
            t = F.interpolate(scr[int(y0):int(round(y1))].permute(2, 0, 1)[None].float(), size=(max(1, hh), w), mode="bilinear",
                              align_corners=False, antialias=AA and k < 1)[0].permute(1, 2, 0)
            parts.append(t)
            used += hh
        out = torch.cat(parts, 0)[:h]
        if out.shape[0] < h:
            out = F.pad(out.permute(2, 0, 1), (0, 0, 0, h - out.shape[0])).permute(1, 2, 0)
        if len(bands) > 1:                                   # шов между полосами: тонкая линия и лёгкое затемнение
            y = parts[0].shape[0]
            out[max(0, y - 26):y] *= torch.linspace(1, 0.72, min(26, y), device=DEV)[:, None, None]
            out[y:y + 3] = 62
        return out.half()

    def zoom(self, png: bytes, w: int, h: int, cx: float, cy: float, z: float) -> torch.Tensor:
        """Окно экрана вокруг точки (cx, cy) с приближением z (1 = экран во всю ширину окна)."""
        scr = self.screen(png)
        k = w / SW * z
        cw, ch = w / k, h / k
        x0 = min(max(0.0, cx - cw / 2), SW - cw)
        y0 = min(max(0.0, cy - ch / 2), max(0.0, SH - ch))
        ix0, iy0 = int(math.floor(x0)), int(math.floor(y0))
        ix1, iy1 = min(SW, int(math.ceil(x0 + cw)) + 1), min(SH, int(math.ceil(y0 + ch)) + 1)
        src = scr[iy0:iy1, ix0:ix1].permute(2, 0, 1)[None].float()
        gy = ((torch.arange(h, device=DEV) + 0.5) / k + y0 - iy0) / (iy1 - iy0) * 2 - 1
        gx = ((torch.arange(w, device=DEV) + 0.5) / k + x0 - ix0) / (ix1 - ix0) * 2 - 1
        grid = torch.stack(torch.meshgrid(gx, gy, indexing="xy"), -1)[None]
        return F.grid_sample(src, grid, mode="bilinear", padding_mode="border", align_corners=False)[0].permute(1, 2, 0).half()


# ---------- слова Егора (время исходника) ----------
WORDS1 = [("Ребята,", 0.0, 0.86), ("для", 0.86, 1.04), ("тех,", 1.04, 1.38), ("кто", 1.38, 1.44), ("думает,", 1.44, 2.16), ("что", 2.16, 2.36),
          ("ИИ", 2.36, 2.92), ("это", 2.92, 3.14), ("сложно,", 3.14, 3.9), ("мы", 3.92, 4.46), ("вместе", 4.46, 5.14), ("с", 5.14, 5.32),
          ("Яндекс", 5.32, 5.6), ("Поиском", 5.6, 6.12), ("подготовили", 6.12, 7.12), ("курс", 7.12, 7.52), ("по", 7.52, 7.92),
          ("работе", 7.92, 8.48), ("с", 8.48, 8.62), ("искусственным", 8.62, 9.08), ("интеллектом.", 9.08, 9.8), ("Погнали!", 9.86, 10.7),
          ("Берём", 11.34, 11.72), ("телефон,", 11.72, 12.52), ("открываем", 12.52, 13.12), ("ya.ru.", 13.12, 13.9),
          ("Попадаем", 14.0, 14.64), ("на", 14.64, 14.74), ("главную", 14.74, 14.96), ("страницу", 14.96, 15.34), ("Яндекс", 15.34, 15.72),
          ("Поиска.", 15.72, 16.3), ("Теперь", 16.48, 16.6), ("в", 16.6, 16.82), ("поисковой", 16.82, 17.24), ("строке", 17.24, 17.56),
          ("пишем", 17.56, 17.94), ("вопрос,", 17.94, 18.46), ("на", 18.46, 18.66), ("который", 18.66, 18.94), ("хотим", 18.94, 19.22),
          ("получить", 19.22, 19.5), ("ответ.", 19.5, 20.0), ("Например,", 20.22, 21.0)]
WORDS2 = [("Нажимаем", 26.18, 26.58), ("кнопку", 26.58, 26.96), ("«Найти».", 26.96, 27.6), ("Всё,", 28.34, 29.0), ("нейросеть", 29.0, 29.42),
          ("выдаёт", 29.42, 29.62), ("готовый", 29.62, 29.96), ("ответ", 29.96, 30.22), ("прямо", 30.22, 30.84), ("под", 30.84, 31.24),
          ("поисковой", 31.24, 31.6), ("строкой.", 31.6, 31.95)]
WORDS3 = [("Поздравляю!", 32.46, 33.3), ("Теперь", 33.42, 33.76), ("вы", 33.76, 33.96), ("умеете", 33.96, 34.3), ("пользоваться", 34.3, 34.82),
          ("ИИ.", 34.82, 35.4)]
# строки подписи: сколько слов в строке, «|» — новая подпись (переносы по смыслу)
CHUNKS = [[3, 2], [4], [2, 3], [2], [3], [1, 1], [1], [2, 2], [1, 3], [2], [3, 3], [3, 2], [1], [2, 1], [2, 3], [2, 2], [1], [3, 2]]


class Ctx:
    """Один ролик: вопрос, время, слои."""

    def __init__(self, a: dict, seed: int = 0, speed: float = 1.15):
        self.a, self.seed, self.speed = a, seed, speed      # ×1.15 — как в 2587/2601/2637
        self.rnd = np.random.default_rng(seed)
        tr = sorted(q.name for q in MUSIC.glob("om_*.wav"))
        assert len(tr) >= 20, "нет своей музыки (own_music.py make 40)"
        self.track = MUSIC / tr[(seed * 7 + 3) % len(tr)]
        self.ss = float(np.random.default_rng(1000 + seed).uniform(4, 50))
        self.st = EC.states(a)
        self.P = P = C.Plan(typing_s=len(self.st["plan"]) / FPS)
        self.src, self.ph = Src(), Phone(self.st)
        self.tB, self.tC, self.tTap = 11.75, 14.88, 17.35
        self.tType, self.tFind, self.tBtn, self.tLoad = P.t_type, P.t_find, P.t_find + 0.95, P.t_find + 1.25
        self.tAns, self.tFull, self.tOut, self.tEnd = P.t_ans, P.t_full, P.t_out, P.t_end
        self.n = int(P.t_end / speed * FPS)                  # кадров в готовом ролике
        self.words = [(w, a0, b0) for w, a0, b0 in WORDS1] + [(w, self.tFind + a0 - 26.0, self.tFind + b0 - 26.0) for w, a0, b0 in WORDS2] + \
                     [(w, self.tOut + a0 - 32.4, self.tOut + b0 - 32.4) for w, a0, b0 in WORDS3]
        pr = present()
        last = max(i for i in range(650, 700) if pr[i]) if pr[650:700].any() else 660
        self.e_off = last / SRC_FPS - 0.04                   # до этого времени исходника Егор ещё в кадре (перед ответом)

    def ego_i(self, t: float) -> int | None:
        """Кадр исходника с Егором для времени ролика t (None — в исходнике его нет: телефон во весь экран)."""
        if t < self.tB:
            s = t
        elif t < self.tC + 0.1:
            return None
        elif t < self.tFind:
            s = min(t, 25.9)
        elif t < self.tOut:
            s = 26.0 + (t - self.tFind)
            if s > self.e_off:
                return None
        else:
            s = 32.4 + (t - self.tOut)
        i = min(NFR - 1, int(round(s * SRC_FPS)))
        return i if present()[i] else None

    def ego_end(self) -> float:
        """Время ролика, когда Егор уходит перед ответом."""
        return self.tFind + self.e_off - 26.0

    def cut(self, i: int) -> float | None:
        s = i / SRC_FPS
        return C.src_track(s) + 8 if 14.8 < s < 28.5 else None

    def png(self, t: float) -> bytes | None:
        """Экран телефона в момент t."""
        st = self.st
        if t < self.tB:
            return None
        if t < self.tC:
            return HM.seq_at(t)
        if t < self.tTap:
            return st["safari_home"]
        if t < self.tType:
            return st["input"][0]
        if t < self.tFind:
            f = int((t - self.tType) * FPS)
            return st["input"][min(st["plan"][min(f, len(st["plan"]) - 1)], len(st["input"]) - 1)]
        if t < self.tBtn:
            return st["input"][-1]
        if t < self.tLoad:
            return st["find"]
        if t < self.tAns + 0.15:
            return st["loading"]
        if t < self.tFull:
            k = int((t - self.tAns - 0.15) / (self.tFull - self.tAns - 0.15) * len(st["stream"]))
            return st["stream"][min(k, len(st["stream"]) - 1)]
        return st["full"]

    def close(self):
        self.src.close()


class Caps:
    """Подписи по словам: слово появляется, когда его говорят; текущее — цветом."""

    def __init__(self, cx: Ctx, name: str = "display-bold", px: int = 66, fill=(255, 255, 255), acc=(255, 221, 45), sh: float = 0.55,
                 lh: float = 1.12, maxw: int = 800):
        self.items = []
        i = 0
        for rows in CHUNKS:
            ws = cx.words[i:i + sum(rows)]
            pc = px
            while True:                                        # длинная строка — эта подпись чуть мельче, но в рамке
                f = fnt(name, pc)
                sp = f.getlength(" ")
                k, wid = 0, 0.0
                for n in rows:
                    wid = max(wid, sum(f.getlength(w[0]) for w in ws[k:k + n]) + sp * (n - 1))
                    k += n
                if wid <= maxw or pc <= 36:
                    break
                pc -= 2
            step = int(round(pc * lh))
            lay, k, y = [], 0, 0
            for n in rows:
                line = ws[k:k + n]
                x = -(sum(f.getlength(w[0]) for w in line) + sp * (n - 1)) / 2
                for w, a0, b0 in line:
                    lay.append((Sprite(text_im(w, name=name, px=pc, fill=fill, sh=sh, pad=24)),
                                Sprite(text_im(w, name=name, px=pc, fill=acc, sh=sh, pad=24)), x - 24, y - 24, a0, b0))
                    x += f.getlength(w) + sp
                k += n
                y += step
            self.items.append((ws[0][1], ws[-1][2], lay, y - step + pc))
            i += sum(rows)
        assert i == len(cx.words), (i, len(cx.words))
        for j in range(len(self.items)):                       # подпись держится до следующей, но не дольше 0,6 с после слова
            t0, t1, lay, hh = self.items[j]
            nxt = self.items[j + 1][0] if j + 1 < len(self.items) else t1 + 0.6
            self.items[j] = (t0, min(nxt, t1 + 0.6), lay, hh)

    def draw(self, cv: torch.Tensor, t: float, cx: float, cy: float, op: float = 1.0) -> None:
        """Подпись по центру вокруг (cx, cy)."""
        for t0, t1, lay, hh in self.items:
            if t0 - 0.02 <= t < t1:
                out = 1 - seg(t, t1 - 0.1, 0.1)
                for base, acc, x, y, a0, b0 in lay:
                    if t < a0 - 0.02:
                        continue
                    k = eout((t - a0 + 0.02) / 0.14)
                    cur = a0 - 0.02 <= t < b0 + 0.06
                    blit(cv, acc if cur else base, cx + x, cy - hh / 2 + y + (1 - k) * 14, op * out * k)
                return


def tap(cv: torch.Tensor, ring: Sprite, x: float, y: float, t: float, t0: float) -> None:
    """Кольцо нажатия."""
    k = (t - t0) / 0.45
    if 0 <= k < 1:
        blit_c(cv, ring, x, y, 0.35 + 0.95 * eout(k), (1 - k) ** 1.5)


# ---------- запись ----------
_M = torch.tensor([[65.481, 128.553, 24.966], [-37.797, -74.203, 112.0], [112.0, -93.786, -18.214]], device=DEV) / 255.0


def to_yuv(fr: torch.Tensor) -> torch.Tensor:
    x = fr.float().clamp(0, 255)
    yuv = torch.einsum("hwc,kc->khw", x, _M)
    y = (yuv[0] + 16).round().clamp(0, 255).byte()
    uv = (F.avg_pool2d(yuv[1:][None], 2)[0] + 128).round().clamp(0, 255).byte()
    return torch.cat([y.reshape(-1), uv[0].reshape(-1), uv[1].reshape(-1)])


class Writer:
    def __init__(self, out: Path):
        vc = ["-c:v", "h264_nvenc", "-preset", "p4", "-bf", "0", "-rc", "vbr", "-cq", "23", "-maxrate", "9M", "-bufsize", "18M"]
        if os.environ.get("FARM_REMOTE") == "1" or str(ROOT).startswith("\\\\"):
            from core import hw
            # Quick Sync: без B-кадров (куски склеиваются байт в байт, у каждого кадра время = порядок), качество с запасом
            vc = ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", "20", "-bf", "0", "-g", "250"]
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS),
                                   "-i", "-", *vc, "-f", "h264", str(out)], stdin=subprocess.PIPE, creationflags=0x8000 if os.name == "nt" else 0)
        self.q: queue.Queue = queue.Queue(maxsize=8)
        # кольцо закреплённых буферов: без новой памяти на 3 МБ и без лишней копии на каждом кадре (в очереди ≤ 8 + 1 пишется)
        self.pool = [torch.empty(W * H * 3 // 2, dtype=torch.uint8).pin_memory() for _ in range(12)] if DEV.type == "cuda" else None
        self.k = 0
        self.err = None
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        while True:
            b = self.q.get()
            if b is None:
                break
            try:
                self.p.stdin.write(b)
            except OSError as e:
                self.err = e

    def put(self, fr: torch.Tensor):
        if self.pool:
            b = self.pool[self.k % len(self.pool)]
            self.k += 1
            b.copy_(to_yuv(fr))
            self.q.put(memoryview(b.numpy()))
        else:
            self.q.put(memoryview(to_yuv(fr).cpu().numpy()))
        if self.err:
            raise RuntimeError(f"кодировщик закрыл вход: {self.err}")

    def close(self) -> int:
        self.q.put(None)
        self.th.join()
        self.p.stdin.close()
        return self.p.wait()


def mux(vid: Path, wav: Path, out: Path, dur: float) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS), "-i", str(vid), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{dur:.3f}", "-map_metadata", "-1", "-movflags", "+faststart",
                    "-fflags", "+bitexact", "-flags:a", "+bitexact", "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=",
                    "-metadata:s:a:0", "handler_name=", str(out)], check=True)


def frames_to(look, f0: int, f1: int, raw: Path) -> None:
    """Кадры f0…f1-1 → сырой h264. Каждый такой кусок начинается с опорного кадра: куски одного кодировщика склеиваются байт в байт."""
    cx = look.cx
    wr = Writer(raw)
    for f in range(f0, f1):
        wr.put(look.frame(f / FPS * cx.speed))
    rc = wr.close()
    if rc:
        raise RuntimeError(f"кодировщик: код {rc}")


def render_cat(look, out: Path, tmp: Path, pre: Path, post: Path, k0: int, k1: int, defer: bool = False):
    """Ролик = готовое начало (pre, кадры 0…k0-1) + свои кадры k0…k1-1 + готовый конец (post): начало и конец у роликов одного вида
    одинаковые, собираются один раз. Звук — свой у каждого ролика."""
    import shutil
    cx = look.cx
    tmp.mkdir(parents=True, exist_ok=True)
    raw, wav, cat = tmp / (out.stem + ".h264"), tmp / (out.stem + ".wav"), tmp / (out.stem + "_cat.h264")
    err = []

    def aud():
        try:
            audio(cx, look.sfx(), wav)
        except Exception as e:                                   # noqa: BLE001
            err.append(e)

    th = threading.Thread(target=aud, daemon=True)
    th.start()
    _TL.ego = True
    try:
        frames_to(look, k0, k1, raw)
    finally:
        _TL.ego = False
        th.join()
    if err:
        raise RuntimeError(f"звук: {err}")
    dur = cx.n / FPS

    def fin() -> None:
        try:
            with open(cat, "wb") as o:
                for q in (pre, raw, post):
                    with open(q, "rb") as i:
                        shutil.copyfileobj(i, o, 1 << 22)
            mux(cat, wav, out, dur)
        finally:
            for q in (raw, wav, cat):
                q.unlink(missing_ok=True)

    if defer:
        return dur, fin
    fin()
    return dur


def render(look, out: Path, tmp: Path, prog=None) -> float:
    """look: .cx (Ctx), .frame(t) → кадр (H,W,3) на видеокарте, .sfx() → [(время, звук)]. Звук собирается параллельно кадрам."""
    cx = look.cx
    tmp.mkdir(parents=True, exist_ok=True)
    raw, wav = tmp / (out.stem + ".h264"), tmp / (out.stem + ".wav")
    err = []

    def aud():
        try:
            audio(cx, look.sfx(), wav)
        except Exception as e:                                   # noqa: BLE001
            err.append(e)

    th = threading.Thread(target=aud, daemon=True)
    th.start()
    wr = Writer(raw)
    for f in range(cx.n):
        wr.put(look.frame(f / FPS * cx.speed))               # время рекламы идёт в speed раз быстрее
        if prog and f % 150 == 0:
            prog(f, cx.n)
    rc = wr.close()
    th.join()
    if rc or err:
        raise RuntimeError(f"кодировщик: код {rc}; звук: {err}")
    mux(raw, wav, out, cx.n / FPS)
    for q in (raw, wav):
        q.unlink(missing_ok=True)
    return cx.n / FPS


# ---------- звук: голос Егора (без фоновой музыки рекламы) + звуки интерфейса, как в основе ES YA ----------
_VOC = None
_GAIN: dict = {}


def _voc() -> np.ndarray:
    global _VOC
    if _VOC is None:
        _VOC = C._wav(C.VOC)
    return _VOC


def _lufs(x: np.ndarray) -> float:
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-f", "f32le", "-ac", "2", "-ar", str(C.SR), "-i", "-", "-af", "ebur128", "-f", "null", "-"],
                       input=x.tobytes(), capture_output=True).stderr.decode("utf-8", "replace")
    v = [ln for ln in r.splitlines() if ln.strip().startswith("I:")]
    return float(v[-1].split()[1])


def audio(cx: "Ctx", extra: list, out: Path, target: float = -14.0) -> None:
    """Голос Егора без музыки рекламы (те же куски и звуки, что в es_ya_core.build_audio) → ×speed → своя музыка поверх
    (решение юзера 28.12 для Яндекса, yandex_fast.mix_voice_music)."""
    SR, P, st = C.SR, cx.P, cx.st
    rnd = np.random.default_rng(cx.seed)
    total = int((P.t_end + 0.3) * SR)
    mix = np.zeros((total, 2), np.float32)
    voc = _voc()

    def put(x, t, g=1.0):
        i = int(t * SR)
        j = min(total, i + len(x))
        if j > i:
            mix[i:j] += x[:j - i] * g

    for a, b, t, fo in ((0.0, 21.08, 0.0, 0.06), (26.0, 31.95, P.t_find, 0.04), (32.4, 35.55, P.t_out, 0.04)):
        x = voc[int(a * SR):int(b * SR)].copy()
        n1, n2 = int(0.01 * SR), int(fo * SR)
        x[:n1] *= np.linspace(0, 1, n1)[:, None]
        x[-n2:] *= np.linspace(1, 0, n2)[:, None]
        put(x, t)
    core = [(11.75, "whoosh"), (14.88, "whoosh"), (20.6, "whoosh"), (P.t_out, "whoosh"), (17.3, "tap"), (P.t_find + 0.95, "tap"), (P.t_full, "ding")]
    for t, k in core + list(extra or []):
        put(k if isinstance(k, np.ndarray) else C.sfx(k, rnd) * (0.8 if k == "whoosh" else 1.0), t, 0.6)
    plan = st["plan"]
    for f in range(1, len(plan)):
        if plan[f] > plan[f - 1]:
            put(C.sfx("click", rnd) * 0.7, P.t_type + f / FPS, 0.6)
    import yandex_fast as Y
    buf = Y.atempo(mix, cx.speed)[:int(cx.n / FPS * SR)]
    y = Y.mix_voice_music(buf, cx.track, cx.ss)                 # своя музыка (её нет ни в одной базе); под речью глушится полоса речи; −14 LUFS
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", "-c:a", "pcm_s16le", str(out)],
                   input=np.ascontiguousarray(y, np.float32).tobytes(), check=True)


def still(look, t: float) -> Image.Image:
    return Image.fromarray(look.frame(t).clamp(0, 255).byte().cpu().numpy())
