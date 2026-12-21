"""Сборка слайдов каруселей на видеокарте (юзер 22.11: «используй всю мощность, не только проц»).

Прежний путь (build_essenherb.photo_slide + uniq_save) — PIL на процессоре: ~6.4 с на карусель × 3 версии.
Здесь (RTX 3070, замер 22.11): 0.13 с на карусель × 3 версии × 7 слайдов, ~270 МБ видеопамяти, резкость 90–96 %
от LANCZOS (точный масштаб bicubic+antialias, потом grid_sample почти 1:1). Фото пулов — S.preload(...) в начале.
Здесь всё тяжёлое — на видеокарте (torch): распаковка JPEG (nvjpeg), вписывание/наезд/сдвиг/поворот одним
grid_sample, уником-цвет (насыщенность/контраст/яркость/тёплость), зерно, кодирование JPEG (nvjpeg).
На процессоре — только текст: слой с тенью рисуется ОДИН раз на (строки, кегль) и кэшируется, дальше — сдвиг.
Устройство: core.hw.device() — cuda (ПК) / xpu (Arc ноутбука) / cpu; кодирование JPEG на xpu/cpu — torchvision CPU.

  from core.carousel_gpu import Slides
  S = Slides(W=1080, H=1440)
  t = S.photo(path, cy=0.4, uniq=params_or_None, rng=rng)        # тензор 3×H×W float 0..255 на устройстве
  S.text(t, lines, px, cx, top, uniq_shift=…, rng=…)             # белый TikTok-текст с обводкой и тенью
  S.save(t, dest, quality=94, grain=0.0, rng=rng)
"""
from __future__ import annotations

import math
import threading
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
import torchvision
from PIL import Image, ImageOps

from core import hw
from core.safe_zones import check_box

_LOCK = threading.Lock()


class Slides:
    def __init__(self, W: int = 1080, H: int = 1440, text_layer=None, add_shadow=None, safe=(184, 896, 90, 0.78)):
        self.W, self.H = W, H
        self.dev = torch.device(hw.device())
        self._photos: dict = {}
        self._texts: dict = {}
        self._text_layer = text_layer          # (lines, px, cx, top) -> PIL RGBA во весь кадр (build_essenherb.text_layer)
        self._add_shadow = add_shadow          # core.text_shadow.add_shadow
        self.safe = safe

    # ---------------- фото ----------------
    def _load(self, path: Path) -> torch.Tensor:
        """Фото → uint8 3×h×w на устройстве, заранее уменьшенное до размера «вписать в кадр × 1.12» (с антиалиасингом)."""
        key = str(path)
        with _LOCK:
            if key in self._photos:
                return self._photos[key]
        p = Path(path)
        t = None
        if p.suffix.lower() in (".jpg", ".jpeg") and self.dev.type == "cuda":
            try:
                t = torchvision.io.decode_jpeg(torchvision.io.read_file(str(p)), device=self.dev,
                                               mode=torchvision.io.ImageReadMode.RGB)
            except Exception:
                t = None
        if t is None:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
            t = torch.from_numpy(np.asarray(im).copy()).permute(2, 0, 1).to(self.dev)
        _, h, w = t.shape
        s = max(self.W / w, self.H / h) * 1.5            # запас под наезд; дальше точный размер — в photo()
        if s < 1:
            dev = t.device
            try:
                t = F.interpolate(t[None].float(), size=(round(h * s), round(w * s)), mode="bicubic",
                                  antialias=True, align_corners=False)[0]
            except RuntimeError:                          # Arc (xpu) — на CPU
                t = F.interpolate(t[None].float().cpu(), size=(round(h * s), round(w * s)), mode="bicubic",
                                  antialias=True, align_corners=False)[0].to(dev)
            t = t.clamp(0, 255).to(torch.uint8)
        with _LOCK:
            self._photos[key] = t
        return t

    def preload(self, paths, threads: int = 8) -> None:
        """Все фото пулов — в видеопамять заранее, потоками (распаковка — один раз на всю партию)."""
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(threads) as ex:
            list(ex.map(self._load, list(paths)))

    def photo(self, path, cx: float = 0.5, cy: float = 0.5, uniq: dict | None = None, rng=None,
              zoom: tuple | None = None) -> torch.Tensor:
        """Фото во весь слайд (как ImageOps.fit с centering=(cx, cy)) + уником (наезд/поворот/сдвиг/цвет).
        zoom=(min, max) — свой наезд/сдвиг для каждой карусели (разнообразие оригиналов)."""
        src = self._load(path).float()
        _, h, w = src.shape
        W, H = self.W, self.H
        s_fit = max(W / w, H / h)                         # px выхода на px исходника
        vw, vh = W / s_fit, H / s_fit                     # видимая часть исходника, px
        ox = (w - vw) * cx                                # левый верх видимой части
        oy = (h - vh) * cy
        z, th, dx, dy = 1.0, 0.0, 0.0, 0.0
        if zoom is not None and rng is not None:
            zz = rng.uniform(*zoom)
            fx, fy = rng.uniform(-1, 1), rng.uniform(-1, 1)
            ox, oy = ox + (vw - vw / zz) * (0.5 + fx / 2), oy + (vh - vh / zz) * (0.5 + fy / 2)
            vw, vh = vw / zz, vh / zz
        if uniq is not None:
            r = uniq["rng"]
            th = math.radians(r.uniform(-uniq["rot"], uniq["rot"])) if uniq.get("rot") else 0.0
            z = r.uniform(*uniq["zoom"])
            need = math.cos(abs(th)) + math.sin(abs(th)) * max(W / H, H / W)
            free = max(0.0, 1 - (need - 1) / (z - 1)) if z > 1 else 0.0
            dx = r.uniform(-1, 1) * (vw - vw / z) / 2 * free
            dy = r.uniform(-1, 1) * (vh - vh / z) / 2 * free
        # сначала — точный масштаб с антиалиасингом (как LANCZOS у PIL), потом grid_sample почти 1:1 (сдвиг/поворот)
        cxs, cys = ox + vw / 2 + dx, oy + vh / 2 + dy
        st = W / (vw / z)                                 # px выхода на px исходника
        if abs(st - 1) > 1e-3:
            try:
                src = F.interpolate(src[None], scale_factor=st, mode="bicubic", antialias=st < 1,
                                    align_corners=False, recompute_scale_factor=False)[0]
            except RuntimeError:                          # Arc (xpu): «Non-uniform work-groups» → этот шаг на CPU
                src = F.interpolate(src[None].cpu(), scale_factor=st, mode="bicubic", antialias=st < 1,
                                    align_corners=False, recompute_scale_factor=False)[0].to(self.dev)
        _, h2, w2 = src.shape
        sx, sy = w2 / w, h2 / h
        hx, hy = W / w2, H / h2
        c, sn = math.cos(th), math.sin(th)
        ar = H / W
        theta = torch.tensor([[[hx * c, -hx * sn * ar, cxs * sx / w2 * 2 - 1],
                               [hy * sn / ar, hy * c, cys * sy / h2 * 2 - 1]]], device=self.dev, dtype=torch.float32)
        grid = F.affine_grid(theta, (1, 3, H, W), align_corners=False)
        out = F.grid_sample(src[None], grid, mode="bicubic", padding_mode="border", align_corners=False)[0]
        if uniq is not None:
            r = uniq["rng"]
            lum = (out * torch.tensor([0.299, 0.587, 0.114], device=self.dev)[:, None, None]).sum(0, keepdim=True)
            out = lum + (out - lum) * (1 + r.uniform(-uniq["sat"], uniq["sat"]))
            out = (out - 128) * (1 + r.uniform(-uniq["con"], uniq["con"])) + 128
            out = out * (1 + r.uniform(-uniq["bri"], uniq["bri"]))
            wm = r.uniform(-uniq["warm"], uniq["warm"])
            out[0] += wm
            out[2] -= wm
        return out.clamp(0, 255)

    # ---------------- текст ----------------
    def _layer(self, lines: tuple, px: int):
        """Слой текста с тенью (RGBA, numpy) + рамка самого текста без тени — один раз на (строки, кегль)."""
        key = (lines, px)
        with _LOCK:
            if key in self._texts:
                return self._texts[key]
        lay = self._text_layer(list(lines), px, self.W // 2, 200)
        box = lay.getbbox()
        sh = self._add_shadow(lay, blur=4, opacity=0.25, offset=(0, 2), grow=1, pad=0)
        sb = sh.getbbox()
        crop = sh.crop(sb)
        arr = torch.from_numpy(np.asarray(crop).copy()).permute(2, 0, 1).float().to(self.dev)
        val = (arr, sb, box)
        with _LOCK:
            self._texts[key] = val
        return val

    def text(self, t: torch.Tensor, lines, px: int, cx: int, top: int, shift: int = 0, rng=None) -> tuple:
        """Как build_essenherb.place_text: шире рамки — мельче; сдвиг внутрь безопасной рамки; тень; на месте."""
        if shift and rng is not None:
            cx += rng.randint(-shift // 2, shift // 2)
            top += rng.randint(-shift, shift)
        x0s, x1s, y0s, yfrac = self.safe
        lines = tuple(lines)
        arr, sb, box = self._layer(lines, px)
        while box[2] - box[0] > (x1s - x0s) and px > 30:
            px -= 2
            arr, sb, box = self._layer(lines, px)
        dx0, dy0 = cx - self.W // 2, top - 200
        b = (box[0] + dx0, box[1] + dy0, box[2] + dx0, box[3] + dy0)
        ddx = max(0, x0s - b[0]) - max(0, b[2] - x1s)
        ddy = max(0, y0s - b[1]) - max(0, b[3] - round(self.H * yfrac) + 4)
        dx0, dy0 = dx0 + ddx, dy0 + ddy
        b = (box[0] + dx0, box[1] + dy0, box[2] + dx0, box[3] + dy0)
        if bad := check_box(self.W, self.H, b):
            raise SystemExit(f"текст вне безопасной зоны {b}: {bad}")
        x, y = sb[0] + dx0, sb[1] + dy0
        _, lh, lw = arr.shape
        a = arr[3:4] / 255.0
        t[:, y:y + lh, x:x + lw] = t[:, y:y + lh, x:x + lw] * (1 - a) + arr[:3] * a
        return b

    # ---------------- запись ----------------
    def save(self, t: torch.Tensor, dest: Path, quality: int = 94, grain: float = 0.0, seed: int = 0) -> None:
        if grain:
            g = torch.Generator(device=self.dev).manual_seed(seed)
            t = t + torch.randn((1,) + t.shape[1:], device=self.dev, generator=g) * grain
        u8 = t.clamp(0, 255).round().to(torch.uint8)
        if self.dev.type != "cuda":
            u8 = u8.cpu()
        data = torchvision.io.encode_jpeg(u8, quality=quality)
        data = data.cpu().numpy().tobytes() if isinstance(data, torch.Tensor) else bytes(data)
        dest = Path(dest)
        tmp = dest.with_name(dest.stem + ".part.jpg")
        tmp.write_bytes(data)
        tmp.replace(dest)
