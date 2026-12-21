"""ES YA, концепции 19/20/24 (relatable, beforeafter, comment): общая графика на видеокарте.

Спрайты RGBA готовятся один раз в PIL (шрифт YS, мягкая тень) → torch half cuda (цвет умножен на альфу);
на кадре — только наложение срезом или grid_sample (сдвиг, масштаб по x/y, поворот, прозрачность).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID"
DEV = torch.device("cuda")
W, H, FPS = 1080, 1920, 30
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (0, 0, 0), (255, 255, 255)

_fonts: dict = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    """kind: display-bold / display-heavy / display-medium / text-regular / text-medium / text-bold."""
    k = (kind, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(str(FD / f"4_{kind}.woff2"), size)
    return _fonts[k]


# ---------- сглаживание ----------
def c01(x: float) -> float:
    return min(1.0, max(0.0, x))


def e_out(x: float) -> float:
    return 1 - (1 - c01(x)) ** 3


def e_in(x: float) -> float:
    return c01(x) ** 3


def e_io(x: float) -> float:
    x = c01(x)
    return x * x * (3 - 2 * x)


def back(x: float, s: float = 1.9) -> float:
    """Выход с перелётом (появление «с пружинкой»)."""
    x = c01(x) - 1
    return 1 + x * x * ((s + 1) * x + s)


def seg(t: float, a: float, b: float) -> float:
    """0..1 на отрезке [a, b]."""
    return c01((t - a) / max(1e-6, b - a))


# ---------- спрайты ----------
def text_img(lines, fnt, fill=WHT, shadow: float = 0.5, blur: int = 9, off=(0, 5), lh: float = 1.12, align: str = "center",
             pad: int = 28) -> Image.Image:
    """Текст (строки по смыслу) в RGBA с мягкой тенью; align center/left."""
    if isinstance(lines, str):
        lines = [lines]
    asc, desc = fnt.getmetrics()
    step = int(round(fnt.size * lh))
    widths = [fnt.getlength(s) for s in lines]
    w = int(math.ceil(max(widths))) + 2 * pad
    h = asc + desc + step * (len(lines) - 1) + 2 * pad
    txt = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    for i, (s, lw) in enumerate(zip(lines, widths)):
        x = pad + ((max(widths) - lw) / 2 if align == "center" else 0)
        d.text((x, pad + asc + i * step), s, font=fnt, fill=fill + (255,) if len(fill) == 3 else fill, anchor="ls")
    if shadow <= 0:
        return txt
    a = txt.getchannel("A")
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v * shadow)))
    sh = sh.transform(sh.size, Image.AFFINE, (1, 0, -off[0], 0, 1, -off[1])).filter(ImageFilter.GaussianBlur(blur))
    return Image.alpha_composite(sh, txt)


def rrect_img(w: int, h: int, r: int, fill, outline=None, width: int = 0, ss: int = 3) -> Image.Image:
    """Скруглённый прямоугольник со сглаживанием (рисуем в ss раз крупнее)."""
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), r * ss, fill=fill, outline=outline, width=width * ss)
    return im.resize((w, h), Image.LANCZOS)


def drop_shadow(im: Image.Image, blur: int = 26, alpha: float = 0.45, dy: int = 16, pad: int = 60) -> Image.Image:
    """Картинка + мягкая тень снизу (холст шире на pad)."""
    w, h = im.size
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", im.size, (0, 0, 0, 255)), (pad, pad + dy), im.getchannel("A").point(lambda v: int(v * alpha)))
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(blur)))
    out.alpha_composite(im, (pad, pad))
    return out


def pill(text: str, fnt, bg, fg, padx: int = 34, pady: int = 18, r: int | None = None) -> Image.Image:
    """Плашка-«таблетка» с текстом по центру."""
    asc, desc = fnt.getmetrics()
    tw = int(math.ceil(fnt.getlength(text)))
    h = asc + desc + 2 * pady
    im = rrect_img(tw + 2 * padx, h, r if r is not None else h // 2, bg)
    ImageDraw.Draw(im).text((padx, pady + asc), text, font=fnt, fill=fg, anchor="ls")
    return im


def spr(img: Image.Image) -> torch.Tensor:
    """PIL RGBA → (4, h, w) half cuda: цвет 0..255 умножен на альфу, альфа 0..1."""
    a = torch.from_numpy(np.asarray(img.convert("RGBA")).copy()).to(DEV).half()
    al = a[..., 3:] / 255
    return torch.cat([a[..., :3] * al, al], -1).permute(2, 0, 1).contiguous()


def stamp(fr: torch.Tensor, s: torch.Tensor, cx: float, cy: float, sx: float = 1.0, sy: float | None = None, ang: float = 0.0,
          alpha: float = 1.0) -> torch.Tensor:
    """Наложить спрайт s центром в (cx, cy): масштаб sx/sy, поворот ang (градусы), прозрачность alpha. fr H×W×3 half, на месте."""
    sy = sx if sy is None else sy
    if alpha <= 0.004 or sx <= 0.005 or sy <= 0.005:
        return fr
    _, h, w = s.shape
    if abs(ang) < 0.05 and abs(sx - 1) < 1e-3 and abs(sy - 1) < 1e-3:
        x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
        if X0 >= X1 or Y0 >= Y1:
            return fr
        o = s[:, Y0 - y0:Y1 - y0, X0 - x0:X1 - x0].permute(1, 2, 0)
    else:
        r = math.radians(ang)
        c, sn = math.cos(r), math.sin(r)
        hw, hh = w * sx / 2, h * sy / 2
        ex, ey = abs(c) * hw + abs(sn) * hh, abs(sn) * hw + abs(c) * hh
        X0, Y0 = max(0, int(math.floor(cx - ex))), max(0, int(math.floor(cy - ey)))
        X1, Y1 = min(W, int(math.ceil(cx + ex)) + 1), min(H, int(math.ceil(cy + ey)) + 1)
        if X0 >= X1 or Y0 >= Y1:
            return fr
        ys = torch.arange(Y0, Y1, device=DEV, dtype=torch.float32) + 0.5 - cy
        xs = torch.arange(X0, X1, device=DEV, dtype=torch.float32) + 0.5 - cx
        yy, xx = torch.meshgrid(ys, xs, indexing="ij")
        u = (c * xx + sn * yy) / sx
        v = (-sn * xx + c * yy) / sy
        grid = torch.stack([u / (w / 2), v / (h / 2)], -1)[None]
        o = F.grid_sample(s[None].float(), grid, mode="bilinear", padding_mode="zeros", align_corners=False)[0].permute(1, 2, 0).half()
    a = o[..., 3:] * alpha
    fr[Y0:Y1, X0:X1] = fr[Y0:Y1, X0:X1] * (1 - a) + o[..., :3] * alpha
    return fr


def vgrad(top, bot, h: int = H, w: int = W) -> torch.Tensor:
    """Вертикальный градиент H×W×3 half."""
    k = torch.linspace(0, 1, h, device=DEV, dtype=torch.float32)[:, None, None]
    t, b = torch.tensor(top, device=DEV).float(), torch.tensor(bot, device=DEV).float()
    return (t * (1 - k) + b * k).expand(h, w, 3).half().contiguous()


def glow(cx: float, cy: float, r: float, color, h: int = H, w: int = W) -> torch.Tensor:
    """Мягкое пятно света (добавлять к фону)."""
    y = torch.arange(h, device=DEV, dtype=torch.float32)[:, None]
    x = torch.arange(w, device=DEV, dtype=torch.float32)[None]
    k = torch.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * r * r))
    return (k[..., None] * torch.tensor(color, device=DEV).float()).half()


def zoom(fr: torch.Tensor, z: float, cx: float = W / 2, cy: float = H / 2) -> torch.Tensor:
    """Наезд кадра (z ≥ 1) вокруг точки."""
    if z <= 1.0005:
        return fr
    x = fr.permute(2, 0, 1)[None].float()
    theta = torch.tensor([[[1 / z, 0, (cx / W * 2 - 1) * (1 - 1 / z)], [0, 1 / z, (cy / H * 2 - 1) * (1 - 1 / z)]]], device=DEV)
    g = F.affine_grid(theta, (1, 3, H, W), align_corners=False)
    return F.grid_sample(x, g, mode="bilinear", padding_mode="border", align_corners=False)[0].permute(1, 2, 0).half()


def src_frame(t: float) -> torch.Tensor:
    """Один кадр исходника (H×W×3 half cuda) — фон вставок."""
    from es_ya_core import Reader
    rd = Reader(t, t + 0.1)
    f = rd.at(t).half().clone()
    rd.close()
    return f
