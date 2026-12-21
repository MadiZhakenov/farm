"""Общие куски для концепций 25 (hero3d) / 29 (infinite) / 30 (cutout): свои циклы сборки поверх es_ya_core.
Кэш экранов, кодировщик NVENC, текст PIL → torch, наложение RGBA, выборка слоя с зумом (grid_sample), зум-размытие."""
from __future__ import annotations

import hashlib
import json
import pickle
import subprocess
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as C

ROOT, DEV, W, H, FPS, SR = C.ROOT, C.DEV, C.W, C.H, C.FPS, C.SR
FONTS = ROOT / "fonts/ys_yandex"
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID"
RED, YEL = (252, 63, 29), (255, 204, 0)


def font(name: str, size: int):
    return ImageFont.truetype(str(FONTS / f"{name}.woff2"), size)


def states(a: dict, tag: str) -> dict:
    key = hashlib.md5(json.dumps([a["q"], len(a["blocks"])], ensure_ascii=False).encode()).hexdigest()[:8]
    p = ROOT / f"output/_work/es_ya/cache/c3_{tag}_{key}.pkl"
    if p.exists():
        return pickle.loads(p.read_bytes())
    from es_ya_phone import Phone
    ph = Phone(); st = ph.states(a); ph.close()
    p.write_bytes(pickle.dumps(st))
    return st


def load_answer(path: str, idx: int) -> dict:
    ans = json.loads(Path(path).read_text(encoding="utf-8"))
    return ans[idx] if isinstance(ans, list) else ans


class Enc:
    def __init__(self, out: Path, wav: Path):
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                                   "-i", str(wav), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-maxrate", "12M",
                                   "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                                   "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)

    def put(self, fr: torch.Tensor):
        self.p.stdin.write(fr.clamp(0, 255).byte().cpu().numpy().tobytes())

    def close(self):
        self.p.stdin.close(); self.p.wait()


# ---------- текст / RGBA ----------
def to_t(img: Image.Image) -> torch.Tensor:
    """PIL RGBA → torch half H×W×4 (rgb 0..255, alpha 0..1) на видеокарте."""
    a = torch.from_numpy(np.asarray(img.convert("RGBA"))).to(DEV).half()
    a[..., 3] /= 255
    return a


def text_img(lines: list[str], fnt, fill=(255, 255, 255), spacing: int = 8, shadow: float = 0.55, track: int = 0,
             align: str = "left") -> Image.Image:
    """Текст строками с мягкой тенью (белый без обводки — всегда с тенью)."""
    asc, desc = fnt.getmetrics()
    lh = asc + desc
    def width(s):
        return sum(fnt.getlength(c) + track for c in s) - track if track else fnt.getlength(s)
    ww = int(max(width(s) for s in lines)) + 40
    hh = lh * len(lines) + spacing * (len(lines) - 1) + 40
    txt = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    for i, s in enumerate(lines):
        x = 20 + ((ww - 40 - width(s)) / 2 if align == "center" else 0)
        y = 20 + i * (lh + spacing)
        if track:
            for c in s:
                d.text((x, y), c, font=fnt, fill=fill); x += fnt.getlength(c) + track
        else:
            d.text((x, y), s, font=fnt, fill=fill)
    if shadow > 0:
        sh = Image.new("RGBA", txt.size, (0, 0, 0, 0))
        al = txt.split()[3].filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * shadow))
        sh.putalpha(al)
        out = Image.new("RGBA", txt.size, (0, 0, 0, 0))
        out.alpha_composite(sh, (0, 5))
        out.alpha_composite(txt)
        return out
    return txt


def over(fr: torch.Tensor, rgba: torch.Tensor, x: float, y: float, op: float = 1.0) -> torch.Tensor:
    """Наложение RGBA (H×W×4 half) в точку x, y (левый верх) с непрозрачностью op; обрезка по краям кадра."""
    if op <= 0:
        return fr
    x, y = int(round(x)), int(round(y))
    h, w = rgba.shape[:2]
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    src = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4] * op
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + src[..., :3] * a
    return fr


# ---------- выборка с камерой ----------
_GRID = {}


def base_grid(h: int = H, w: int = W) -> torch.Tensor:
    if (h, w) not in _GRID:
        ys = (torch.arange(h, device=DEV).float() + 0.5)
        xs = (torch.arange(w, device=DEV).float() + 0.5)
        _GRID[(h, w)] = torch.stack(torch.meshgrid(xs, ys, indexing="xy"), -1)  # h×w×2 (x, y) в пикселях
    return _GRID[(h, w)]


def sample(img: torch.Tensor, cx: float, cy: float, s: float, ox: float, oy: float) -> torch.Tensor:
    """Кадр W×H: точка картинки (cx, cy) встаёт в (ox, oy) экрана с масштабом s. img: h×w×C half. Вне — нули."""
    ih, iw = img.shape[:2]
    g = base_grid()
    sx = (g[..., 0] - ox) / s + cx
    sy = (g[..., 1] - oy) / s + cy
    grid = torch.stack([sx / iw * 2 - 1, sy / ih * 2 - 1], -1)[None].to(img.dtype)
    return F.grid_sample(img.permute(2, 0, 1)[None], grid, mode="bilinear", padding_mode="zeros", align_corners=False)[0].permute(1, 2, 0)


def zoom_blur(fr: torch.Tensor, cx: float, cy: float, amt: float, n: int = 7) -> torch.Tensor:
    """Радиальное размытие движения при зуме вокруг (cx, cy); amt — доля (0.1 = 10 %)."""
    if amt < 0.004:
        return fr
    acc = torch.zeros_like(fr)
    for i in range(n):
        k = 1 + amt * (i / (n - 1) - 0.5)
        acc += sample(fr, cx, cy, k, cx, cy) if i != (n - 1) // 2 else fr
    return acc / n


def rrect_mask(h: int, w: int, r: float) -> torch.Tensor:
    return C._rrect(h, w, r).half()


def ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ease_io(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def music(name: str) -> Path:
    return MUSIC / name
