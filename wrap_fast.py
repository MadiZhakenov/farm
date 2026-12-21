"""Быстрая сборка роликов на видеокарте — ШАБЛОН для следующих проектов (17.12, на форматах POST-2417).

Что не так в прежнем пути (wrap_2417 / wrap_2417b, ~8 роликов/мин с ПК):
  * кадр ходит RGB float32 (25 МБ на кадр) — десятки проходов по памяти видеокарты на каждый кадр (перевод цвета
    туда-обратно, размытие, смешивание); видеокарта занята «арифметикой», а не NVDEC/NVENC;
  * каждый кадр дважды идёт трубой через процессор (ffmpeg → Python → ffmpeg), ~3 МБ на кадр;
  * одна реклама распаковывается заново для каждого ролика.

Здесь:
  1. Источник: PyNvVideoCodec (NVDEC → кадр сразу в видеопамять, распаковка в своём потоке C++), запасной путь —
     ffmpeg в трубу (`WF_IO=ffmpeg`, ноутбук). Кадр копируется из буфера распаковщика сразу (своим потоком CUDA) —
     дальше распаковщик его не трогает (правило CLAUDE.md про подмену кадров соблюдено; проверка — покадровая сверка).
  2. Раскладка прямо в YUV 4:2:0 (половинная точность): Y полный, UV половинный; затемнение и смешивание —
     те же формулы, что в RGB (перевод цвета линейный): чёрный = (16,128,128). Без RGB туда-обратно.
     Слои (тексты, рамки, фон) переводятся в YUV один раз.
  3. Одна распаковка рекламы → K роликов в ногу (`run_group`): общий кадр, своя раскладка и свой кодировщик у
     каждого. План надо собирать группами по рекламе (`group_jobs`).
  4. Кодирование: PyNvVideoCodec NVENC прямо из видеопамяти (nv12), без трубы; запасной путь — ffmpeg h264_nvenc.
  5. Звук и музыка — одна команда ffmpeg на ролик (видео копируется), в пуле потоков процессора.

Форматы POST-2417: BC, C, D1, D2, F, I (A — без перекодирования рекламы: build_2417_batch.fmt_A_copy).
Подключение в новый сборщик — docs/FAST_WRAP.md.
"""
from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parent
DEV = torch.device(os.environ.get("WF_DEV", "cuda"))
GPU = DEV.type == "cuda"
DT = torch.float16 if GPU else torch.float32
if GPU:
    try:   # ожидание видеокарты — сном, а не крутящимся ядром процессора
        import ctypes as _ct
        import glob as _gl
        _dl = _gl.glob(str(Path(torch.__file__).parent / "lib" / "cudart64_*.dll"))
        if _dl:
            _ct.CDLL(_dl[0]).cudaSetDeviceFlags(4)
    except Exception:  # noqa: BLE001
        pass
W, H, FPS = 1080, 1920, 30
B = 8                                                   # кадров в пачке
RED = (252, 63, 29)
BLACK = (16.0, 128.0, 128.0)

try:
    import PyNvVideoCodec as nvc                        # noqa: N813
except Exception:  # noqa: BLE001
    nvc = None
IO = os.environ.get("WF_IO") or ("nvc" if (nvc is not None and GPU) else "ffmpeg")

# ---------------- цвет: BT.601 limited (как wrap_2417._M) ----------------
_M = np.array([[65.481, 128.553, 24.966], [-37.797, -74.203, 112.0], [112.0, -93.786, -18.214]]) / 255.0
_OFF = np.array([16.0, 128.0, 128.0])
_MI = np.linalg.inv(_M)


# Кодировщики (поток на ролик) отпускают GIL внутри Encode, но забирают обратно только через интервал переключения
# (5 мс по умолчанию), пока раскладка занята Python: замер 17.12 — 4 кодировщика 58 к/с при 5 мс, 248 к/с при 0,2 мс.
sys.setswitchinterval(float(os.environ.get("WF_SWITCH", "0.001")))

_CONST: dict = {}


def const(key, fn):
    """Неизменные тензоры в видеопамяти — один раз (каждое torch.tensor(..., device=cuda) — копия с остановкой потока)."""
    if key not in _CONST:
        _CONST[key] = fn()
    return _CONST[key]


def h2d(a: np.ndarray) -> torch.Tensor:
    """Мелкие данные пачки (сетки, рамки) в видеопамять БЕЗ ожидания всей очереди видеокарты: через закреплённую
    память (кэш torch сам не отдаёт буфер, пока копия не прошла)."""
    t = torch.from_numpy(np.ascontiguousarray(a))
    if not GPU:
        return t
    return t.pin_memory().to(DEV, non_blocking=True)


def color(rgb) -> torch.Tensor:
    """Цвет RGB → (1, 3, 1, 1) YUV."""
    rgb = tuple(float(c) for c in rgb)
    return const(("color", rgb), lambda: torch.tensor(_M @ np.asarray(rgb, np.float64) + _OFF, dtype=DT,
                                                     device=DEV).view(1, 3, 1, 1))


def rgb_yuv(x: torch.Tensor) -> torch.Tensor:
    """(n, 3, h, w) RGB 0…255 → YUV 4:4:4 того же размера."""
    w = const(("M", x.dtype, str(x.device)), lambda: torch.tensor(_M, dtype=x.dtype, device=x.device).view(3, 3, 1, 1))
    b = const(("OFF", x.dtype, str(x.device)), lambda: torch.tensor(_OFF, dtype=x.dtype, device=x.device))
    return F.conv2d(x, w, b)


def rgba_layer(rgba) -> tuple[torch.Tensor, torch.Tensor]:
    """RGBA (h, w, 4) uint8/float (numpy/тензор) → слой YUV444 (1, 3, h, w) и альфа (1, 1, h, w) 0…1 — один раз."""
    t = torch.as_tensor(np.asarray(rgba) if not isinstance(rgba, torch.Tensor) else rgba).to(DEV).float()
    x = t.permute(2, 0, 1)[None]
    return rgb_yuv(x[:, :3]).to(DT), (x[:, 3:4] / 255).to(DT)


def planes(nv: torch.Tensor, h: int, w: int) -> tuple[torch.Tensor, torch.Tensor]:
    """nv12 uint8 (k, h*3/2, w) → Y (k,1,h,w), UV (k,2,h/2,w/2) в DT."""
    k = nv.shape[0]
    y = nv[:, :h].unsqueeze(1).to(DT)
    uv = nv[:, h:].reshape(k, h // 2, w // 2, 2).permute(0, 3, 1, 2).to(DT)
    return y, uv


def up2(uv: torch.Tensor) -> torch.Tensor:
    """Цветность половинная → полная (повтор 2×2, как nv12 → RGB в прежнем пути)."""
    return F.interpolate(uv, scale_factor=2, mode="nearest")


def yuv444(y: torch.Tensor, uv: torch.Tensor) -> torch.Tensor:
    return torch.cat([y, up2(uv)], 1)


def rs(x: torch.Tensor, h: int, w: int) -> torch.Tensor:
    """Масштаб (как wrap_2417.resize: билинейно со сглаживанием)."""
    if tuple(x.shape[-2:]) == (h, w):
        return x
    return F.interpolate(x, size=(h, w), mode="bilinear", align_corners=False, antialias=True)


def blur(x: torch.Tensor, small: tuple[int, int], size: tuple[int, int], dark: float, off) -> torch.Tensor:
    """Размытый затемнённый фон (как wrap_2417.blur_bg): уменьшение в small, 3 прохода 7×7, назад в size.
    Затемнение к чёрному: (x - off) * dark + off (off = 16 для Y, 128 для UV)."""
    s = F.interpolate(x, size=small, mode="area")
    for _ in range(3):
        s = F.avg_pool2d(F.pad(s, (3, 3, 3, 3), mode="replicate"), 7, stride=1)
    s = F.interpolate(s, size=size, mode="bilinear", align_corners=False)
    return (s - off) * dark + off


def blur_yuv(y, uv, size, dark):
    """Фон для области size=(h, w) из картинки (Y, UV половинный); small — как у прежнего пути (кадр / 12)."""
    sm = (y.shape[2] // 12, y.shape[3] // 12)
    return blur(y, sm, size, dark, 16.0), blur(uv, sm, (size[0] // 2, size[1] // 2), dark, 128.0)


def rrect(h: int, w: int, r: float, soft: float = 1.5) -> torch.Tensor:
    yy = torch.arange(h, device=DEV).float()[:, None] + 0.5
    xx = torch.arange(w, device=DEV).float()[None] + 0.5
    dx = torch.clamp(torch.maximum(r - xx, xx - (w - r)), min=0)
    dy = torch.clamp(torch.maximum(r - yy, yy - (h - r)), min=0)
    return torch.clamp(0.5 - (torch.sqrt(dx * dx + dy * dy) - r) / soft, 0, 1)


def soft_shadow(mask: torch.Tensor, pad: int = 40, k: int = 25, a: float = 0.5) -> torch.Tensor:
    """Как wrap_2417.soft_shadow: (…, h, w) → (…, h + 2pad, w + 2pad)."""
    s = F.pad(mask.float().reshape(-1, 1, *mask.shape[-2:]), (pad, pad, pad, pad))
    hh, ww = s.shape[-2:]
    q = F.avg_pool2d(s, 4, ceil_mode=True)
    kk = max(3, (k // 4) | 1)
    for _ in range(3):
        q = F.avg_pool2d(q, kk, stride=1, padding=kk // 2, count_include_pad=True)
    return F.interpolate(q, size=(hh, ww), mode="bilinear", align_corners=False) * a


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def drift(t: float, amp: float = 1.0) -> tuple[float, float]:
    dx = 0.010 * math.sin(2 * math.pi * 0.23 * t + 0.4) + 0.006 * math.sin(2 * math.pi * 0.61 * t + 1.3)
    dy = 0.008 * math.sin(2 * math.pi * 0.19 * t + 2.1) + 0.005 * math.sin(2 * math.pi * 0.53 * t)
    return dx * amp, dy * amp


# ---------------- холст кадра в YUV ----------------
class Canvas:
    """k кадров 1080×1920: Y (k,1,H,W), UV (k,2,H/2,W/2) в DT. В конце pack() → nv12 uint8 для кодировщика."""

    def __init__(self, k: int, fill=BLACK):
        self.k = k
        self.Y = torch.empty((k, 1, H, W), dtype=DT, device=DEV)
        self.UV = torch.empty((k, 2, H // 2, W // 2), dtype=DT, device=DEV)
        if fill is not None:
            self.Y.fill_(fill[0])
            self.UV[:, 0].fill_(fill[1])
            self.UV[:, 1].fill_(fill[2])

    def put(self, y: int, x: int, ys: torch.Tensor, uvs: torch.Tensor) -> None:
        """Картинка как есть (без маски) в точку (y, x) — чётные координаты."""
        assert y % 2 == 0 and x % 2 == 0, (y, x)
        h, w = ys.shape[-2:]
        self.Y[:, :, y:y + h, x:x + w] = ys
        self.UV[:, :, y // 2:(y + h) // 2, x // 2:(x + w) // 2] = uvs

    def blend(self, y: int, x: int, src: torch.Tensor, a) -> None:
        """src — YUV444 (n,3,h,w) или цвет (1,3,1,1); a — (n,1,h,w) 0…1 или число. Любые координаты, с обрезкой.
        Цветность смешивается в полном размере внутри чётной рамки и усредняется 2×2 — как в прежнем пути
        (RGB полный → nv12), поэтому края масок и нечётные места совпадают с прежней картинкой."""
        img = src.shape[-1] > 1 or src.shape[-2] > 1
        h, w = (src.shape[-2:] if img else a.shape[-2:])
        y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
        if y0 >= y1 or x0 >= x1:
            return
        s = src[:, :, y0 - y:y1 - y, x0 - x:x1 - x] if img else src
        if isinstance(a, torch.Tensor):
            aa = a[:, :, y0 - y:y1 - y, x0 - x:x1 - x]
        else:
            aa = float(a)
        d = self.Y[:, :, y0:y1, x0:x1]
        d.copy_(d * (1 - aa) + s[:, :1] * aa)
        ey0, ey1, ex0, ex1 = y0 & ~1, (y1 + 1) & ~1, x0 & ~1, (x1 + 1) & ~1
        cu = self.UV[:, :, ey0 // 2:ey1 // 2, ex0 // 2:ex1 // 2]
        full = up2(cu)
        sub = full[:, :, y0 - ey0:y1 - ey0, x0 - ex0:x1 - ex0]
        sub.copy_(sub * (1 - aa) + s[:, 1:] * aa)
        cu.copy_(F.avg_pool2d(full, 2))

    def darken(self, y: int, x: int, a: torch.Tensor) -> None:
        self.blend(y, x, color((0, 0, 0)), a)

    def tone(self, y0: int, y1: int, f: float) -> None:
        """Строки y0…y1 (чётные) умножить на f в RGB = к чёрному в YUV."""
        self.Y[:, :, y0:y1] = (self.Y[:, :, y0:y1] - 16) * f + 16
        self.UV[:, :, y0 // 2:y1 // 2] = (self.UV[:, :, y0 // 2:y1 // 2] - 128) * f + 128

    def pack(self, out: torch.Tensor | None = None) -> torch.Tensor:
        k = self.k
        if out is None:
            out = torch.empty((k, H * 3 // 2, W), dtype=torch.uint8, device=DEV)
        out[:, :H].copy_(self.Y[:, 0].round().clamp_(0, 255))
        out[:, H:].view(k, H // 2, W // 2, 2).copy_(self.UV.permute(0, 2, 3, 1).round().clamp_(0, 255))
        return out


def thumbs(y: torch.Tensor, uv: torch.Tensor) -> torch.Tensor:
    """Кадры 96×54 RGB uint8 (k,96,54,3) для G.bad_frames_arr — из плоскостей, без второй распаковки."""
    ys = F.interpolate(y, size=(96, 54), mode="area").float()
    us = F.interpolate(uv, size=(96, 54), mode="area").float()
    off = const(("OFF4", str(y.device)), lambda: torch.tensor(_OFF, device=y.device, dtype=torch.float32).view(1, 3, 1, 1))
    mi = const(("MI", str(y.device)), lambda: torch.tensor(_MI, device=y.device, dtype=torch.float32).view(3, 3, 1, 1))
    rgb = F.conv2d(torch.cat([ys, us], 1) - off, mi)
    return rgb.round().clamp(0, 255).to(torch.uint8).permute(0, 2, 3, 1)


def nv_thumbs(nv: torch.Tensor, h: int, w: int) -> torch.Tensor:
    return thumbs(*planes(nv, h, w))


# ---------------- источники и кодировщики ----------------
def probe(p: Path) -> tuple[int, int, float, int, float]:
    import json
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,nb_frames", "-show_entries", "format=duration", "-of", "json",
                        str(p)], capture_output=True, text=True).stdout
    d = json.loads(r)
    s = d["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return s["width"], s["height"], int(a) / int(b), int(s.get("nb_frames") or 0), float(d["format"]["duration"])


class Src:
    """Кадры видео пачками: nv12 uint8 (k, h*3/2, w) в видеопамяти. Конец файла — повтор последнего кадра
    (как прежний FrameReader) или по кругу (loop=True). Источник должен быть 30 к/с (заготовки — заранее)."""

    def __init__(self, path: Path, t0: float = 0.0, loop: bool = False, io: str | None = None):
        self.path, self.loop = Path(path), loop
        self.w, self.h, fps, self.nf, _ = probe(self.path)
        assert abs(fps - FPS) < 0.01, f"{self.path.name}: {fps} к/с — сначала заготовка 30 к/с"
        self.hh = self.h * 3 // 2
        self.start = int(round(t0 * FPS))
        self.io = io or IO
        self.last = None
        self.bufs = [torch.empty((B, self.hh, self.w), dtype=torch.uint8, device=DEV) for _ in range(3)]
        self.used: list = [None] * 3                     # буфер свободен, когда раскладка, читавшая его, прошла
        self.j, self.prev = 0, None
        if self.io == "nvc":
            self.cs = torch.cuda.Stream()
            self._open_nvc(self.start)
        else:
            self._open_ff(t0)

    # PyNvVideoCodec: распаковка в своём потоке C++ (буфер вперёд), кадры — в видеопамяти
    def _open_nvc(self, start: int):
        self.dec = nvc.ThreadedDecoder(str(self.path), buffer_size=2 * B, gpu_id=0, use_device_memory=True,
                                       output_color_type=nvc.OutputColorType.NATIVE, start_frame=start)

    def _open_ff(self, t0: float):
        cmd = ["ffmpeg", "-v", "error", "-nostdin"] + (["-hwaccel", "cuda"] if GPU else []) + \
              (["-stream_loop", "-1"] if self.loop else []) + ["-ss", f"{t0:.3f}", "-i", str(self.path),
                                                                "-f", "rawvideo", "-pix_fmt", "nv12", "-"]
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.hh * self.w * 2)
        self.pin = torch.empty((B, self.hh * self.w), dtype=torch.uint8)
        if GPU:
            self.pin = self.pin.pin_memory()

    def _frames_nvc(self, k: int) -> list:
        out = []
        while len(out) < k:
            got = self.dec.get_batch_frames(k - len(out))
            if not got:
                if not self.loop:
                    break
                self.dec.end()
                self._open_nvc(0)
                continue
            out += got
        return out

    def read(self, k: int) -> torch.Tensor:
        if GPU and self.prev is not None:                # раскладка прошлой пачки уже поставлена в очередь — отметка
            ev0 = torch.cuda.Event()
            ev0.record()
            self.used[self.prev] = ev0
        j = self.j
        self.j = (j + 1) % len(self.bufs)
        self.prev = j
        buf = self.bufs[j]
        n = 0
        if self.io == "nvc":
            frs = self._frames_nvc(k)
            with torch.cuda.stream(self.cs):
                if self.used[j] is not None:
                    self.cs.wait_event(self.used[j])
                for i, fr in enumerate(frs):
                    t = torch.from_dlpack(fr)
                    if t.dim() == 3:
                        t = t.squeeze(-1) if t.shape[-1] == 1 else t.squeeze(0)
                    buf[i].copy_(t)
                ev = torch.cuda.Event(blocking=True)
                ev.record(self.cs)
            ev.synchronize()                             # кадры распаковщика скопированы — дальше он их может трогать
            torch.cuda.current_stream().wait_event(ev)
            n = len(frs)
        else:
            mv = memoryview(self.pin.numpy()).cast("B")
            need, got = k * self.hh * self.w, 0
            while got < need:
                r = self.p.stdout.readinto(mv[got:need])
                if not r:
                    break
                got += r
            n = got // (self.hh * self.w)
            if n:
                if GPU and self.used[j] is not None:
                    torch.cuda.current_stream().wait_event(self.used[j])
                buf[:n].view(n, -1).copy_(self.pin[:n])
        if n:
            self.last = buf[n - 1:n]
        if n < k:
            if self.last is None:
                raise RuntimeError(f"{self.path.name}: нет кадров")
            buf[n:k].copy_(self.last.expand(k - n, -1, -1))
        return buf[:k]

    def close(self):
        if self.io == "nvc":
            try:
                self.dec.end()
            except Exception:  # noqa: BLE001
                pass
        else:
            self.p.kill()


class _NV12:
    """Кадр nv12 в видеопамяти для NVENC: плоскости Y и UV по адресу тензора, без копии."""

    class _CAI:
        def __init__(self, shape, strides, ptr):
            self.__cuda_array_interface__ = {"shape": shape, "strides": strides, "data": (int(ptr), False),
                                             "typestr": "|u1", "version": 3}

    def __init__(self, t: torch.Tensor):
        p = t.data_ptr()
        self.t = t
        self.pl = [self._CAI((H, W, 1), (W, 1, 1), p), self._CAI((H // 2, W // 2, 2), (W, 2, 1), p + W * H)]

    def cuda(self):
        return self.pl


def _wbs(f, bs) -> int:
    """Выход NVENC (PyNvVideoCodec 2.x: список пакетов {"data": …}; старые версии — байты) → файл. Число пакетов."""
    if not bs:
        return 0
    if isinstance(bs, (list, tuple)):
        for p in bs:
            f.write(bytes(p["data"]) if isinstance(p, dict) else bytearray(p))
        return len(bs)
    f.write(bytearray(bs))
    return 1


ENC = dict(cq=20, maxbitrate=14_000_000, vbvbufsize=28_000_000)      # как партия 2417 (ffmpeg -cq 20 -maxrate 14M)


class Sink:
    """Кодировщик одного ролика в своём потоке: пачки nv12 (k, H*3/2, W) из видеопамяти → файл .h264 (Annex B).
    nvc: PyNvVideoCodec NVENC прямо из видеопамяти; ffmpeg: труба в h264_nvenc (запасной путь)."""

    def __init__(self, out: Path, io: str | None = None, enc: dict | None = None):
        self.out, self.io, self.enc = Path(out), io or IO, {**ENC, **(enc or {})}
        self.q: queue.Queue = queue.Queue(maxsize=2)
        self.free: queue.Queue = queue.Queue()
        for _ in range(3):
            self.free.put((torch.empty((B, H * 3 // 2, W), dtype=torch.uint8, device=DEV), ()))
        self.th_: list = []
        self.n = 0
        self.err: BaseException | None = None
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def buf(self) -> torch.Tensor:
        """Свободный буфер. NVENC копирует кадр к себе АСИНХРОННО (Encode возвращается раньше): новая запись в буфер
        ждёт на видеокарте события «кодировщик дочитал» (замер 16:30: без этого 1 кадр на ~40 тыс. — середина кадра
        из следующей пачки, последний кадр пачки)."""
        b, evs = self.free.get()
        if GPU:
            for e in evs:
                torch.cuda.current_stream().wait_event(e)
        return b

    def _encoder(self):
        kw = dict(codec="h264", preset="P1", tuning_info="high_quality", rc="vbr", fps=FPS, gop=250, bf=0,
                  cudastream=self.es.cuda_stream)
        try:
            return nvc.CreateEncoder(W, H, "NV12", False, **kw, **self.enc)
        except Exception:  # noqa: BLE001
            e2 = {k: v for k, v in self.enc.items() if k != "cq"}
            return nvc.CreateEncoder(W, H, "NV12", False, **kw, **e2)

    def _run(self):
        try:
            if self.io == "nvc":
                torch.zeros(1, device=DEV)               # контекст CUDA в этом потоке
                self.es = torch.cuda.Stream()            # копии кодировщика — в этом потоке видеокарты
                enc = self._encoder()
                # NVENC отдаёт пакет кадра на 3 кадра позже (замер: 0,0,0,1,1…) и читает буфер асинхронно → буфер
                # свободен, только когда вышли пакеты ВСЕХ его кадров (раньше: кадр 991 = половина кадра 1007).
                pend: list = []
                n_in = n_out = 0
                with open(self.out, "wb") as f:
                    while (it := self.q.get()) is not None:
                        b, k, ev = it
                        ev.synchronize()
                        for i in range(k):
                            n_out += _wbs(f, enc.Encode(_NV12(b[i])))
                        n_in += k
                        e1, e0 = torch.cuda.Event(), torch.cuda.Event()
                        e1.record(self.es)
                        e0.record(torch.cuda.default_stream())
                        pend.append((b, n_in, (e1, e0)))
                        while pend and pend[0][1] <= n_out:
                            self.free.put((pend[0][0], pend[0][2]))
                            pend.pop(0)
                    n_out += _wbs(f, enc.EndEncode())
                    for b, _, evs in pend:
                        self.free.put((b, evs))
                    self.n_pk = n_out
            else:
                e = self.enc
                cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}", "-r", str(FPS),
                       "-i", "-"]
                cmd += (["-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr", "-cq", str(e["cq"]),
                         "-maxrate", str(e["maxbitrate"]), "-bufsize", str(e["vbvbufsize"])] if GPU else
                        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"])
                p = subprocess.Popen(cmd + ["-f", "h264", str(self.out)], stdin=subprocess.PIPE)
                pin = torch.empty((B, H * 3 // 2 * W), dtype=torch.uint8)
                if GPU:
                    pin = pin.pin_memory()
                while (it := self.q.get()) is not None:
                    b, k, ev = it
                    if ev is not None:
                        ev.synchronize()
                    pin[:k].copy_(b[:k].view(k, -1))
                    self.free.put((b, ()))
                    p.stdin.write(memoryview(pin[:k].numpy()).cast("B"))
                p.stdin.close()
                if p.wait():
                    raise RuntimeError("ffmpeg nvenc")
        except BaseException as e:  # noqa: BLE001
            self.err = e
            while True:                                   # не держать раскладку: дочитать очередь
                it = self.q.get()
                if it is None:
                    break
                self.free.put((it[0], ()))

    def put(self, b: torch.Tensor, k: int, th: torch.Tensor) -> None:
        self.th_.append(th)
        self.n += k
        ev = None
        if GPU:
            ev = torch.cuda.Event(blocking=True)
            ev.record()
        self.q.put((b, k, ev))

    def close(self) -> np.ndarray:
        self.q.put(None)
        self.th.join()
        if self.err:
            raise self.err
        return torch.cat(self.th_).cpu().numpy() if self.th_ else np.zeros((0, 96, 54, 3), np.uint8)


# ---------------- раскладки POST-2417 ----------------
class Ctx:
    """Общее на пачку для всех роликов одной рекламы: кадры рекламы и всё, что из них считается один раз."""

    def __init__(self, nv: torch.Tensor, ts: list[float], D: float):
        self.nv, self.ts, self.D, self.k = nv, ts, D, nv.shape[0]
        self.memo: dict = {}

    def ad(self):
        if "ad" not in self.memo:
            self.memo["ad"] = planes(self.nv, H, W)
        return self.memo["ad"]

    def get(self, key, fn):
        if key not in self.memo:
            self.memo[key] = fn()
        return self.memo[key]

    def card(self, crop_top: int, crop_h: int, h: int, w: int):
        """Реклама (строки crop_top…crop_top+crop_h) в размер w×h: Y и UV — общие на все раскладки пачки."""
        def mk():
            y, uv = self.ad()
            y = y[:, :, crop_top:crop_top + crop_h]
            uv = uv[:, :, crop_top // 2:(crop_top + crop_h) // 2]
            return rs(y, h, w), rs(uv, h // 2, w // 2)
        return self.get(("card", crop_top, crop_h, h, w), mk)

    def blur(self, card_key, size, dark):
        def mk():
            y, uv = self.card(*card_key)
            return blur_yuv(y, uv, size, dark)
        return self.get(("blur", card_key, size, dark), mk)


def _sl(idx: list[int]):
    """Номера кадров пачки → срез (индекс списком — это копия номеров в видеокарту с остановкой потока)."""
    if idx == list(range(idx[0], idx[-1] + 1)):
        return slice(idx[0], idx[-1] + 1)
    return h2d(np.array(idx, np.int64))


def _even(x: float) -> int:
    return int(round(x / 2)) * 2


class LayC:
    """C: сверху слайм 1080×760 (байты исходника, зеркало по флагу), снизу реклама 652×1160 на своём размытом фоне."""

    OH, AH = 760, 1160

    def __init__(self, j: dict, D: float):
        self.aw = _even(W * self.AH / H)                                   # 652
        m = rrect(self.AH, self.aw, 28)[None, None].to(DT)
        self.am = m
        self.mirror = bool(j.get("mirror"))
        self.y0 = min(1920 - self.OH, int(j.get("crop_y", 1920 * 0.30)))
        self.sl = Src(ROOT / j["slime"], float(j.get("slime_t0", 0.0)), loop=True)

    def slime(self, k):
        nv = self.sl.read(k)
        y, uv = planes(nv, self.sl.h, self.sl.w)
        y = y[:, :, self.y0:self.y0 + self.OH]
        uv = uv[:, :, self.y0 // 2:(self.y0 + self.OH) // 2]
        if self.sl.w != W:
            y, uv = rs(y, self.OH, W), rs(uv, self.OH // 2, W // 2)
        return y, uv

    def __call__(self, cx: Ctx, cv: Canvas) -> None:
        OH, AH, aw = self.OH, self.AH, self.aw
        y, uv = self.slime(cx.k)
        if self.mirror:
            y, uv = y.flip(3), uv.flip(3)
        cv.put(0, 0, y, uv)
        ck = (0, H, AH, aw)
        by, buv = cx.blur(ck, (AH, W), 0.6)
        cv.put(OH, 0, by, buv)
        cy, cuv = cx.card(*ck)
        cv.blend(OH, (W - aw) // 2, yuv444(cy, cuv), self.am)

    def close(self):
        self.sl.close()


class LayI(LayC):
    """I: как C (слайм без зеркала, строки 30 %…), плюс полоска до конца ролика и таймер на стыке."""

    def __init__(self, j: dict, D: float):
        j2 = dict(j, mirror=False, crop_y=int(1920 * 0.30))
        super().__init__(j2, D)
        self.D = D
        self.trk = rrect(14, 800, 7)[None, None].to(DT)
        self.white, self.red = color((255, 255, 255)), color(RED)
        self.xs = torch.arange(800, device=DEV).float() + 0.5
        self.ys = torch.arange(14, device=DEV).float()[:, None] + 0.5
        self.timers: dict = {}

    def __call__(self, cx: Ctx, cv: Canvas) -> None:
        super().__call__(cx, cv)
        OH, D, ts = self.OH, self.D, cx.ts
        cv.blend(OH - 7, 140, self.white, self.trk * 0.45)
        fwv = h2d(np.array([max(14, int(800 * min(1.0, t / D))) for t in ts], np.float32))[:, None, None]
        xs = self.xs[None, None]
        dx = torch.clamp(torch.maximum(7 - xs, xs - (fwv - 7)), min=0)
        dy = torch.clamp(torch.maximum(7 - self.ys, self.ys - 7), min=0)[None]
        pm = torch.clamp(0.5 - (torch.sqrt(dx * dx + dy * dy) - 7) / 1.5, 0, 1) * (xs < fwv)
        cv.blend(OH - 7, 140, self.red, pm[:, None].to(DT))
        lefts = [max(0, int(math.ceil(D - t))) for t in ts]
        import wrap_2417 as Wr
        for lv in sorted(set(lefts)):
            if lv not in self.timers:
                self.timers[lv] = rgba_layer(Wr.text_img(f"0:{lv:02d}", 44, outline=5))
            ti, ta = self.timers[lv]
            idx = _sl([i for i, v in enumerate(lefts) if v == lv])
            if idx == slice(0, cx.k):
                cv.blend(OH - 7 - 14 - ti.shape[2], 940 - ti.shape[3], ti, ta)
            else:                                        # смена секунды внутри пачки — по кадрам
                sub = Canvas.__new__(Canvas)
                sub.Y, sub.UV = cv.Y[idx], cv.UV[idx]
                sub.k = sub.Y.shape[0]
                sub.blend(OH - 7 - 14 - ti.shape[2], 940 - ti.shape[3], ti, ta)
                cv.Y[idx], cv.UV[idx] = sub.Y, sub.UV


class LayF:
    """F: тёмный фон, заголовок, реклама 0,8 (864×1536) в скруглённой карточке с красной рамкой."""

    def __init__(self, j: dict, D: float):
        import build_2417 as M
        import wrap_2417 as Wr
        from PIL import Image
        bg = torch.tensor(j.get("bg", (14, 14, 14)), device=Wr.DEV).float()
        title = j["title"]
        p = M.text_layer(title, M.font("bold", 54), 262, accent={1: RED} if len(title) > 1 else None,
                         name=f"F_wf_{os.getpid()}_{threading.get_ident()}", shadow=False)
        tit = torch.from_numpy(np.asarray(Image.open(p).convert("RGBA"))).to(Wr.DEV).float()
        p.unlink(missing_ok=True)
        self.fw, self.fh = 864, 1536
        self.fx, self.fy, r = (W - self.fw) // 2, 352, 36
        fring = (Wr.rrect(self.fh + 8, self.fw + 8, r + 4) - F.pad(Wr.rrect(self.fh, self.fw, r), (4, 4, 4, 4))).clamp(0, 1)
        fb = bg.expand(H, W, 3).clone()                  # неподвижное — ровно как прежний путь (RGB), в YUV один раз
        Wr.put_rgba(fb, tit, 0, 0)
        Wr.blend(fb, torch.tensor(RED, device=Wr.DEV).float().expand(self.fh + 8, self.fw + 8, 3), fring, self.fy - 4, self.fx - 4)
        x = rgb_yuv(fb.to(DEV).permute(2, 0, 1)[None].float())
        self.by = x[:, :1].to(DT)
        self.buv = F.avg_pool2d(x[:, 1:], 2).to(DT)
        self.m = rrect(self.fh, self.fw, r)[None, None].to(DT)

    def __call__(self, cx: Ctx, cv: Canvas) -> None:
        cv.Y.copy_(self.by.expand(cx.k, -1, -1, -1))
        cv.UV.copy_(self.buv.expand(cx.k, -1, -1, -1))
        cy, cuv = cx.card(0, H, self.fh, self.fw)
        cv.blend(self.fy, self.fx, yuv444(cy, cuv), self.m)

    def close(self):
        pass


_CUTS: dict = {}
CUT_DIR = ROOT / "downloads/2417_gen/cut"


def cut_frames(ni: list, pin: torch.Tensor | None) -> torch.Tensor:
    """Кадры креатора из заготовок npy (RGBA 540×960) → (k, 4, 960, 540) DT, зеркало по флагу."""
    k = len(ni)
    arrs = []
    for name, idx, _ in ni:
        if name not in _CUTS:
            _CUTS[name] = np.load(CUT_DIR / f"{name}.npy", mmap_mode="r")
        a = _CUTS[name]
        arrs.append(a[min(len(a) - 1, idx)])
    if GPU:
        pin = torch.empty((k, *arrs[0].shape), dtype=torch.uint8, pin_memory=True)
        pn = pin.numpy()
        for i, a in enumerate(arrs):
            pn[i] = a
        g = pin.to(DEV, non_blocking=True)
    else:
        g = torch.from_numpy(np.stack(arrs)).to(DEV)
    g = g.permute(0, 3, 1, 2).to(DT)
    fl = [i for i, (_, _, f) in enumerate(ni) if f]
    if fl:
        g[fl] = g[fl].flip(3)
    return g


class _Creator:
    """План креатора как wrap_2417 (такты рекламы → куски ролика-реакции): на каждый момент кадр, рамка лица, кусок."""

    def __init__(self, j: dict, ad: Path, lib: dict):
        import wrap_2417 as Wr
        self.Wr = Wr
        Bt = Wr.beats(ad)
        self.Bt = Bt
        self.segs = Bt.segments()
        names = Wr.PEOPLE[j["person"]]
        r = Wr.plan_track({k: lib[k]["F"] for k in names}, self.segs)
        assert r, f"{j['person']}: нет кусков под такты"
        self.cr = Wr.Creator(lib, self.segs, r[1], mirror=bool(j.get("mirror")), half=True)
        self.pin = torch.empty((B, 960, 540, 4), dtype=torch.uint8).pin_memory() if GPU else None

    def plan(self, ts):
        cr = self.cr
        ni, boxes, ks = [], [], []
        for t in ts:
            k = next((i for i, (a, b, _) in enumerate(cr.segs) if a <= t < b), len(cr.segs) - 1)
            a = cr.segs[k][0]
            name, st0, flip = cr.picks[k]
            cr.j = cr.lib[name]["j"]
            st = st0 + (t - a)
            box = cr.face_box(st)
            fl = cr.mirror != flip
            if fl:
                box = np.array([1 - box[2], box[1], 1 - box[0], box[3]])
            ni.append((name, int(round(st * FPS)), fl))
            boxes.append(box)
            ks.append(k)
        return ni, boxes, ks


def _grid(rects, fh, fw, k, oh, ow):
    """Вырез (x0, y0, x1, y1) в целых пикселях каждого кадра → сетка выборки (k, oh, ow, 2) (как interpolate)."""
    t = np.zeros((k, 2, 3), np.float32)
    for i, (x0, y0, x1, y1) in enumerate(rects):
        cw, ch = x1 - x0, y1 - y0
        t[i, 0, 0], t[i, 0, 2] = cw / fw, (2 * x0 + cw) / fw - 1
        t[i, 1, 1], t[i, 1, 2] = ch / fh, (2 * y0 + ch) / fh - 1
    return F.affine_grid(h2d(t), (k, 1, oh, ow), align_corners=False).to(DT)


class LayD(_Creator):
    """D1: креатор сверху 760 / реклама снизу 1160; D2: наоборот. Реклама — вырез 150…1697 → 810×1160 на своём фоне."""

    OH, AH, AW = 760, 1160, 810

    def __init__(self, j: dict, D: float, ad: Path, lib: dict):
        super().__init__(j, ad, lib)
        self.d1 = j["fmt"] == "D1"
        self.ay, self.oy = (self.OH, 0) if self.d1 else (0, self.AH)

    def __call__(self, cx: Ctx, cv: Canvas) -> None:
        OH, AH, AW = self.OH, self.AH, self.AW
        ck = (150, 1547, AH, AW)
        by, buv = cx.blur(ck, (AH, W), 0.45)
        cv.put(self.ay, 0, by, buv)
        cy, cuv = cx.card(*ck)
        cv.blend(self.ay, (W - AW) // 2, yuv444(cy, cuv), 1.0)     # x = 135 — нечётный, поэтому через blend
        ni, boxes, ks = self.plan(cx.ts)
        src = cut_frames(ni, self.pin)[:, :3]
        fh, fw = src.shape[-2:]
        rects = []
        for bx, kk, t in zip(boxes, ks, cx.ts):
            zoom = 1.0 if kk % 2 == 0 else 1.18
            face_h = (bx[3] - bx[1]) * fh
            ch = min(fh, face_h / 0.36 / zoom)
            cw = ch * W / OH
            if cw > fw:
                cw = fw
                ch = cw * OH / W
            sx, sy = drift(t)
            cxx = (bx[0] + bx[2]) / 2 * fw
            cyy = bx[1] * fh + face_h * 0.42
            x0 = min(max(0, cxx - cw / 2 + sx * cw), fw - cw)
            y0 = min(max(0, cyy - ch * 0.42 + sy * ch), fh - ch)
            rects.append((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
        yuv = rgb_yuv(src)
        g = _grid(rects, fh, fw, cx.k, OH, W)
        oy_ = F.grid_sample(yuv[:, :1], g, mode="bilinear", padding_mode="border", align_corners=False)
        g2 = _grid(rects, fh, fw, cx.k, OH // 2, W // 2)
        ouv = F.grid_sample(yuv[:, 1:], g2, mode="bilinear", padding_mode="border", align_corners=False)
        cv.put(self.oy, 0, oy_, ouv)
        sy_ = OH if self.d1 else AH
        cv.tone(sy_ - 2, sy_ + 2, 0.3)

    def close(self):
        pass


class LayBC(_Creator):
    """BC: реклама на весь кадр; пока телефон на весь экран — реклама уходит в карточку слева (тень, размытый фон);
    креатор без фона (силуэт из заготовки) снизу справа."""

    CARD, FACE_PX, CUT_H, FACE_CX, LIFT = 0.66, 235, 900, 790, 150

    def __init__(self, j: dict, D: float, ad: Path, lib: dict):
        super().__init__(j, ad, lib)
        self.s_a, self.s_b = self.Bt.spans[0][0], self.Bt.spans[-1][1]
        self.cmask: dict = {}
        self.CY0 = max(0, H - self.CUT_H - 140)
        ch = H - self.CY0
        yc = torch.arange(self.CY0, H, device=DEV).float()
        self.fade = (1 - ((yc - (H - self.LIFT)) / (self.LIFT + 19)).clamp(0, 1)).to(DT)[None, None, :, None]
        self.Yc = yc[:, None]
        self.Xc = torch.arange(W, device=DEV).float()[None]
        self.CHh = ch

    def __call__(self, cx: Ctx, cv: Canvas) -> None:
        ay, auv = cx.ad()
        cv.Y.copy_(ay)
        cv.UV.copy_(auv)
        groups: dict = {}
        for i, t in enumerate(cx.ts):
            kc = ease((t - self.s_a + 0.05) / 0.4) * (1 - ease((t - self.s_b + 0.3) / 0.4))
            if kc > 0.002:
                sc = 1 - (1 - self.CARD) * kc
                hh, w2 = int(H * sc) // 2 * 2, int(W * sc) // 2 * 2
                xx = int(round((W - w2) / 2 * (1 - kc) + 30 * kc))
                yy = int(round((H - hh) / 2 * (1 - kc) + 190 * kc))
                groups.setdefault((hh, w2, xx, yy, round(kc, 3)), []).append(i)
        for (hh, w2, xx, yy, kc), idx in groups.items():
            sub = Canvas.__new__(Canvas)
            sub.k = len(idx)
            idx = _sl(idx)
            yb, uvb = ay[idx], auv[idx]
            bly, bluv = blur_yuv(yb, uvb, (H, W), 0.5)
            sub.Y = bly * kc + yb * (1 - kc)
            sub.UV = bluv * kc + uvb * (1 - kc)
            key = (hh, w2, kc)
            if key not in self.cmask:
                al = rrect(hh, w2, 44 * kc + 0.5)
                self.cmask[key] = (al[None, None].to(DT), soft_shadow(al, 30, 21, 0.5 * kc).to(DT))
            al, csh = self.cmask[key]
            sub.darken(yy - 30 + 10, xx - 30, csh)
            sm = yuv444(rs(yb, hh, w2), rs(uvb, hh // 2, w2 // 2))
            sub.blend(yy, xx, sm, al)
            cv.Y[idx], cv.UV[idx] = sub.Y, sub.UV
        # креатор без фона: как в прежнем пути — вырез строк y0…y1 растянут в oh строк
        ni, boxes, ks = self.plan(cx.ts)
        src = cut_frames(ni, self.pin)                    # (k,4,960,540)
        fh, fw = src.shape[-2:]
        k = cx.k
        tn = np.zeros((k, 2, 3), np.float32)
        wb = np.zeros((k, 4), np.float32)
        for i, (bx, kk, t) in enumerate(zip(boxes, ks, cx.ts)):
            zoom = 1.0 if kk % 2 == 0 else 1.12
            face_h = (bx[3] - bx[1]) * fh
            sc_c = self.FACE_PX * zoom / face_h
            dx_, dy_ = drift(t, 0.6)
            chh = self.CUT_H / sc_c
            cw = min(fw, chh * 0.85)
            cxx = (bx[0] + bx[2]) / 2 * fw + dx_ * cw
            y0 = max(0.0, bx[1] * fh - face_h * 0.6 + dy_ * chh)
            x0 = min(max(0.0, cxx - cw / 2), fw - cw)
            y1 = min(fh, y0 + chh)
            r0, r1, c0, c1 = int(y0), int(y1), int(x0), int(x0 + cw)        # вырез прежнего пути (до укорочения)
            y1 = min(y1, y0 + self.CUT_H / sc_c)
            y1 = y0 + min(y1 - y0, (H + 20 - 1240 + face_h * sc_c * 0.6) / sc_c)
            oh = int((y1 - y0) * sc_c) // 2 * 2
            ow = int(cw * sc_c) // 2 * 2
            px = int(self.FACE_CX - ow / 2)
            py = H - oh + 20
            # холст (X, Y) → кадр: x = c0 + (X - px + 0.5) * (c1-c0)/ow - 0.5 ; y = r0 + (Y - py + 0.5) * (r1-r0)/oh - 0.5
            sxx, syy = (c1 - c0) / ow, (r1 - r0) / oh
            # нормированные: Xn = (2X+1)/W - 1 → X + 0.5 = (Xn+1) W/2 ; xn = (x + 0.5) / fw * 2 - 1
            tn[i, 0, 0] = sxx * W / fw
            tn[i, 0, 2] = (2 * c0 + 2 * sxx * (W / 2 - px)) / fw - 1
            tn[i, 1, 1] = syy * self.CHh / fh
            tn[i, 1, 2] = (2 * r0 + 2 * syy * (self.CY0 + self.CHh / 2 - py)) / fh - 1
            wb[i] = (py, py + oh, px, px + ow)
        grid = F.affine_grid(h2d(tn), (k, 1, self.CHh, W), align_corners=False).to(DT)
        im = F.grid_sample(src, grid, mode="bilinear", padding_mode="zeros", align_corners=False)
        wbt = h2d(wb)[:, :, None, None]
        Yc, Xc = self.Yc[None], self.Xc[None]
        win = ((Yc >= wbt[:, 0:1]) & (Yc < wbt[:, 1:2]) & (Xc >= wbt[:, 2:3]) & (Xc < wbt[:, 3:4])).to(DT)
        al = (im[:, 3:4] / 255 * win * self.fade).clamp(0, 1)
        # тень: размытие альфы в 1/4 (как soft_shadow), на 8 строк ниже, 0,45
        q = F.avg_pool2d(al.float(), 4, ceil_mode=True)
        for _ in range(3):
            q = F.avg_pool2d(q, 5, stride=1, padding=2, count_include_pad=True)
        shd = (F.interpolate(q, size=al.shape[-2:], mode="bilinear", align_corners=False) * 0.45).to(DT)
        shd = F.pad(shd, (0, 0, 8, 0))[:, :, :self.CHh]
        cv.darken(self.CY0, 0, shd)
        cv.blend(self.CY0, 0, rgb_yuv(im[:, :3]), al)

    def close(self):
        pass


LAYOUTS = {"C": LayC, "I": LayI, "F": LayF, "D1": LayD, "D2": LayD, "BC": LayBC}


def make_layout(j: dict, D: float, ad: Path, lib: dict | None):
    L = LAYOUTS[j["fmt"]]
    if L in (LayD, LayBC):
        return L(j, D, ad, lib)
    return L(j, D)


# ---------------- одна реклама → K роликов в ногу ----------------
def run_group(ad: Path, jobs: list[dict], outs: list[Path], lib: dict | None = None, log=print) -> dict:
    """Реклама распаковывается ОДИН раз; на каждую пачку кадров — K раскладок и K кодировщиков (.h264 в outs).
    Вернёт {"n": кадров, "thumbs": [K массивов 96×54], "ad_thumbs": ..., "sec": время}."""
    t0 = time.time()
    if GPU:
        torch.cuda.set_stream(torch.cuda.Stream())       # свой поток CUDA у группы (не общий «нулевой»)
    src = Src(ad)
    n = src.nf or int(round(probe(ad)[4] * FPS))
    D = n / FPS
    lays = [make_layout(j, D, ad, lib) for j in jobs]
    sinks = [Sink(o) for o in outs]
    ad_th = []
    pr = {"read": 0.0, "lay": 0.0, "wait_enc": 0.0}
    try:
        for i0 in range(0, n, B):
            k = min(B, n - i0)
            t_ = time.perf_counter()
            nv = src.read(k)
            pr["read"] += time.perf_counter() - t_
            cx = Ctx(nv, [(i0 + i) / FPS for i in range(k)], D)
            ad_th.append(thumbs(*cx.ad()))
            for lay, sk in zip(lays, sinks):
                t_ = time.perf_counter()
                cv = Canvas(k, fill=BLACK if isinstance(lay, LayD) else None)
                lay(cx, cv)
                t2 = time.perf_counter()
                b = sk.buf()
                t3 = time.perf_counter()
                cv.pack(b[:k])
                sk.put(b, k, thumbs(cv.Y, cv.UV))
                del cv
                t4 = time.perf_counter()
                pr["lay"] += (t2 - t_) + (t4 - t3)
                pr["wait_enc"] += t3 - t2
                pr[lay.__class__.__name__] = pr.get(lay.__class__.__name__, 0.0) + (t2 - t_) + (t4 - t3)
    finally:
        src.close()
        for lay in lays:
            lay.close()
    ths = [s.close() for s in sinks]
    del lays, sinks, src, cx
    if GPU:
        torch.cuda.current_stream().synchronize()
        torch.cuda.empty_cache()                         # кэш памяти не копится между группами (CLAUDE.md)
    return {"n": n, "D": D, "thumbs": ths, "ad_thumbs": torch.cat(ad_th).cpu().numpy(), "sec": time.time() - t0,
            "prof": {k_: round(v, 1) for k_, v in pr.items()}}


def group_jobs(jobs: list[dict], k_max: int = 6) -> list[list[dict]]:
    """Строки плана (кроме A) → группы по одной рекламе (≤ k_max в группе). Для нового проекта план сразу
    раздаёт рекламе по K форматов — тогда одна распаковка кормит K роликов."""
    by: dict = {}
    for j in jobs:
        if j["fmt"] != "A":
            by.setdefault(j["ad"], []).append(j)
    out = []
    for ad, js in sorted(by.items(), key=lambda x: -len(x[1])):
        for i in range(0, len(js), k_max):
            out.append(js[i:i + k_max])
    return out


def mux(h264: Path, ad: Path, dest: Path, track: str, ss: float, D: float, vol: float = 0.30) -> None:
    """Видео (копия) + звук рекламы + музыка с первой секунды под голос (sidechain) → −14 LUFS: одна команда."""
    from core import gpu_ffmpeg as G
    mus = sorted((ROOT / "downloads/yt_music_fix_1119/noCID").glob(f"{track}*.mp3"))[0]
    fc = (f"[1:a]aresample=48000,asplit=2[v1][v2];"
          f"[2:a]aresample=48000,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,volume={vol},"
          f"afade=t=in:st=0:d=0.05,afade=t=out:st={D - 1.2:.3f}:d=1.2[m];"
          f"[m][v1]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[md];"
          f"[v2][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS), "-i", str(h264), "-i", str(ad), "-ss", f"{ss:.2f}",
                    "-stream_loop", "-1", "-i", str(mus), "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", *G.CLEAN, "-t", f"{D:.3f}", str(dest)], check=True)
