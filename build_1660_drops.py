#!/usr/bin/env python3
"""
1660 Drops — «websites that keep you inspired to make music», концепт заново + новый визуал (ночь 22→23.11).
Реф @terslatnneg 7709775955878808863 = наш drops_inspire (кремовый фон, засечки, монитор, лавандовые стикеры).
ТЗ: «делаем концепт заново и уникалим визуал. по 200 шт ютуб/тт».

Новая подача — «плейлист в музыкальном плеере»:
  обложка = страница плейлиста: мозаика 2×2 (скрины сайтов этой карусели + плитка с пластинкой), заголовок, «part 2»,
            ряд кнопок плеера;
  слайд сайта = экран «сейчас играет»: «PLAYING FROM · PART 2», скрин сайта вместо обложки альбома, название сайта
            как трек, адрес как исполнитель, короткое описание, полоса прослушивания с временем, кнопки.
  Фон — градиент от цвета скрина (как у плееров) в тёмной или светлой теме; акцент — свой у каждой карусели.
Шрифты: Plus Jakarta Sans (заголовки/текст) + JetBrains Mono (метки, время). Ни кремового фона, ни засечек, ни монитора.

Сайты: drops (всегда, не первым) + 2 из 5 (cratedrop, radiooooo, samplette, Song Maker, Learning Music), описания —
правдивые, свои. Скрины — свежие 22.11 (capture_1660_sites.py), samplette — 20.11 (drops_1659).

Сборка на видеокарте (torch): фон, вписывание скринов, слои текста/иконок (рисуются PIL один раз и кэшируются),
JPEG — core.carousel_gpu.Slides.save (nvjpeg). Видео — кадры из torch сырыми rgb24 в ffmpeg → NVENC; полоса
прослушивания едет, время тикает. Каждое видео: одна распаковка → bad_frames + сверка с планом + отпечатки.
Уникальность: приёмка по слайдам (dHash 17×16 + зеркало, как check_uniq_allframes) — ни один слайд не ближе --thr бит
к слайдам принятых; повтор → новый набор.

  python build_1660_drops.py --test                      # 4 карусели + 3 видео → output/_work/1660/test
  python build_1660_drops.py --part car -n 200           # → output/1660_drops_TT_200 (sort_<слайд>_<n>_1660.jpg)
  python build_1660_drops.py --part yt -n 200 --plan     # план видео (ПК) → output/_work/1660/plan_yt.json
  python build_1660_drops.py --part yt -n 200            # сборка по плану, заявки Claims (ПК + ноутбук)
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.gpu_ffmpeg as G  # noqa: E402  — на ноутбуке переводит NVENC → Quick Sync (core/hw.py)
from core import hw  # noqa: E402
from core.carousel_gpu import Slides  # noqa: E402
from core.farm_node import HOST, Claims, local_dir  # noqa: E402
from core.safe_zones import check_box, text_rect  # noqa: E402

ID = "1660"
FPS = 30
WORK = ROOT / "output" / "_work" / "1660"
SH_NEW = ROOT / "downloads" / "night_1122" / "1660_shots"
SH_1659 = ROOT / "downloads" / "drops_1659" / "shots"
SH_INS = ROOT / "downloads" / "drops_inspire" / "shots"
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
F_SANS = ROOT / "fonts" / "ig_lookalike" / "PlusJakartaSans.ttf"
F_MONO = ROOT / "fonts" / "jetbrains" / "JetBrainsMono[wght].ttf"
DEV = torch.device(hw.device())
_LOCK = threading.Lock()
if DEV.type == "cuda":                     # общие правила ночи п.14: видеопамять одна на всех, ≤ ~1,1 ГБ на процесс
    torch.cuda.set_per_process_memory_fraction(0.14)
_DEC = threading.Semaphore(2)              # ≤ 2 распаковок на видеокарте одновременно (п.14)
VRAM_WAIT_MB = 5500


def vram_wait() -> None:
    """Перед тяжёлым шагом: вся видеопамять ПК > 5500 МБ — ждать (раз в 30 с), не запускать (п.14)."""
    if DEV.type != "cuda":
        return
    while True:
        try:
            mb = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                    capture_output=True, text=True, timeout=20).stdout.split()[0])
        except Exception:
            return
        if mb <= VRAM_WAIT_MB:
            return
        print(f"  видеопамять {mb} МБ > {VRAM_WAIT_MB} — жду 30 с", flush=True)
        time.sleep(30)


def free_gpu() -> None:
    if DEV.type == "cuda":
        torch.cuda.empty_cache()

# ---------------- тексты ----------------
SITES = {  # ключ: название (как трек), адрес (как исполнитель), описания (правдивые, свои; 2 варианта)
    "cratedrop": ("cratedrop", "cratedrop.app", [
        ["Virtual crate digging. Hit dig and it", "plays a random record from", "16 million on Discogs."],
        ["Digs up a random Discogs record", "and plays it right away.", "Filter by genre or go for the rare ones."]]),
    "radiooooo": ("radiooooo", "radiooooo.com", [
        ["A musical time machine.", "Pick a country and a decade", "and hear what was playing there."],
        ["Click any country, pick a decade,", "and listen to the music", "of that place and time."]]),
    "drops": ("drops", "drops.game", [
        ["Turn a song you made", "into a playable game. No code.", "Just send your friends the link."],
        ["Upload a track and it builds a game", "around its tempo and mood.", "Share it with one link."]]),
    "samplette": ("samplette", "samplette.io", [
        ["Hit shuffle and dig up", "a random track to sample.", "Filter by genre, tempo or key."],
        ["Shuffles random songs from YouTube", "for you to sample. Perfect", "when you need a fresh loop."]]),
    "songmaker": ("song maker", "musiclab.chromeexperiments.com", [
        ["Click notes on a grid to sketch", "a melody and a beat,", "then share it as a link."],
        ["A free note grid in your browser.", "Draw a melody, add drums,", "send the link."]]),
    "learningmusic": ("learning music", "learningmusic.ableton.com", [
        ["Free lessons from Ableton on beats,", "chords, basslines and melodies,", "right in your browser."],
        ["Learn how beats and chords work", "by playing with them.", "Free, no download."]]),
}
OTHERS = ["cratedrop", "radiooooo", "samplette", "songmaker", "learningmusic"]
COVER = [["websites that keep", "you inspired", "to make music"],
         ["websites that keep", "you inspired to", "make music"],
         ["sites that keep you", "inspired to", "make music"]]
COVER_SUB = ["part 2 · save for later", "part 2 · save this for later", "part 2 · for your next session"]
HDR1 = "PLAYING FROM · PART 2"
HDR2 = ["websites for music makers", "sites that keep you inspired", "save for later"]
ACCENTS = [(184, 242, 58), (255, 95, 162), (155, 123, 255), (255, 138, 61), (54, 214, 195), (255, 210, 63),
           (77, 168, 255), (255, 107, 107)]

# ---------------- скрины ----------------
ASPECT = 1.6                       # скрин как обложка: 16:10
RECTF = {  # рабочая область скрина (доли): drops 04 — витрина «Made on Drops» без синей полосы, 05 — ряд игр
    "drops_04": (0.0, 0.47, 1.0, 1.0), "drops_05": (0.0, 0.03, 1.0, 0.50),
    "learningmusic_02": (0.0, 0.0, 1.0, 1.0),
}


def libs() -> dict:
    """Скрины по сайтам: (файл, рабочая область x0,y0,x1,y1, наезд max) — только проверенные кадры."""
    def new(pat, zmax=1.3, rect=None):
        out = []
        for f in sorted(SH_NEW.glob(pat)):
            w, h = Image.open(f).size
            fr = RECTF.get(f.stem[:-3] + f.stem[-2:]) or RECTF.get(f.stem)
            r = (int(fr[0] * w), int(fr[1] * h), int(fr[2] * w), int(fr[3] * h)) if fr else (rect or (0, 0, w, h))
            out.append((str(f), r, zmax))
        return out
    good = json.loads((WORK / "shots_ok.json").read_text(encoding="utf-8")) if (WORK / "shots_ok.json").exists() else None
    L = {
        "cratedrop": new("cratedrop_*.png", 1.35),
        "drops": new("drops_*.png", 1.2),
        "radiooooo": new("radiooooo_c*.png", 1.25) + [(str(SH_INS / f"radiooooo_{k}.png"), (0, 0, 2240, 1400), 1.25)
                                                    for k in ("01", "02", "04")],
        "samplette": [(str(f), (60, 70, 2080, 1240), 1.15) for f in sorted(SH_1659.glob("samplette_*a.png"))],
        "songmaker": new("songmaker_*.png", 1.3),
        "learningmusic": new("learningmusic_*.png", 1.2),
    }
    if good is not None:                                   # отбор после просмотра листов (плохие — выкинуть)
        for k in L:
            if k in good:
                L[k] = [x for x in L[k] if Path(x[0]).stem in good[k]]
    return L


def rp(path: str) -> Path:
    """Путь из плана (абсолютный путь ПК) → на этой машине: на ноутбуке farm лежит в общей папке (ROOT)."""
    p = Path(path)
    if p.exists():
        return p
    parts = [x.lower() for x in p.parts]
    if "farm" in parts:
        return ROOT.joinpath(*p.parts[parts.index("farm") + 1:])
    return p


@lru_cache(maxsize=None)
def shot_cpu(path: str) -> np.ndarray:
    im = Image.open(rp(path)).convert("RGB")
    ORIG[path] = im.size
    if im.width > 1600:                                    # запас на наезд до 1.35 при ширине обложки ≤ 900
        im = im.resize((1600, round(im.height * 1600 / im.width)), Image.Resampling.LANCZOS)
    return np.asarray(im)


_SHOTS: dict = {}
ORIG: dict = {}


def crop_src(sh: dict, aspect: float) -> torch.Tensor:
    """Кусок скрина по плану (рабочая область и окно — в px исходного файла, скрин в памяти уменьшен)."""
    src = shot_gpu(sh["file"])
    k = src.shape[2] / ORIG[sh["file"]][0]
    x0, y0, x1, y1 = window(tuple(sh["rect"]), aspect, sh["z"], sh["fx"], sh["fy"])
    x0, y0, x1, y1 = (int(round(v * k)) for v in (x0, y0, x1, y1))
    return src[:, y0:y1, x0:x1].float()[None]


def shot_gpu(path: str) -> torch.Tensor:
    with _LOCK:
        t = _SHOTS.get(path)
    if t is None:
        a = shot_cpu(path)
        t = torch.from_numpy(a.copy()).permute(2, 0, 1).to(DEV)
        with _LOCK:
            _SHOTS[path] = t
    return t


@lru_cache(maxsize=None)
def shot_hue(path: str) -> float | None:
    """Главный цвет скрина (для фона, как у плееров): средний оттенок насыщенных пикселей, иначе None."""
    a = np.asarray(Image.open(rp(path)).convert("RGB").resize((96, 60), Image.Resampling.BOX), np.float32) / 255
    mx, mn = a.max(2), a.min(2)
    s = (mx - mn) / np.maximum(mx, 1e-6)
    m = (s > 0.35) & (mx > 0.3)
    if m.mean() < 0.04:
        return None
    hsv = np.array([colorsys.rgb_to_hsv(*p) for p in a[m]])
    ang = hsv[:, 0] * 2 * np.pi
    return float((math.atan2(np.sin(ang).mean(), np.cos(ang).mean()) / (2 * np.pi)) % 1.0)


def window(rect, aspect: float, z: float, fx: float, fy: float) -> tuple[int, int, int, int]:
    """Окно с пропорцией aspect внутри rect: наезд z ≥ 1, положение fx, fy ∈ [0, 1]."""
    x0, y0, x1, y1 = rect
    rw, rh = x1 - x0, y1 - y0
    if rw / rh > aspect:
        wh, ww = rh, rh * aspect
    else:
        ww, wh = rw, rw / aspect
    ww, wh = ww / z, wh / z
    ox, oy = x0 + (rw - ww) * fx, y0 + (rh - wh) * fy
    return int(ox), int(oy), int(ox + ww), int(oy + wh)


# ---------------- шрифты, текст, иконки (PIL один раз → кэш на видеокарте) ----------------
@lru_cache(maxsize=None)
def font(kind: str, px: int) -> ImageFont.FreeTypeFont:
    mono = kind.startswith("mono")
    f = ImageFont.truetype(str(F_MONO if mono else F_SANS), px)
    wght = {"xb": 800, "b": 700, "sb": 600, "md": 500, "rg": 400, "mono": 500, "monob": 700}[kind]
    try:
        f.set_variation_by_axes([wght])
    except Exception:
        pass
    return f


def text_w(s: str, kind: str, px: int, track: float = 0.0) -> float:
    f = font(kind, px)
    return f.getlength(s) + track * px * max(0, len(s) - 1)


@lru_cache(maxsize=4096)
def line_pil(s: str, kind: str, px: int, rgba: tuple, track: float = 0.0) -> Image.Image:
    f = font(kind, px)
    asc, desc = f.getmetrics()
    w = int(text_w(s, kind, px, track)) + 8
    im = Image.new("RGBA", (w, asc + desc + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if track:
        x = 4.0
        for c in s:
            d.text((x, 4), c, font=f, fill=rgba)
            x += f.getlength(c) + track * px
    else:
        d.text((4, 4), s, font=f, fill=rgba)
    return im


_LAYERS: dict = {}


def to_layer(im: Image.Image, key=None) -> torch.Tensor:
    """PIL RGBA → 4×h×w float на видеокарте (rgb 0..255, альфа 0..1); с key — кэш."""
    if key is not None:
        with _LOCK:
            t = _LAYERS.get(key)
        if t is not None:
            return t
    a = torch.from_numpy(np.asarray(im.convert("RGBA")).copy()).permute(2, 0, 1).to(DEV).float()
    a[3] /= 255.0
    a = a.half()                                           # кэш в half — вдвое меньше видеопамяти
    if key is not None:
        with _LOCK:
            _LAYERS[key] = a
    return a


def over(can: torch.Tensor, lay: torch.Tensor, x: int, y: int, op: float = 1.0) -> None:
    H, W = can.shape[1:]
    h, w = lay.shape[1:]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    sl = lay[:, y0 - y:y1 - y, x0 - x:x1 - x].float()
    a = sl[3:4] * op
    can[:, y0:y1, x0:x1] = can[:, y0:y1, x0:x1] * (1 - a) + sl[:3] * a


def put_text(can, boxes: list, s: str, kind: str, px: int, rgba: tuple, cx: int, top: int, track: float = 0.0,
             align: str = "c", x: int | None = None) -> tuple[int, int]:
    """Строка по центру cx (или от x слева / до x справа); top — верх строки. → (ширина, низ чернил)."""
    im = line_pil(s, kind, px, rgba, track)
    bb = im.getbbox() or (0, 0, im.width, im.height)
    if align == "c":
        lx = cx - (bb[0] + bb[2]) // 2
    elif align == "l":
        lx = x - bb[0]
    else:
        lx = x - bb[2]
    over(can, to_layer(im, ("t", s, kind, px, rgba, track)), lx, top)
    boxes.append((lx + bb[0], top + bb[1], lx + bb[2], top + bb[3]))
    return bb[2] - bb[0], top + bb[3]


def fit_px(lines: list[str], kind: str, px: int, maxw: int, track: float = 0.0, minpx: int = 20) -> int:
    while px > minpx and max(text_w(s, kind, px, track) for s in lines) > maxw:
        px -= 1
    return px


@lru_cache(maxsize=512)
def icon_pil(name: str, size: int, rgb: tuple, rgb2: tuple = (0, 0, 0)) -> Image.Image:
    """Простые иконки плеера, рисуются ×4 и уменьшаются (сглаживание)."""
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, c2 = rgb + (255,), rgb2 + (255,)
    lw = max(2, int(S * 0.085))

    def heart(dr, k, fill):
        r = S * 0.2 * k
        cx, cy = S * 0.5, S * 0.52
        dr.ellipse((cx - S * 0.18 * k - r, cy - S * 0.12 * k - r, cx - S * 0.18 * k + r, cy - S * 0.12 * k + r), fill=fill)
        dr.ellipse((cx + S * 0.18 * k - r, cy - S * 0.12 * k - r, cx + S * 0.18 * k + r, cy - S * 0.12 * k + r), fill=fill)
        dr.polygon([(cx - S * 0.365 * k, cy - S * 0.04 * k), (cx, cy + S * 0.36 * k), (cx + S * 0.365 * k, cy - S * 0.04 * k),
                    (cx, cy - S * 0.1 * k)], fill=fill)

    if name in ("play", "pause"):
        d.ellipse((0, 0, S - 1, S - 1), fill=c)
        if name == "play":
            d.polygon([(S * 0.39, S * 0.29), (S * 0.39, S * 0.71), (S * 0.73, S * 0.5)], fill=c2)
        else:
            d.rectangle((S * 0.35, S * 0.3, S * 0.44, S * 0.7), fill=c2)
            d.rectangle((S * 0.56, S * 0.3, S * 0.65, S * 0.7), fill=c2)
    elif name in ("prev", "next"):
        d.polygon([(S * 0.25, S * 0.2), (S * 0.25, S * 0.8), (S * 0.68, S * 0.5)], fill=c)
        d.rectangle((S * 0.7, S * 0.2, S * 0.8, S * 0.8), fill=c)
        if name == "prev":
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    elif name == "shuffle":
        d.line([(S * 0.12, S * 0.3), (S * 0.32, S * 0.3), (S * 0.62, S * 0.7), (S * 0.8, S * 0.7)], fill=c, width=lw, joint="curve")
        d.line([(S * 0.12, S * 0.7), (S * 0.32, S * 0.7), (S * 0.62, S * 0.3), (S * 0.8, S * 0.3)], fill=c, width=lw, joint="curve")
        for y in (0.3, 0.7):
            d.polygon([(S * 0.76, S * (y - 0.12)), (S * 0.92, S * y), (S * 0.76, S * (y + 0.12))], fill=c)
    elif name == "repeat":
        d.rounded_rectangle((S * 0.12, S * 0.28, S * 0.88, S * 0.74), radius=S * 0.16, outline=c, width=lw)
        d.rectangle((S * 0.5, S * 0.2, S * 0.62, S * 0.36), fill=(0, 0, 0, 0))
        d.polygon([(S * 0.46, S * 0.15), (S * 0.62, S * 0.28), (S * 0.46, S * 0.41)], fill=c)
    elif name in ("heart", "heart_o"):
        heart(d, 1.0, c)
        if name == "heart_o":
            m = Image.new("L", (S, S), 0)
            heart(ImageDraw.Draw(m), 0.72, 255)
            a = np.asarray(im).copy()
            a[..., 3] = np.where(np.asarray(m) > 0, 0, a[..., 3])
            im = Image.fromarray(a, "RGBA")
    elif name == "chevron":
        d.line([(S * 0.22, S * 0.36), (S * 0.5, S * 0.64), (S * 0.78, S * 0.36)], fill=c, width=lw, joint="curve")
    elif name == "dots":
        for x in (0.22, 0.5, 0.78):
            d.ellipse((S * x - S * 0.075, S * 0.425, S * x + S * 0.075, S * 0.575), fill=c)
    elif name == "down":
        d.ellipse((lw, lw, S - lw, S - lw), outline=c, width=lw)
        d.line([(S * 0.5, S * 0.27), (S * 0.5, S * 0.68)], fill=c, width=lw)
        d.polygon([(S * 0.32, S * 0.52), (S * 0.5, S * 0.72), (S * 0.68, S * 0.52)], fill=c)
    elif name == "plus":
        d.ellipse((lw, lw, S - lw, S - lw), outline=c, width=lw)
        d.line([(S * 0.5, S * 0.3), (S * 0.5, S * 0.7)], fill=c, width=lw)
        d.line([(S * 0.3, S * 0.5), (S * 0.7, S * 0.5)], fill=c, width=lw)
    elif name == "knob":
        d.ellipse((0, 0, S - 1, S - 1), fill=c)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def put_icon(can, name: str, size: int, rgb: tuple, cx: int, cy: int, rgb2: tuple = (0, 0, 0), op: float = 1.0) -> None:
    over(can, to_layer(icon_pil(name, size, rgb, rgb2), ("i", name, size, rgb, rgb2)), cx - size // 2, cy - size // 2, op)


@lru_cache(maxsize=64)
def rmask(w: int, h: int, r: int) -> Image.Image:
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def mask_t(w: int, h: int, r: int) -> torch.Tensor:
    key = ("m", w, h, r)
    with _LOCK:
        t = _LAYERS.get(key)
    if t is None:
        t = (torch.from_numpy(np.asarray(rmask(w, h, r)).copy()).to(DEV).float()[None] / 255.0).half()
        with _LOCK:
            _LAYERS[key] = t
    return t


def shadow_t(w: int, h: int, r: int, blur: int, op: float) -> torch.Tensor:
    key = ("s", w, h, r, blur, op)
    with _LOCK:
        t = _LAYERS.get(key)
    if t is None:
        from PIL import ImageFilter
        pad = blur * 3
        m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
        m.paste(rmask(w, h, r), (pad, pad))
        m = m.filter(ImageFilter.GaussianBlur(blur))
        a = torch.from_numpy(np.asarray(m).copy()).to(DEV).float()[None] / 255.0 * op
        t = torch.cat([torch.zeros((3,) + a.shape[1:], device=DEV), a]).half()
        with _LOCK:
            _LAYERS[key] = t
    return t


def art(can, sh: dict, x: int, y: int, w: int, h: int, r: int, light: bool) -> None:
    """Скрин сайта в окне w×h (наезд/сдвиг из плана), скруглённые углы и мягкая тень."""
    crop = crop_src(sh, w / h)
    try:
        img = F.interpolate(crop, size=(h, w), mode="bicubic", antialias=True, align_corners=False)[0]
    except RuntimeError:                                   # Arc (xpu) — этот шаг на процессоре
        img = F.interpolate(crop.cpu(), size=(h, w), mode="bicubic", antialias=True, align_corners=False)[0].to(DEV)
    img = img.clamp(0, 255)
    blur = 22 if not light else 26
    s = shadow_t(w, h, r, blur, 0.55 if not light else 0.22)
    over(can, s, x - blur * 3, y - blur * 3 + (18 if not light else 14))
    over(can, torch.cat([img, mask_t(w, h, r).float()]), x, y)


def tile(can, sh: dict | None, x: int, y: int, s: int, accent: tuple, light: bool) -> None:
    """Плитка мозаики: квадратный кусок скрина или пластинка на акцентном фоне."""
    if sh is not None:
        crop = crop_src(sh, 1.0)
        try:
            img = F.interpolate(crop, size=(s, s), mode="bicubic", antialias=True, align_corners=False)[0]
        except RuntimeError:
            img = F.interpolate(crop.cpu(), size=(s, s), mode="bicubic", antialias=True, align_corners=False)[0].to(DEV)
        can[:, y:y + s, x:x + s] = img.clamp(0, 255)
        return
    over(can, to_layer(vinyl_pil(s, accent), ("v", s, accent)), x, y)


@lru_cache(maxsize=64)
def disc_pil(s: int, accent: tuple) -> Image.Image:
    """Пластинка без фона (для «конверта»): чёрный диск с бороздками, наклейка цвета акцента, мягкая тень."""
    from PIL import ImageFilter
    S = s * 2
    pad = S // 10
    sh = Image.new("L", (S + 2 * pad, S + 2 * pad), 0)
    ImageDraw.Draw(sh).ellipse((pad, pad + S * 0.02, pad + S, pad + S * 1.02), fill=130)
    sh = sh.filter(ImageFilter.GaussianBlur(S // 40))
    im = Image.new("RGBA", sh.size, (0, 0, 0, 0))
    im.putalpha(sh)
    d = ImageDraw.Draw(im)
    cx, cy, R = pad + S / 2, pad + S / 2, S / 2
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=(16, 16, 18, 255))
    for k in range(1, 18):
        rr = R * (0.36 + 0.62 * k / 18)
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(38, 38, 42, 255), width=max(1, S // 400))
    d.arc((cx - R * 0.85, cy - R * 0.85, cx + R * 0.85, cy + R * 0.85), 300, 350, fill=(95, 95, 100, 255), width=S // 110)
    lab = R * 0.32
    d.ellipse((cx - lab, cy - lab, cx + lab, cy + lab), fill=accent + (255,))
    d.ellipse((cx - S * 0.012, cy - S * 0.012, cx + S * 0.012, cy + S * 0.012), fill=(16, 16, 18, 255))
    return im.resize((im.width // 2, im.height // 2), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def vinyl_pil(s: int, accent: tuple) -> Image.Image:
    S = s * 2
    bg = tuple(int(c * 0.82) for c in accent)
    im = Image.new("RGBA", (S, S), bg + (255,))
    d = ImageDraw.Draw(im)
    R = S * 0.43
    cx, cy = S * 0.5, S * 0.5
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=(18, 18, 20, 255))
    for k in range(1, 14):
        rr = R * (0.38 + 0.6 * k / 14)
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(40, 40, 44, 255), width=max(1, S // 300))
    lab = R * 0.33
    d.ellipse((cx - lab, cy - lab, cx + lab, cy + lab), fill=accent + (255,))
    d.ellipse((cx - S * 0.012, cy - S * 0.012, cx + S * 0.012, cy + S * 0.012), fill=(18, 18, 20, 255))
    d.arc((cx - R * 0.8, cy - R * 0.8, cx + R * 0.8, cy + R * 0.8), 200, 250, fill=(90, 90, 96, 255), width=S // 120)
    return im.resize((s, s), Image.Resampling.LANCZOS)


# ---------------- фон и цвета ----------------
_GRID: dict = {}


def grid(W: int, H: int):
    k = (W, H)
    if k not in _GRID:
        yy = torch.linspace(0, 1, H, device=DEV)[:, None].expand(H, W)
        xx = torch.linspace(0, 1, W, device=DEV)[None, :].expand(H, W)
        _GRID[k] = (xx, yy)
    return _GRID[k]


def hsv(h: float, s: float, v: float) -> tuple:
    return tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v))))


def theme(hue: float, light: bool, j: dict) -> dict:
    """Цвета слайда: фон (верх → низ + свечение), текст, вторичный текст."""
    if light:
        top = hsv(hue, 0.20 + 0.10 * j["s"], 0.96)
        bot = hsv(hue, 0.05, 0.985)
        glow = hsv(hue + 0.05, 0.35, 1.0)
        bs = 0.45 if j.get("lb") else 0.30                # светлая тема: пятна заметнее (v2)
        return dict(top=top, bot=bot, glow=glow, ga=0.22, fg=(20, 20, 22), fg2=(20, 20, 22, 160), track=(20, 20, 22, 46),
                    blob=lambda dh, vb=None: hsv(hue + dh, bs if vb is None else 0.45, 0.97 if vb is None else 0.86 + 0.12 * vb),
                    ba=0.75 if not j.get("lb") else 0.9)
    top = hsv(hue, 0.52 + 0.14 * j["s"], 0.40 + 0.08 * j["v"])
    bot = hsv(hue, 0.35, 0.075)
    glow = hsv(hue + 0.04, 0.6, 0.75)
    return dict(top=top, bot=bot, glow=glow, ga=0.20, fg=(246, 246, 246), fg2=(255, 255, 255, 178), track=(255, 255, 255, 64),
                    blob=lambda dh, vb=None: hsv(hue + dh, 0.62, 0.42 if vb is None else 0.40 + 0.25 * vb), ba=0.6)


def background(W: int, H: int, th: dict, j: dict) -> torch.Tensor:
    xx, yy = grid(W, H)
    s0, s1 = 0.0, 0.62 + 0.16 * j["g"]
    t = ((yy - s0) / (s1 - s0)).clamp(0, 1)
    t = t * t * (3 - 2 * t)
    top = torch.tensor(th["top"], device=DEV, dtype=torch.float32)[:, None, None]
    bot = torch.tensor(th["bot"], device=DEV, dtype=torch.float32)[:, None, None]
    img = top * (1 - t) + bot * t
    gx, gy, gr = j["gx"], j["gy"], 0.35 + 0.2 * j["gr"]
    d2 = ((xx - gx) * (W / H)) ** 2 + (yy - gy) ** 2
    glow = torch.tensor(th["glow"], device=DEV, dtype=torch.float32)[:, None, None]
    a = th["ga"] * torch.exp(-d2 / (gr * gr))
    img = img * (1 - a) + glow * a
    # «сетчатый» градиент: 2–3 мягких цветных пятна (как у обложек плееров) — у каждого слайда свои
    for blob in j.get("blobs", []):
        bx, by, br, dh, ba = blob[:5]
        c = torch.tensor(th["blob"](dh, blob[5] if len(blob) > 5 else None), device=DEV, dtype=torch.float32)[:, None, None]
        d2 = ((xx - bx) * (W / H)) ** 2 + (yy - by) ** 2
        a = ba * th["ba"] * torch.exp(-d2 / (br * br))
        img = img * (1 - a) + c * a
    return img


def accent_text(acc: tuple, light: bool) -> tuple:
    h, s, v = colorsys.rgb_to_hsv(*[c / 255 for c in acc])
    return hsv(h, max(s, 0.75), 0.52) if light else hsv(h, min(s, 0.75), 1.0)


# ---------------- раскладки ----------------
def lay(video: bool) -> dict:
    if not video:   # 3:4, текст x 180–900, y 86–1123
        return dict(W=1080, H=1440, hdr=98, hdr_px=(21, 28), ico=40, art=(768, 480), art_y=190, r=16,
                    arts=[(768, 480), (720, 450), (800, 450), (736, 460), (680, 480)], vin_dx=70, vin_peek=150,
                    title_px=72, url_px=31, desc_px=31, lead=1.32, gap=(24, 8, 20, 20), bar_h=6, time_px=21,
                    ctrl=(36, 62), ctrl_gap=110, bottom=1121,
                    mos=530, mos_y=146, ctitle_px=68, csub_px=28, cplay=78)
    return dict(W=1080, H=1920, hdr=226, hdr_px=(24, 32), ico=46, art=(880, 550), art_y=336, r=18,
                arts=[(880, 550), (840, 525), (900, 506), (860, 538), (800, 560)], vin_dx=70, vin_peek=150,
                title_px=86, url_px=36, desc_px=36, lead=1.36, gap=(40, 14, 30, 40), bar_h=7, time_px=24,
                ctrl=(42, 84), ctrl_gap=140, bottom=1530,
                mos=700, mos_y=290, ctitle_px=82, csub_px=32, cplay=100)


def site_slide(job: dict, k: int, video: bool, frame_bar=None) -> tuple[torch.Tensor, list, dict]:
    """Экран «сейчас играет». frame_bar=None — полоса из плана (карусель); для видео полоса рисуется отдельно."""
    L = lay(video)
    W, H = L["W"], L["H"]
    zx0, zy0, zx1, zy1 = text_rect(W, H)
    key = job["sites"][k]
    name, url, descs = SITES[key]
    sh = job["shots"][k]
    light = job["light"]
    hue = shot_hue(sh["file"])
    hue = (job["hue"] if hue is None else hue) + job["hj"][k]
    th = theme(hue, light, job["bgj"][k])
    can = background(W, H, th, job["bgj"][k])
    boxes: list = []
    fg, fg2 = th["fg"] + (255,), th["fg2"]
    acc = tuple(job["accent"])
    # шапка: ⌄  PLAYING FROM · PART 2 / подпись плейлиста  ⋯
    y = L["hdr"]
    _, b1 = put_text(can, boxes, HDR1, "mono", L["hdr_px"][0], fg2, W // 2, y, track=0.12)
    hdr2 = HDR2[job["hdr2"]]
    _, b2 = put_text(can, boxes, hdr2, "b", L["hdr_px"][1], fg, W // 2, b1 + 8)
    ic = L["ico"]
    put_icon(can, "chevron", ic, th["fg"], zx0 - 6 + ic // 2 - (0 if video else 20), (y + b2) // 2 + 4)
    put_icon(can, "dots", ic, th["fg"], zx1 + 6 - ic // 2 + (0 if video else 20), (y + b2) // 2 + 4)
    # обложка = скрин сайта
    aw, ah = L["arts"][job["asz"][k]]
    ax, ay = (W - aw) // 2, max(L["art_y"], b2 + 34)
    if job["vin"][k]:                                      # пластинка выглядывает из «конверта»-скрина
        dv = int(ah * 0.94)
        side = job.get("vside", [1, 1, 1])[k]              # пластинка справа (1) или слева (-1)
        ax -= L["vin_dx"] * side
        vx = ax + aw + L["vin_peek"] - dv if side > 0 else ax - L["vin_peek"]
        dl = to_layer(disc_pil(dv, acc), ("d", dv, acc))
        over(can, dl, vx - (dl.shape[2] - dv) // 2, ay + (ah - dv) // 2 - (dl.shape[1] - dv) // 2)
    art(can, sh, ax, ay, aw, ah, L["r"], light)
    # название, адрес, описание
    g = L["gap"]
    tpx = fit_px([name], "xb", int(L["title_px"] * job.get("tj", [1, 1, 1])[k]), zx1 - zx0 - 10)
    y = ay + ah + g[0]
    _, tb = put_text(can, boxes, name, "xb", tpx, fg, W // 2, y - int(tpx * 0.18))
    upx = fit_px([url], "sb", L["url_px"], zx1 - zx0 - 10)
    _, ub = put_text(can, boxes, url, "sb", upx, accent_text(acc, light) + (255,), W // 2, tb + g[1])
    lines = descs[job["desc"][k]]
    dpx = fit_px(lines, "md", int(L["desc_px"] * job.get("dj", [1, 1, 1])[k]), zx1 - zx0 - 20)
    y = ub + g[2]
    for s in lines:
        _, bb = put_text(can, boxes, s, "md", dpx, fg2, W // 2, y - int(dpx * 0.2))
        y += int(dpx * L["lead"])
    # полоса прослушивания + кнопки
    bar_y = y + g[3] - int(dpx * 0.1)
    ctrl_y = bar_y + L["bar_h"] + int(L["time_px"] * 1.5) + L["ctrl"][1] // 2 + 8
    if ctrl_y + L["ctrl"][1] // 2 > L["bottom"]:
        raise RuntimeError(f"раскладка не влезла: кнопки до {ctrl_y + L['ctrl'][1] // 2} > {L['bottom']}")
    meta = dict(bar_y=bar_y, x0=zx0, x1=zx1, th=th, total=job["dur"][k], t0=job["pos"][k])
    if frame_bar is None:
        draw_bar(can, boxes, meta, job["pos"][k], video)
    c = L["ctrl"]
    cg = L["ctrl_gap"]
    put_icon(can, "shuffle", c[0], (accent_text(acc, True) if light else acc) if job["shuf"] else th["fg"], W // 2 - 2 * cg, ctrl_y, op=1.0 if job["shuf"] else 0.8)
    put_icon(can, "prev", c[0], th["fg"], W // 2 - cg, ctrl_y)
    put_icon(can, "pause", c[1], th["fg"], W // 2, ctrl_y, rgb2=th["bot"] if not light else (250, 250, 250))
    put_icon(can, "next", c[0], th["fg"], W // 2 + cg, ctrl_y)
    put_icon(can, "repeat", c[0], th["fg"], W // 2 + 2 * cg, ctrl_y, op=0.8)
    meta["ctrl_y"] = ctrl_y
    return can, boxes, meta


def mmss(t: float, neg: bool = False) -> str:
    t = max(0, int(t))
    return f"{'-' if neg else ''}{t // 60}:{t % 60:02d}"


def draw_bar(can, boxes, meta: dict, t: float, video: bool) -> None:
    L = lay(video)
    th = meta["th"]
    x0, x1, y = meta["x0"], meta["x1"], meta["bar_y"]
    bh = L["bar_h"]
    trk = th["track"]
    fgc = torch.tensor(th["fg"], device=DEV, dtype=torch.float32)[:, None, None]
    tc = torch.tensor(trk[:3], device=DEV, dtype=torch.float32)[:, None, None]
    a = trk[3] / 255
    can[:, y:y + bh, x0:x1] = can[:, y:y + bh, x0:x1] * (1 - a) + tc * a
    fx = x0 + int((x1 - x0) * min(1.0, t / meta["total"]))
    if fx > x0:
        can[:, y:y + bh, x0:fx] = fgc
    put_icon(can, "knob", bh * 3, th["fg"], fx, y + bh // 2)
    tp = L["time_px"]
    put_text(can, boxes, mmss(t), "mono", tp, th["fg2"], 0, y + bh + 8, align="l", x=x0)
    put_text(can, boxes, mmss(meta["total"] - t, True), "mono", tp, th["fg2"], 0, y + bh + 8, align="r", x=x1)


def cover_slide(job: dict, video: bool) -> tuple[torch.Tensor, list]:
    L = lay(video)
    W, H = L["W"], L["H"]
    zx0, zy0, zx1, zy1 = text_rect(W, H)
    light = job["light"]
    th = theme(job["hue"], light, job["bgj"][3])
    can = background(W, H, th, job["bgj"][3])
    boxes: list = []
    fg, fg2 = th["fg"] + (255,), th["fg2"]
    acc = tuple(job["accent"])
    y = L["hdr"]
    _, b1 = put_text(can, boxes, "PLAYLIST", "mono", L["hdr_px"][0], fg2, W // 2, y, track=0.2)
    m = L["mos"] - (job["msz"] * (40 if not video else 60))
    half = m // 2
    mos = torch.zeros((3, m, m), device=DEV)
    for t_i, sh in enumerate(job["mosaic"]):
        tile(mos, sh, (t_i % 2) * half, (t_i // 2) * half, half, acc, light)
    blur = 26
    lines = COVER[job["ctitle"]]
    px = fit_px(lines, "xb", L["ctitle_px"], zx1 - zx0 - 10)
    spx = L["csub_px"]

    def put_mosaic(top):
        mx = (W - m) // 2
        over(can, shadow_t(m, m, L["r"], blur, 0.55 if not light else 0.22), mx - blur * 3, top - blur * 3 + 18)
        over(can, torch.cat([mos, mask_t(m, m, L["r"]).float()]), mx, top)
        return top + m

    def put_title(y):
        for s in lines:
            put_text(can, boxes, s, "xb", px, fg, W // 2, y - int(px * 0.2))
            y += int(px * 1.06)
        _, sb = put_text(can, boxes, COVER_SUB[job["csub"]], "md", spx, fg2, W // 2, y + (6 if not video else 12))
        return sb

    if not job["tfirst"]:                                  # мозаика 2×2 → заголовок → кнопки
        mb = put_mosaic(max(L["mos_y"], b1 + 30))
        sb = put_title(mb + (34 if not video else 46))
    else:                                                  # заголовок → мозаика → кнопки
        tb = put_title(b1 + (26 if not video else 40))
        sb = put_mosaic(tb + (34 if not video else 50))
    # ряд кнопок: ♡ ⤓  ▶  ⤨ ⋯
    cp = L["cplay"]
    cy = sb + (24 if not job["tfirst"] else 40) + cp // 2
    if cy + cp // 2 > L["bottom"]:
        raise RuntimeError(f"обложка не влезла: {cy + cp // 2}")
    cg = L["ctrl_gap"]
    ic = L["ctrl"][0] + 4
    put_icon(can, "heart_o" if not job["liked"] else "heart", ic, th["fg"] if not job["liked"] else (accent_text(acc, True) if light else acc), W // 2 - 2 * cg, cy)
    put_icon(can, "down", ic, th["fg"], W // 2 - cg, cy, op=0.85)
    put_icon(can, "play", cp, acc, W // 2, cy, rgb2=(16, 16, 18))
    put_icon(can, "shuffle", ic, accent_text(acc, True) if light else acc, W // 2 + cg, cy)
    put_icon(can, "dots", ic, th["fg"], W // 2 + 2 * cg, cy, op=0.85)
    return can, boxes


# ---------------- план ----------------
def fx_max(f: str) -> float:
    """Насколько окно может уйти вправо: у страниц с крупным текстом слева (Drops 01–03, Learning Music) — почти нет."""
    st = Path(f).stem
    if st.startswith("learningmusic"):
        return 0.2
    if st.startswith("drops_") and st[-2:] in ("01", "02", "03"):
        return 0.1
    if st.startswith("samplette"):
        return 0.5
    return 1.0


def new_job(i: int, L: dict, rng: random.Random, video: bool) -> dict:
    others = rng.sample(OTHERS, 2)
    pos = rng.choice((1, 2))                               # drops — 2-й или 3-й сайт (слайд 3 или 4), не первый
    sites = others[:pos] + ["drops"] + others[pos:]
    shots = []
    for key in sites:
        f, rect, zmax = rng.choice(L[key])
        fx = rng.uniform(0.0, fx_max(f))                   # крупный текст слева на скрине не режем
        shots.append(dict(file=f, rect=rect, z=rng.uniform(1.0, zmax), fx=fx, fy=rng.uniform(0.0, 0.7)))
    mosaic = []
    for key in sites:                                      # плитки мозаики — другие куски тех же сайтов
        f, rect, zmax = rng.choice(L[key])
        mosaic.append(dict(file=f, rect=rect, z=rng.uniform(1.25, 1.9), fx=rng.uniform(0.0, fx_max(f)),
                           fy=rng.uniform(0.0, 0.8)))
    mosaic.append(None)
    rng.shuffle(mosaic)
    acc = rng.choice(ACCENTS)
    hue = colorsys.rgb_to_hsv(*[c / 255 for c in acc])[0]
    j = lambda: dict(s=rng.random(), v=rng.random(), g=rng.random(), gx=rng.uniform(0.1, 0.9), gy=rng.uniform(0.0, 0.3),
                     gr=rng.random(), blobs=[(rng.uniform(-0.1, 1.1), rng.uniform(-0.05, 1.05), rng.uniform(0.18, 0.42),
                                              rng.uniform(-0.12, 0.12), rng.uniform(0.6, 1.0), rng.uniform(-1, 1))
                                             for _ in range(rng.randint(2, 4))], lb=True)
    dur = [rng.randint(28, 52) for _ in sites]
    return dict(i=i, seed=rng.randrange(10 ** 9), sites=sites, shots=shots, mosaic=mosaic, accent=list(acc), hue=hue,
                light=(i % 2 == 0) if os.environ.get("LIGHT_ALT") else rng.random() < 0.4, hj=[rng.uniform(-0.03, 0.03) for _ in sites], bgj=[j() for _ in range(4)],
                desc=[rng.randrange(2) for _ in sites], hdr2=rng.randrange(len(HDR2)), ctitle=rng.choice((0, 0, 1, 2)),
                csub=rng.randrange(len(COVER_SUB)), liked=rng.random() < 0.5, shuf=rng.random() < 0.5,
                dur=dur, pos=[rng.uniform(3, d * 0.55) for d in dur], asz=[rng.randrange(5) for _ in sites],
                vin=[rng.random() < 0.35 for _ in sites], msz=rng.randrange(3), tfirst=rng.random() < 0.5,
                vside=[rng.choice((1, -1)) for _ in sites], tj=[rng.uniform(0.86, 1.06) for _ in sites],
                dj=[rng.uniform(0.92, 1.04) for _ in sites])


def render_slides(job: dict, video: bool) -> list[tuple[torch.Tensor, list]]:
    out = [cover_slide(job, video)]
    for k in range(3):
        can, boxes, _ = site_slide(job, k, video)
        out.append((can, boxes))
    return out


def check_boxes(job, slides, W, H) -> None:
    for k, (_c, boxes) in enumerate(slides, 1):
        for b in boxes:
            if bad := check_box(W, H, b):
                raise RuntimeError(f"{job['i']} слайд {k}: текст вне безопасной зоны {b} — {bad}")


def jpeg_bytes(can: torch.Tensor, seed: int, quality: int = 93, grain: float = 2.2) -> bytes:
    """Как Slides.save (зерно + nvjpeg), но байты — чтобы отпечаток считался по готовому файлу."""
    import torchvision
    t = can
    if grain:
        g = torch.Generator(device=DEV).manual_seed(seed)
        t = t + torch.randn((1,) + t.shape[1:], device=DEV, generator=g) * grain
    u8 = t.clamp(0, 255).round().to(torch.uint8)
    if DEV.type != "cuda":
        u8 = u8.cpu()
    data = torchvision.io.encode_jpeg(u8, quality=quality)
    return data.cpu().numpy().tobytes() if isinstance(data, torch.Tensor) else bytes(data)


def file_hash(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Отпечаток готового JPEG — тем же путём, что qa.py: PIL L → BOX 17×16 → dHash + зеркальный."""
    import io
    a = np.asarray(Image.open(io.BytesIO(data)).convert("L").resize((17, 16), Image.Resampling.BOX), np.int16)
    return (a[:, 1:] > a[:, :-1]).reshape(-1), (a[:, ::-1][:, 1:] > a[:, ::-1][:, :-1]).reshape(-1)


def slide_hash(can: torch.Tensor, strip: tuple | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Как check_uniq_allframes: (полоса) → 17×16 серых (area) → dHash 256 бит + зеркальный."""
    g = (can[0] * 0.299 + can[1] * 0.587 + can[2] * 0.114)
    if strip:
        g = g[strip[0]:strip[1]]
    a = F.adaptive_avg_pool2d(g[None, None], (16, 17))[0, 0].round().cpu().numpy().astype(np.int16)
    h = (a[:, 1:] > a[:, :-1]).reshape(-1)
    m = (a[:, ::-1][:, 1:] > a[:, ::-1][:, :-1]).reshape(-1)
    return h, m


STRIPS = {False: [None], True: [(450, 930), (300, 1460)]}
DELTA = 1.0                                # бит «устойчив», если соседние клетки различаются ≥ 1 уровня яркости
ROBUST = False                             # True — приёмка только по устойчивым битам (слишком строго: 22.11 план не шёл)


def slide_hash_y(can: torch.Tensor, strip: tuple) -> tuple[np.ndarray, np.ndarray]:
    """Видео: как check_uniq_allframes — яркость Y (BT.709, ТВ-диапазон), полоса → 17×16 (среднее) → целые → dHash."""
    g = (16 + (can[0] * 0.2126 + can[1] * 0.7152 + can[2] * 0.0722) * (219 / 255)).clamp(0, 255).round()
    a = F.adaptive_avg_pool2d(g[strip[0]:strip[1]][None, None], (16, 17))[0, 0].round().cpu().numpy().astype(np.int16)
    return (a[:, 1:] > a[:, :-1]).reshape(-1), (a[:, ::-1][:, 1:] > a[:, ::-1][:, :-1]).reshape(-1)


def slide_hash_v(can: torch.Tensor, strip: tuple) -> tuple:
    """Видео: отпечаток как у check_uniq_allframes по яркости Y (BT.709 — так кодирует наш NVENC-путь), полоса →
    17×16 → dHash; плюс маска устойчивых бит (|разница соседних клеток| ≥ DELTA): кодек и округление переворачивают
    только неустойчивые. Расстояние при приёмке — только по битам, устойчивым у обоих (оценка снизу)."""
    g = (can[0] * 0.2126 + can[1] * 0.7152 + can[2] * 0.0722).clamp(0, 255).round()
    g = g[strip[0]:strip[1]]
    a = F.adaptive_avg_pool2d(g[None, None], (16, 17))[0, 0].cpu().numpy().astype(np.float64)
    d = a[:, 1:] - a[:, :-1]
    ar = a[:, ::-1]
    dm = ar[:, 1:] - ar[:, :-1]
    return ((d > 0).reshape(-1), (dm > 0).reshape(-1), (np.abs(d) >= DELTA).reshape(-1),
            (np.abs(dm) >= DELTA).reshape(-1))


def plan(n: int, video: bool, seed: int, thr: int, start: int = 1, test: bool = False, on_accept=None) -> list[dict]:
    """Приёмка по слайдам: ни один слайд (весь кадр / полосы проверки видео) не ближе thr бит к принятым."""
    Lb = libs()
    rng = random.Random(seed)
    W, H = (1080, 1920) if video else (1080, 1440)
    bank = {s: [] for s in range(len(STRIPS[video]))}
    jobs, rej, fail = [], 0, 0
    t0 = time.time()
    i = start
    vram_wait()
    while len(jobs) < n:
        if (len(jobs) + rej + fail) % 10 == 0:
            free_gpu()
        job = new_job(i, Lb, rng, video)
        try:
            sl = render_slides(job, video)
            check_boxes(job, sl, W, H)
        except RuntimeError as e:
            fail += 1
            if fail < 5:
                print("  сбой:", e, flush=True)
            if fail > 40 + len(jobs):
                raise SystemExit(f"раскладка не влезает: {e}")
            continue
        hs_all = []
        near = False
        jp = None
        if not video and on_accept is not None:            # карусель: отпечатки готовых JPEG
            jp = [jpeg_bytes(c, job["seed"] + k) for k, (c, _) in enumerate(sl, 1)]
        for si, strip in enumerate(STRIPS[video]):
            if video and ROBUST:                           # видео: устойчивые биты, расстояние — оценка снизу
                hv = [slide_hash_v(c, strip) for c, _ in sl]
                hs_all.append(hv)
                if bank[si]:
                    Q = torch.tensor(np.stack([b[0] for b in bank[si]]), device=DEV, dtype=torch.float32)
                    S_ = torch.tensor(np.stack([b[1] for b in bank[si]]), device=DEV, dtype=torch.float32)
                    q = torch.tensor(np.stack([(h.astype(np.float32) * 2 - 1) * st for h, _, st, _ in hv]), device=DEV)
                    sq = torch.tensor(np.stack([st.astype(np.float32) for _, _, st, _ in hv]), device=DEV)
                    d = (sq @ S_.T - q @ Q.T) / 2
                    if bool((d <= thr).any()):
                        near = True
                        break
                continue
            if jp is not None:
                hs = [file_hash(b) for b in jp]
            elif video:
                hs = [slide_hash_y(c, strip) for c, _ in sl]
            else:
                hs = [slide_hash(c, strip) for c, _ in sl]
            hs_all.append(hs)
            if bank[si]:
                B = torch.tensor(np.stack(bank[si]), device=DEV, dtype=torch.float32)
                # и прямой, и зеркальный отпечаток кандидата: на ровном фоне (равные клетки) h и m не зеркальны
                q = torch.tensor(np.stack([h for h, _ in hs] + [m for _, m in hs]).astype(np.float32) * 2 - 1, device=DEV)
                d = (256 - q @ B.T) / 2
                if bool((d <= thr).any()):
                    near = True
                    break
        if near:
            rej += 1
            continue
        for si, hs in enumerate(hs_all):
            if video and ROBUST:
                for h, m, sh_, sm_ in hs:
                    bank[si] += [((h.astype(np.float32) * 2 - 1) * sh_, sh_.astype(np.float32)),
                                 ((m.astype(np.float32) * 2 - 1) * sm_, sm_.astype(np.float32))]
                continue
            for h, m in hs:
                bank[si] += [h.astype(np.float32) * 2 - 1, m.astype(np.float32) * 2 - 1]
        if on_accept is not None:                          # карусель — сразу в JPEG, слайды в видеопамяти не копим
            on_accept(job, jp if jp is not None else sl)
            job["_slides"] = None
        else:
            job["_slides"] = sl if test else None
        del sl
        jobs.append(job)
        i += 1
        if len(jobs) % 25 == 0:
            vram_wait()
        if len(jobs) % 25 == 0:
            print(f"  план {len(jobs)}/{n}, заменено похожих {rej}, {time.time() - t0:.0f} с", flush=True)
    print(f"план готов: {len(jobs)}, заменено похожих {rej}, сбоев раскладки {fail}, {time.time() - t0:.0f} с", flush=True)
    return jobs


# ---------------- карусели ----------------
def save_carousel(job: dict, S: Slides, dest_dir: Path, n: int, test: bool, slides=None) -> list[Path]:
    out = []
    for k, (can, _) in enumerate(slides if slides is not None else job["_slides"], 1):
        d = dest_dir / (f"car{n}_{k}.jpg" if test else f"sort_{k}_{n}_{ID}.jpg")
        S.save(can, d, quality=93, grain=2.2, seed=job["seed"] + k)
        out.append(d)
    return out


# ---------------- видео ----------------
TRACKS = {  # Pixabay без Content ID: (bpm, фаза доли, с какой секунды громко)
    "funk_503900.mp3": (108.0, 0.50, 2),
    "funk_614901.mp3": (110.0, 0.23, 1),
    "funk_527077.mp3": (115.0, 0.47, 6),
    "house_614889.mp3": (120.0, 0.21, 17),
    "house_618587.mp3": (122.0, 0.20, 16),
}


def music_pick(rng: random.Random) -> dict:
    name = rng.choice(sorted(TRACKS))
    bpm, ph, loud = TRACKS[name]
    beat = 60.0 / bpm
    k0 = math.ceil((loud - ph) / beat)
    k = k0 + 4 * rng.randrange(0, 8)                       # начало — на долю, в громкой части, шаг 4 доли
    return dict(track=name, start=round(ph + k * beat, 4), beat=beat)


def timing(mus: dict) -> tuple[list[int], int]:
    """Кадры смен: обложка 3 доли, сайты по 4 доли; конец ≤ 8 с."""
    b = mus["beat"]
    cuts = [0, 3 * b, 7 * b, 11 * b]
    end = min(15 * b, 8.0)
    return [round(c * FPS) for c in cuts], round(end * FPS)


def music_wav(mus: dict, dur: float) -> Path:
    d = local_dir(WORK / "music")
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{Path(mus['track']).stem}_{mus['start']:.3f}_{dur:.3f}.wav"
    if not out.exists():
        tmp = out.with_name(f"{out.stem}.{os.getpid()}_{threading.get_ident()}.part.wav")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{mus['start']:.4f}", "-i", str(MUSIC / mus["track"]),
                        "-t", f"{dur:.3f}", "-af", f"afade=t=in:st=0:d=0.03,afade=t=out:st={dur - 0.3:.3f}:d=0.3,"
                        "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2", str(tmp)], check=True)
        try:
            tmp.replace(out)
        except OSError:                                    # тот же звук готовит соседний поток/машина
            tmp.unlink(missing_ok=True)
            if not out.exists():
                raise
    return out


def video_frames(job: dict):
    """Генератор кадров (uint8 H×W×3 на видеокарте) + маленькие копии плана для сверки."""
    cuts, end = timing(job["music"])
    bounds = cuts + [end]
    cov, _ = cover_slide(job, True)
    cov8 = cov.clamp(0, 255).round().to(torch.uint8).permute(1, 2, 0).contiguous()
    for _ in range(bounds[1] - bounds[0]):
        yield cov8
    for k in range(3):
        base, _, meta = site_slide(job, k, True, frame_bar=True)
        y0, y1 = meta["bar_y"] - 20, meta["bar_y"] + 70
        band0 = base[:, y0:y1].clone()
        mb = dict(meta, bar_y=meta["bar_y"] - y0)          # полоса рисуется в узкой ленте (координаты ленты)
        b8 = base.clamp(0, 255).round().to(torch.uint8).permute(1, 2, 0).contiguous()
        last_key = None
        nfr = bounds[k + 2] - bounds[k + 1]
        for f in range(nfr):
            t = meta["t0"] + f / FPS
            fx = int((meta["x1"] - meta["x0"]) * min(1.0, t / meta["total"]))
            key = (fx, int(t))
            if key != last_key:
                band = band0.clone()
                draw_bar(band, [], mb, t, True)
                b8[y0:y1] = band.clamp(0, 255).round().to(torch.uint8).permute(1, 2, 0)
                last_key = key
            yield b8


def small(fr8: torch.Tensor) -> torch.Tensor:
    t = fr8.permute(2, 0, 1)[None].float()
    return F.interpolate(t, size=(96, 54), mode="area")[0].permute(1, 2, 0)


_M709 = None


def yuv420(fr8: torch.Tensor) -> torch.Tensor:
    """RGB (H×W×3 uint8, видеокарта) → yuv420p BT.709 (ТВ-диапазон) одним куском байт — ffmpeg не переводит цвет."""
    global _M709
    if _M709 is None:
        _M709 = torch.tensor([[0.2126, 0.7152, 0.0722], [-0.1146, -0.3854, 0.5], [0.5, -0.4542, -0.0458]],
                             device=DEV, dtype=torch.float32)
    f = fr8.float()
    yuv = f @ _M709.T
    Y = (16 + yuv[..., 0] * (219 / 255)).round().clamp(0, 255).to(torch.uint8)
    c = yuv[..., 1:].permute(2, 0, 1)[None]
    c = F.avg_pool2d(c, 2)[0]
    UV = (128 + c * (224 / 255)).round().clamp(0, 255).to(torch.uint8)
    return torch.cat([Y.reshape(-1), UV[0].reshape(-1), UV[1].reshape(-1)])


def encode_video(job: dict, dest: Path, strip=(300, 1460)) -> dict:
    """Кадры → ffmpeg (rgb24 по трубе) → NVENC; потом одна распаковка: bad_frames + сверка с планом + отпечатки."""
    cuts, end = timing(job["music"])
    wav = music_wav(job["music"], end / FPS)
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "yuv420p", "-video_size", "1080x1920",
           "-framerate", str(FPS), "-i", "-", "-i", str(wav), "-map", "0:v", "-map", "1:a", *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
           "-frames:v", str(end), "-t", f"{end / FPS:.3f}", *G.CLEAN, str(part)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    plan_small = []
    n = 0
    for fr in video_frames(job):
        plan_small.append(small(fr))
        p.stdin.write(memoryview(yuv420(fr).cpu().numpy()))
        n += 1
    p.stdin.close()
    err = p.stderr.read().decode("utf-8", "replace")
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg: {err[-400:]}")
    # одна распаковка готового: 54×96 rgb (брак + сверка) и полоса 17×16 серых (отпечатки)
    # распаковка видеокартой с уменьшением в самом распаковщике (cuvid -resize 270×480) — процессору только мелочь
    q = 4
    try:
        inp = G.gpu_input(part, resize=(1080 // q, 1920 // q))
    except Exception:
        inp = ["-i", str(part)]
    with _DEC:
        rr = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *inp, "-filter_complex",
                             f"[0:v]split=2[a][b];[a]scale=54:96:flags=area:in_color_matrix=bt709:in_range=tv,format=rgb24[r];"
                             f"[b]crop=iw:{(strip[1] - strip[0]) // q}:0:{strip[0] // q},scale=17:16:flags=area,format=gray[h]",
                             "-map", "[r]", "-f", "rawvideo", str(part.with_suffix(".r")),
                             "-map", "[h]", "-f", "rawvideo", str(part.with_suffix(".h"))], capture_output=True)
    r = np.fromfile(part.with_suffix(".r"), np.uint8).reshape(-1, 96, 54, 3)
    hh = np.fromfile(part.with_suffix(".h"), np.uint8).reshape(-1, 16, 17).astype(np.int16)
    part.with_suffix(".r").unlink(missing_ok=True)
    part.with_suffix(".h").unlink(missing_ok=True)
    if rr.returncode != 0 or len(r) != n:
        raise RuntimeError(f"распаковка: кадров {len(r)} из {n}")
    bad = G.bad_frames_arr(r)
    ps = torch.stack(plan_small).round().clamp(0, 255).cpu().numpy().astype(np.int16)
    diff = np.abs(r.astype(np.int16) - ps).mean(axis=(1, 2, 3))
    # каждый кадр — свой кадр плана (а не соседний слайд): ближе к своему, чем к кадрам ±2
    wrong = [i for i in range(n) if diff[i] > 6.0]
    for i in range(n):
        for dj in (-2, -1, 1, 2):
            j = i + dj
            if 0 <= j < n and np.abs(ps[j] - ps[i]).mean() > 3 and np.abs(r[i].astype(np.int16) - ps[j]).mean() < diff[i]:
                wrong.append(i)
                break
    if bad or wrong:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров: bad {bad[:6]}, не по плану {sorted(set(wrong))[:6]} (макс. откл. {diff.max():.1f})")
    part.replace(dest)
    h = (hh[:, :, 1:] > hh[:, :, :-1]).reshape(len(hh), -1)
    return dict(file=dest.name, frames=n, maxdiff=float(diff.max()), hashes=h.astype(np.uint8))


def progress(name: str, stage: str, done: int, total: int) -> None:
    d = ROOT / "output" / "_work" / "_qa_progress"
    d.mkdir(parents=True, exist_ok=True)
    pid = f"{HOST}-{os.getpid()}" if HOST.lower() != os.environ.get("COMPUTERNAME", "").lower() else str(os.getpid())
    try:
        (d / f"{pid}.json").write_text(json.dumps(dict(name=name, stage=stage, done=done, total=total, host=HOST),
                                                 ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def strip_meta(dirp: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "strip_jpeg_meta.py"), str(dirp)], check=False)


def jsonable(job: dict) -> dict:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["car", "yt"], default="car")
    ap.add_argument("-n", type=int, default=200)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--plan", action="store_true", help="только план видео (ПК), сборка — отдельным запуском")
    ap.add_argument("--seed", type=int, default=16600)
    ap.add_argument("--thr", type=int, default=40)
    ap.add_argument("--jobs", type=int, default=3, help="видео: одновременных сборок на машине")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        td = WORK / "test"
        td.mkdir(parents=True, exist_ok=True)
        jobs = plan(4, False, a.seed + 99, a.thr, test=True)
        S = Slides(1080, 1440)
        for n, job in enumerate(jobs, 1):
            save_carousel(job, S, td, n, True)
            print("  карусель", n, job["sites"], "light" if job["light"] else "dark", flush=True)
        vj = plan(3, True, a.seed + 199, a.thr, test=True)
        r = random.Random(a.seed + 299)
        for n, job in enumerate(vj, 1):
            job["music"] = music_pick(r)
            for k, (can, _) in enumerate(job["_slides"], 1):       # кадры видео — тоже в лист (с полосой плана)
                S9 = Slides(1080, 1920)
                S9.save(can, td / f"vid{n}_{k}.jpg", quality=90)
            t0 = time.time()
            res = encode_video(job, td / f"drops_yt_{n:04d}_{ID}.mp4")
            print(f"  видео {n}: {res['frames']} кадров, откл. {res['maxdiff']:.1f}, {time.time() - t0:.1f} с, "
                  f"{job['music']['track']} @{job['music']['start']}", flush=True)
        return 0

    if a.part == "car":
        out = ROOT / "output" / f"{ID}_drops_TT_{a.n}"
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        def put(job, jp):
            for k, b in enumerate(jp, 1):
                d = out / f"sort_{k}_{job['i']}_{ID}.jpg"
                tmp = d.with_name(d.stem + ".part.jpg")
                tmp.write_bytes(b)
                tmp.replace(d)
        jobs = plan(a.n, False, a.seed, a.thr, on_accept=put)
        (WORK / "manifest_car.json").write_text(json.dumps([jsonable(j) for j in jobs], ensure_ascii=False), encoding="utf-8")
        strip_meta(out)
        print(f"готово карусели: {len(jobs)} → {out} за {time.time() - t0:.0f} с", flush=True)
        return 0

    # ---- видео: план на ПК, сборка по заявкам (ПК + ноутбук) ----
    planf = WORK / f"plan_yt_{a.n}.json"
    out = ROOT / "output" / f"{ID}_drops_YT_{a.n}"
    if a.plan or not planf.exists():
        jobs = plan(a.n, True, a.seed + 7919, a.thr)
        r = random.Random(a.seed + 31)
        for j in jobs:
            j["music"] = music_pick(r)
        tmp = planf.with_suffix(".part.json")
        tmp.write_text(json.dumps([jsonable(j) for j in jobs], ensure_ascii=False), encoding="utf-8")
        tmp.replace(planf)
        uniq = {(j["music"]["track"], j["music"]["start"]): j["music"] for j in jobs}
        with ThreadPoolExecutor(6) as ex:                  # звук — заранее (каждый вариант один раз)
            list(ex.map(lambda m: music_wav(m, timing(m)[1] / FPS), uniq.values()))
        print("план видео →", planf, flush=True)
        if a.plan:
            return 0
    jobs = json.loads(planf.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    claims = Claims(WORK / "claims" / f"yt_{a.n}")
    hashd = WORK / "frame_hashes"
    hashd.mkdir(parents=True, exist_ok=True)
    done_n, fails = 0, 0
    t0 = time.time()
    lock = threading.Lock()

    def one(job: dict) -> None:
        nonlocal done_n, fails
        key = f"{job['i']:04d}"
        dest = out / f"drops_yt_{key}_{ID}.mp4"
        if dest.exists() or claims.is_done(key) or not claims.take(key):
            return
        try:
            for attempt in range(3):
                try:
                    vram_wait()
                    res = encode_video(job, dest)
                    free_gpu()
                    np.save(hashd / f"{key}.npy", res["hashes"])
                    claims.done(key)
                    with lock:
                        done_n += 1
                        if done_n % 10 == 0:
                            el = time.time() - t0
                            print(f"  [{HOST}] готово {done_n}, {done_n / el * 60:.1f}/мин", flush=True)
                            progress(f"1660 drops YT [{HOST}]", "сборка видео", done_n, len(jobs))
                    return
                except RuntimeError as e:
                    print(f"  {key}: {e} (попытка {attempt + 1})", flush=True)
            with lock:
                fails += 1
            claims.drop(key)
        except BaseException:
            claims.drop(key)
            raise

    progress(f"1660 drops YT [{HOST}]", "сборка видео", 0, len(jobs))
    order = jobs[:]
    if HOST.lower().startswith("ttshop") or os.environ.get("FARM_REMOTE") == "1":
        order = order[::-1]                                # ноутбук — с конца, ПК — с начала
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(one, order))
    total = len(list(out.glob(f"drops_yt_*_{ID}.mp4")))
    progress(f"1660 drops YT [{HOST}]", "готово", done_n, len(jobs))
    print(f"[{HOST}] собрано этой машиной {done_n}, сбоев {fails}; всего в папке {total} из {len(jobs)} "
          f"за {time.time() - t0:.0f} с", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
