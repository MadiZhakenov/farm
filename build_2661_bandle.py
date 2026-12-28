#!/usr/bin/env python3
"""POST-2661 Bandle [D] «Guess it from the drums» — повтор 2189 новой вариацией (вариант ТЗ «Faceless»).

Формула ТЗ: хук сверху → барабаны → инструменты добавляются по одному → ответ → «what instrument did you get it on? 👇».
Вариация: 1,6–2,4 с — фото стола (Pinterest → Flow-правка: экран телефона зелёный, downloads/2661/green), на экране
ИДЁТ запись Bandle: альфа по зелёному (скругления и вырез камеры — как на фото), 4 угла по прямым сторонам экрана,
перспектива, блик стекла, зерно. Камера «с рук»: плавный наезд к телефону (зум ≤ 1,25) + мелкая дрожь. Последние 0,3 с
экран вылетает из телефона и встаёт панелью поверх размытого того же стола (фон уходит в размытие). Над панелью хук и
шкала уровней. Ответ: TT/IG — оригинал песни, YT — звук игры. Текст белый с чёрной обводкой и мягкой тенью.

Звук, раунды, песни, оригиналы, шкала и карточка ответа — из build_2189_bandle.py. Кадры — torch на видеокарте
(перспектива и наезд — grid_sample), игра — hevc_cuvid -crop -resize → обычная память, NVENC, каждый ролик — bad_frames.

  python build_2661_bandle.py --test
  python build_2661_bandle.py --batch [--jobs 4] [--procs 2] [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2189_bandle as M  # noqa: E402
from build_2189_bandle import FPS, H, SR, W, B25, G, dev, hw  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

A = B25.A
ID = "2661"
WORK = ROOT / "output" / "_work" / ID
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else WORK
LOCAL.mkdir(parents=True, exist_ok=True)
COUNTS = {"tt": 1000, "yt": 500, "ig": 20}

HOOKS = {   # ТЗ дословно; перенос по смыслу
    "only 1% can guess this song from the drums": ["only 1% can guess", "this song from the drums"],
    "do you recognize this song?": ["do you recognize", "this song?"],
    "it's impossible to guess this song from the drums only": ["it's impossible to guess", "this song", "from the drums only"],
    "99% can't guess this song from the drums": ["99% can't guess", "this song from the drums"],
    "guess the song before the vocals": ["guess the song", "before the vocals"],
    "only 1% can guess this 80s song from the drums": ["only 1% can guess", "this 80s song from the drums"],
    "do you recognize this 90s song?": ["do you recognize", "this 90s song?"],
    "only real 2010s kids can guess this song": ["only real 2010s kids", "can guess this song"],
}
GEN = list(HOOKS)[:5]
ERA = {"80s": list(HOOKS)[5], "90s": list(HOOKS)[6], "10s": list(HOOKS)[7]}
CTA = ["what instrument did", "you get it on? 👇"]

# фото стола: Flow-правка с зелёным экраном (downloads/2661/green/desk_NN.jpg, 1530×2720 = 9:16). 06 и 08 — экран уходит
# за край кадра, не берём. Экран: альфа по зелёному (сглаженный край из самого фото) + 4 угла по прямым сторонам экрана.
GREEN_DIR = ROOT / "downloads" / ID / "green"
DESKS = ["01", "02", "03", "04", "05", "07", "09", "10"]
REC_W, REC_H = 888, 1920                    # запись экрана Bandle
PANEL_CROP = (230, 1490)                    # заголовок раунда + ряды + кнопки (по высоте записи)
GW = 800
GH = round((PANEL_CROP[1] - PANEL_CROP[0]) * GW / REC_W / 2) * 2
CS = 1.4167                                 # холст стола = 1530×2720 (в 1,42 раза больше кадра: наезд ≤ 1,3 без потери резкости)
CW, CH = 1530, 2720


def green_alpha(a: np.ndarray) -> np.ndarray:
    """Доля зелёного экрана в пикселе (0…1) — только в самой большой зелёной области."""
    import cv2
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    diff = g - np.maximum(r, b)
    al = np.clip((diff - 28) / 70, 0, 1).astype(np.float32)
    n, lab, st, _ = cv2.connectedComponentsWithStats((al > 0.5).astype(np.uint8))
    k = 1 + int(np.argmax(st[1:, 4]))
    keep = cv2.dilate((lab == k).astype(np.uint8), np.ones((9, 9), np.uint8))
    return al * keep


def fit_quad(al: np.ndarray) -> np.ndarray:
    """4 угла экрана (TL TR BR BL; верх — короткая сторона выше): прямые по сторонам выпуклой оболочки без скруглений."""
    import cv2
    m = (al > 0.5).astype(np.uint8)
    cnt = max(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)
    hull = cv2.convexHull(cnt).reshape(-1, 2).astype(np.float32)
    pts = []
    for i in range(len(hull)):                      # точки по сторонам оболочки через ~2 px
        p0, p1 = hull[i], hull[(i + 1) % len(hull)]
        k = max(2, int(np.linalg.norm(p1 - p0) / 2))
        pts.append(p0 + (p1 - p0) * np.linspace(0, 1, k, endpoint=False)[:, None])
    pts = np.concatenate(pts)
    h, w = al.shape
    pts = pts[(pts[:, 0] > 2) & (pts[:, 0] < w - 3) & (pts[:, 1] > 2) & (pts[:, 1] < h - 3)]
    box = cv2.boxPoints(cv2.minAreaRect(hull))
    short = min(np.linalg.norm(box[1] - box[0]), np.linalg.norm(box[2] - box[1]))
    lines = []
    for i in range(4):
        a_, b_ = box[i], box[(i + 1) % 4]
        dvec = (b_ - a_) / np.linalg.norm(b_ - a_)
        nvec = np.float32([-dvec[1], dvec[0]])
        rel = pts - a_
        along = rel @ dvec
        dist = np.abs(rel @ nvec)
        L = np.linalg.norm(b_ - a_)
        sel = (dist < short * 0.06) & (along > short * 0.2) & (along < L - short * 0.2)
        vx, vy, x0, y0 = cv2.fitLine(pts[sel], cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.float32([x0, y0]), np.float32([vx, vy])))
    q = []
    for i in range(4):                              # пересечения соседних прямых
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        A = np.array([[d1[0], -d2[0]], [d1[1], -d2[1]]])
        t = np.linalg.solve(A, p2 - p1)
        q.append(p1 + d1 * t[0])
    q = np.float32(q)
    sides = [(i, (i + 1) % 4) for i in range(4)]
    lens = [np.linalg.norm(q[j] - q[i]) for i, j in sides]
    shorts = [s for s, ln in zip(sides, lens) if ln <= sorted(lens)[1] + 1e-3][:2]
    top = min(shorts, key=lambda s: (q[s[0]][1] + q[s[1]][1]) / 2)
    bot = [s for s in shorts if s != top][0]
    down = (q[bot[0]] + q[bot[1]]) / 2 - (q[top[0]] + q[top[1]]) / 2
    right = np.float32([down[1], -down[0]])          # вправо относительно телефона (ось y вниз)
    tl, tr = sorted([q[top[0]], q[top[1]]], key=lambda p: p @ right)
    bl, br = sorted([q[bot[0]], q[bot[1]]], key=lambda p: p @ right)
    return np.float32([tl, tr, br, bl])


@functools.lru_cache(maxsize=10)
def desk(k: str):
    """Фото стола 1530×2720: фото без зелёного отлива по краю экрана, альфа экрана, 4 угла, размытый тёмный фон 1080×1920."""
    import cv2
    im = ImageOps.exif_transpose(Image.open(GREEN_DIR / f"desk_{k}.jpg")).convert("RGB")
    im = ImageOps.fit(im, (CW, CH), Image.Resampling.LANCZOS)
    a = np.asarray(im, np.float32)
    al = green_alpha(a)
    q = fit_quad(al)
    band = cv2.dilate((al > 0.02).astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
    ph = a.copy()
    mx = np.maximum(ph[..., 0], ph[..., 2])
    ph[..., 1] = np.where(band, np.minimum(ph[..., 1], mx + 4), ph[..., 1])   # убрать зелёный отлив с рамки
    bgi = Image.fromarray(np.clip(ph, 0, 255).astype(np.uint8)).resize((W, H), Image.Resampling.LANCZOS)
    bg = np.asarray(bgi.filter(ImageFilter.GaussianBlur(28)), np.float32) * 0.42
    return ph, al, q, bg


def text_ol(lines: list[str], px: int, y_top: int) -> tuple[Image.Image, int]:
    """Белый текст с чёрной обводкой и мягкой тенью, строки по центру; возвращает слой и низ блока."""
    while max(B25.tw(ln, px) for ln in lines) > 760:
        px -= 2
    f = B25.font(px)
    sw = max(3, round(px * 0.09))
    lh = round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    asc, _ = f.getmetrics()
    e_px = A._emoji_px(px)
    y = y_top
    for ln in lines:
        cx = (W - B25.tw(ln, px)) / 2
        base = y + asc
        for kind, chunk in A._tokenize_runs(ln):
            if not chunk:
                continue
            if kind == "emoji":
                em = A._apple_emoji_rgba(chunk, e_px)
                if em is not None:
                    img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
            else:
                d.text((cx, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                       stroke_fill=(0, 0, 0, 255))
            cx += A._chunk_width(chunk, kind, f, px, 0)
        y += lh
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    a = img.getchannel("A").filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.5))
    sh.putalpha(a)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(sh, (0, 5))
    out.alpha_composite(img)
    return out, y + sw


class Stream(M.GameStream):
    """Как в 2189, но со своим кропом записи (весь экран для телефона на столе / панель для крупного плана)."""

    def __init__(self, src, parts, w, h, crop):
        self.crop = crop
        super().__init__(src, parts, w, h)

    def _open(self, k: int) -> None:
        if k >= len(self.parts) or k in self.procs or self.parts[k][1] <= 0:
            return
        ss, n = self.parts[k]
        top, bot = self.crop
        cmd = ["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-surfaces", "8", "-crop", f"{top}x{REC_H - bot}x0x0",
               "-resize", f"{self.w}x{self.h}", "-ss", f"{ss:.3f}", "-i", str(ROOT / self.src), "-vf", f"fps={FPS}",
               "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.procs[k] = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.fb * 2)


def make_job(r: dict, tag: str, seed, desk_k: str, n_layers: int | None = None) -> dict | None:
    j = M.make_job(r, "tt" if tag == "ig" else tag, "A", seed, n_layers)
    if not j:
        return None
    rng = random.Random(f"{seed}-hook")
    era = ERA.get(r["decade"])
    hook = era if era and rng.random() < 0.4 else rng.choice(GEN)
    return dict(j, tag=tag, hook=hook, desk=desk_k, zoom=round(rng.uniform(1.18, 1.25), 3), t_in=round(rng.uniform(2.0, 2.4), 2))


FAST = os.environ.get("B2661_FAST", "0") == "1"   # панель (80 % кадров) — одной командой ffmpeg, Python только на стол
NB = 18                                     # кадров перелёта экрана из телефона в панель (0,6 с — успеть увидеть)


def rr_alpha(u, v, w, h, r, k):
    """Скруглённый прямоугольник w×h (радиус r) в координатах (u, v); k — пикселей кадра на единицу (u, v)."""
    import torch
    px_ = (u - w / 2).abs() - (w / 2 - r)
    py_ = (v - h / 2).abs() - (h / 2 - r)
    sd = torch.sqrt(px_.clamp(min=0) ** 2 + py_.clamp(min=0) ** 2) + torch.clamp(torch.maximum(px_, py_), max=0) - r
    return (-sd * k + 0.5).clamp(0, 1)


def homo_grid(Q: np.ndarray, src: np.ndarray, box, d):
    """Сетка grid_sample для пикселей box=(y0, y1, x0, x1): четырёхугольник Q → точки src записи; плюс (u, v) в пикселях записи."""
    import cv2
    import torch
    Hm = torch.tensor(cv2.getPerspectiveTransform(np.float32(Q), np.float32(src)), device=d, dtype=torch.float32)
    y0, y1, x0, x1 = box
    yy, xx = torch.meshgrid(torch.arange(y0, y1, device=d, dtype=torch.float32) + 0.5,
                            torch.arange(x0, x1, device=d, dtype=torch.float32) + 0.5, indexing="ij")
    den = Hm[2, 0] * xx + Hm[2, 1] * yy + Hm[2, 2]
    u = (Hm[0, 0] * xx + Hm[0, 1] * yy + Hm[0, 2]) / den
    v = (Hm[1, 0] * xx + Hm[1, 1] * yy + Hm[1, 2]) / den
    return torch.stack([u / REC_W * 2 - 1, v / REC_H * 2 - 1], -1)[None], u, v


def screen_prep(q: np.ndarray, al: np.ndarray, d):
    """Экран на холсте стола: сетка в запись, альфа из самого зелёного (скругления и вырез камеры — как на фото), блик стекла."""
    import torch
    ys, xs = np.nonzero(al > 0.01)
    box = (max(ys.min() - 2, 0), min(ys.max() + 3, CH), max(xs.min() - 2, 0), min(xs.max() + 3, CW))
    grid, u, v = homo_grid(q, [[0, 0], [REC_W, 0], [REC_W, REC_H], [0, REC_H]], box, d)
    a = torch.from_numpy(al[box[0]:box[1], box[2]:box[3]].copy()).to(d)[..., None]
    glare = (255 * 0.06 * (1 - (u / REC_W * 0.55 + v / REC_H * 0.8)).clamp(0, 1) ** 2)[..., None]
    return grid, a, glare, box


class Camera:
    """Съёмка телефоном с рук: плавный наезд к телефону (зум ≤ 1,25) + мелкая дрожь (несколько синусов: сдвиг ±4 px,
    поворот ±0,3°, «дыхание» зума) — как живой оператор, а не цифровой зум."""

    def __init__(self, job: dict, q: np.ndarray, T_in: float):
        rng = random.Random(job["seed"] + 77)
        self.T, self.z1 = T_in, job["zoom"]
        self.pc = q.mean(0)
        sh = lambda amps: [(a, rng.uniform(*f), rng.uniform(0, 6.283)) for a, f in amps]  # noqa: E731
        self.sx = sh([(3.2, (0.35, 0.6)), (1.6, (0.9, 1.4)), (0.7, (2.0, 3.1))])
        self.sy = sh([(3.6, (0.3, 0.55)), (1.8, (0.8, 1.3)), (0.7, (2.2, 3.3))])
        self.sr = sh([(0.0042, (0.3, 0.5)), (0.0018, (0.9, 1.5))])
        self.sz = sh([(0.004, (0.5, 0.8))])

    @staticmethod
    def wave(ps, t):
        return sum(a * math.sin(6.283 * f * t + ph) for a, f, ph in ps)

    def at(self, t: float):
        e = min(1.0, t / self.T)
        e = e * e * (3 - 2 * e)
        z = 1.035 + (self.z1 - 1.035) * e + self.wave(self.sz, t)
        th = self.wave(self.sr, t)
        c = np.float32([CW / 2, CH / 2]) + (self.pc - np.float32([CW / 2, CH / 2])) * 0.8 * e
        c = c + np.float32([self.wave(self.sx, t), self.wave(self.sy, t)]) * CS / z
        hx = CS * (W / 2 * math.cos(th) + H / 2 * abs(math.sin(th))) / z
        hy = CS * (W / 2 * abs(math.sin(th)) + H / 2 * math.cos(th)) / z
        c = np.float32([np.clip(c[0], hx, CW - hx), np.clip(c[1], hy, CH - hy)])
        return z, th, c

    @staticmethod
    def theta(z, th, c, d):
        import torch
        cs, sn = math.cos(th), math.sin(th)
        return torch.tensor([[[cs / z, -sn * H / (W * z), 2 * c[0] / CW - 1],
                              [sn * W / (H * z), cs / z, 2 * c[1] / CH - 1]]], device=d, dtype=torch.float32)

    @staticmethod
    def to_out(p: np.ndarray, z, th, c) -> np.ndarray:
        """Точки холста → пиксели кадра (обратное к theta)."""
        cs, sn = math.cos(th), math.sin(th)
        r = (p - c) * z / CS
        return np.stack([cs * r[:, 0] + sn * r[:, 1], -sn * r[:, 0] + cs * r[:, 1]], 1) + np.float32([W / 2, H / 2])


def panel_cmd(job, dest, part, wav, pparts, n, n_in, T_game, gx, gy, gmask, bgd, imgs) -> list:
    """Быстрый путь: стол (n_in кадров) приходит сырыми кадрами в stdin, панель собирает сам ffmpeg — куски записи
    (hevc_cuvid: кроп + масштаб в распаковщике → обычная память), фон стола с «окном» под панель (скругление = альфа
    фона), тексты PNG по времени, затемнение в ответе. Кадры те же, что в старом пути (замер по кадрам — тест)."""
    tmp = LOCAL / "tmp" / dest.stem
    tmp.mkdir(parents=True, exist_ok=True)
    gm = gmask.detach().float().cpu().numpy()[..., 0] if hasattr(gmask, "detach") else gmask[..., 0]
    bg = np.clip(np.round(bgd), 0, 255).astype(np.uint8)
    a = np.full((H, W), 255, np.uint8)
    a[gy:gy + GH, gx:gx + GW] = np.round((1 - gm) * 255).astype(np.uint8)
    Image.fromarray(np.dstack([bg, a]), "RGBA").save(tmp / "bg.png", compress_level=1)
    pos = {}
    for im, name in imgs:
        x0, y0, x1, y1 = im.getbbox()
        im.crop((x0, y0, x1, y1)).save(tmp / f"{name}.png", compress_level=1)
        pos[name] = (x0, y0)
    t0 = n_in / FPS
    top, bot = PANEL_CROP
    ins = ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    fc, gl = [], []
    k_in = 1
    for ss, nk in pparts:
        if nk <= 0:
            continue
        ins += ["-c:v", "hevc_cuvid", "-surfaces", "8", "-crop", f"{top}x{REC_H - bot}x0x0", "-resize", f"{GW}x{GH}",
                "-ss", f"{ss:.3f}", "-i", str(ROOT / job["src"])]
        fc.append(f"[{k_in}:v]fps={FPS},settb=1/{FPS},setpts=N,setsar=1,tpad=stop_mode=clone:stop_duration=0.3,"
                  f"trim=end_frame={nk},setpts=PTS-STARTPTS,format=yuv420p[g{len(gl)}]")
        gl.append(f"[g{len(gl)}]")
        k_in += 1
    n_pan = n - n_in
    tg = T_game - t0
    names = ["bg", "hook", "cta", "card"] + [f"bar{k}" for k in range(len(job["layers"]))]
    idx = {}
    for nm in names:
        ins += ["-i", str(tmp / f"{nm}.png")]
        idx[nm] = k_in
        fc.append(f"[{k_in}:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[{nm}]")
        k_in += 1
    ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav)]
    i_au = k_in
    fc.append("".join(gl) + f"concat=n={len(gl)}:v=1:a=0,settb=1/{FPS},setpts=N,"
              f"tpad=stop_mode=clone:stop_duration={job['ans'] + 0.5:.3f},trim=end_frame={n_pan},"
              f"lutyuv=y=val*0.35+10.4:u=128+(val-128)*0.35:v=128+(val-128)*0.35:enable='gte(t,{tg - 0.0005:.4f})',"
              f"pad={W}:{H}:{gx}:{gy}[gp]")
    fc.append("[gp][bg]overlay=0:0:format=yuv420[p0]")
    cur = "p0"
    lv = list(np.cumsum([0] + job["dk"][:-1]))
    nl = len(job["layers"])
    for k in range(nl):
        a0 = max(0.0, lv[k] - t0)
        a1 = (lv[k + 1] - t0) if k + 1 < nl else tg
        if a1 <= 0:
            continue
        x, y = pos[f"bar{k}"]
        fc.append(f"[{cur}][bar{k}]overlay={x}:{y}:format=yuv420:enable='between(t,{a0:.4f},{a1 - 0.0005:.4f})'[b{k}]")
        cur = f"b{k}"
    for nm, en in (("hook", f"lt(t,{tg - 0.0005:.4f})"), ("cta", f"gte(t,{tg - 0.0005:.4f})"), ("card", f"gte(t,{tg - 0.0005:.4f})")):
        x, y = pos[nm]
        fc.append(f"[{cur}][{nm}]overlay={x}:{y}:format=yuv420:enable='{en}'[o{nm}]")
        cur = f"o{nm}"
    fc.append(f"[{cur}]format=yuv420p,setsar=1[pan];[0:v]setsar=1,format=yuv420p[iv];"
              f"[iv][pan]concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N,format=yuv420p[v]")
    return ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2", *ins, "-filter_complex", ";".join(fc),
            "-map", "[v]", "-map", f"{i_au}:a", "-frames:v", str(n), "-r", str(FPS), *G.NVENC, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", *G.CLEAN, str(part)]


def build(job: dict, dest: Path) -> None:
    import torch
    import torch.nn.functional as F
    d = dev()
    nl = len(job["layers"])
    # --- звук как в 2189: слой k со сдвигом на прошедшее время → песня идёт дальше; ответ — оригинал (TT/IG) или игра (YT)
    parts, starts = [], []
    for k, Lk in enumerate(job["layers"]):
        ss = Lk["a"] + job["off"][k]
        parts.append(M.read_audio(job["src"], ss, job["dk"][k] + 0.03))
        starts.append(ss)
    T_game = sum(job["dk"])
    if job["tag"] == "yt":
        ans = M.read_audio(job["src"], starts[-1] + job["dk"][-1], job["ans"] + 0.03)
    else:
        o = M.origs()[job["key"]]
        ans = M.read_audio(o["file"], max(0.0, (o.get("hook") or o.get("dur", 30) * 0.3) - 0.25), job["ans"] + 0.03)
    au = M.xjoin(parts + [ans])
    T = T_game + job["ans"]
    n = int(round(T * FPS))
    au = au[:int(round(T * SR))]
    fo = int(0.35 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = np.clip(au * 10 ** ((-14.0 - B25.lufs(au)) / 20), -0.98, 0.98)
    wav = LOCAL / "tmp" / f"{dest.stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # склейка стол → экран в удар барабана около t_in
    hits = [x for x in M.onsets(au[:int(job["dk"][0] * SR)]) if 1.8 <= x <= 2.7]
    t_in = min(hits, key=lambda x: abs(x - job["t_in"])) if hits else job["t_in"]
    n_in = int(round(t_in * FPS))
    n1 = int(round(job["dk"][0] * FPS))
    # --- тексты
    hk, hb = text_ol(HOOKS[job["hook"]], 62, 214)
    cta, _ = text_ol(CTA, 62, 214)
    names = [Lk["name"] if k == 0 else f"+ {Lk['name']}" for k, Lk in enumerate(job["layers"])]
    bar_y = hb + 16
    bars = [M.level_bar(k + 1, nl, f"{names[k]} · {M.DIFF[min(k, 5)]}", True, bar_y) for k in range(nl)]
    gy = bar_y + 50 + 14 + 66 + 22
    gx = (W - GW) // 2
    card = M.answer_card(job["song"], gy + 330, True)
    for im in [hk, cta, *bars, card]:
        if bad := check_overlay(im):
            raise RuntimeError(f"{dest.name}: текст вне безопасной зоны {bad}")
    hk_t, cta_t, card_t = M.overlay_t(hk), M.overlay_t(cta), M.overlay_t(card)
    bar_t = [M.overlay_t(x) for x in bars]
    # --- стол (холст 1530×2720), камера с рук, экран по зелёному
    ph, al, q, bgd = desk(job["desk"])
    C0 = torch.from_numpy(ph).to(d).permute(2, 0, 1)[None]              # 1×3×CH×CW
    BG = torch.from_numpy(bgd).to(d)
    grid, sal, glare, (sy0, sy1, sx0, sx1) = screen_prep(q, al, d)
    cam = Camera(job, q, t_in)
    nA = n_in - NB
    P1 = np.float32([[gx, gy], [gx + GW, gy], [gx + GW, gy + GH], [gx, gy + GH]])
    intro = Stream(job["src"], [(starts[0], n_in)], REC_W, REC_H, (0, REC_H))
    pparts = [(starts[0] + n_in / FPS, n1 - n_in)] + [(starts[k], int(round(job["dk"][k] * FPS))) for k in range(1, nl)]
    fast = FAST and str(d).startswith("cuda")
    panel = None if fast else Stream(job["src"], pparts, GW, GH, PANEL_CROP)
    yy, xx = torch.meshgrid(torch.arange(GH, device=d), torch.arange(GW, device=d), indexing="ij")
    rad = 34
    cx_ = torch.clamp(torch.minimum(xx - rad, GW - 1 - rad - xx), max=0).float()
    cy_ = torch.clamp(torch.minimum(yy - rad, GH - 1 - rad - yy), max=0).float()
    gmask = (rad + 0.5 - torch.sqrt(cx_ ** 2 + cy_ ** 2)).clamp(0, 1)[..., None]
    del yy, xx, cx_, cy_
    lv_starts = list(np.cumsum([0] + job["dk"][:-1]))
    lvl_at = np.searchsorted(np.array(lv_starts), np.arange(n) / FPS, side="right") - 1
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav),
           "-map", "0:v", "-map", "1:a", *G.NVENC, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-shortest", *G.CLEAN, str(part)]
    if fast:
        cmd = panel_cmd(job, dest, part, wav, pparts, n, n_in, T_game, gx, gy, gmask, bgd,
                        [(hk, "hook"), (cta, "cta"), (card, "card")] + [(b_, f"bar{k}") for k, b_ in enumerate(bars)])
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    qw: queue.Queue = queue.Queue(maxsize=6)
    werr: list = []

    def writer():
        try:
            while (b_ := qw.get()) is not None:
                pr.stdin.write(memoryview(b_))
        except Exception as e:  # noqa: BLE001
            werr.append(e)
            while qw.get() is not None:
                pass
    th = threading.Thread(target=writer, daemon=True)
    th.start()

    def stuck():
        werr.append(TimeoutError("сборка > 150 с"))
        intro.close()
        if panel:
            panel.close()
        pr.kill()
    wd = threading.Timer(150, stuck)
    wd.daemon = True
    wd.start()
    try:
        fr = torch.empty((H, W, 3), device=d, dtype=torch.float32)
        for i in range(n_in if fast else n):
            if i % 30 == 0 and (werr or pr.poll() is not None):
                raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
            t = i / FPS
            if i < n_in:                                   # стол: запись на экране телефона, камера с рук
                g = torch.from_numpy(intro.next()).to(d).float().permute(2, 0, 1)[None]
                scr = F.grid_sample(g, grid, mode="bilinear", padding_mode="border", align_corners=False)
                scr = scr * 0.93 + glare.permute(2, 0, 1)[None] + torch.randn_like(scr) * 1.6
                C = C0.clone()
                reg = C[:, :, sy0:sy1, sx0:sx1]
                a_ = sal.permute(2, 0, 1)[None]
                reg.copy_(reg * (1 - a_) + scr * a_)
                z, th_c, c = cam.at(t)
                gr = F.affine_grid(Camera.theta(z, th_c, c, d), (1, 3, H, W), align_corners=False)
                fr.copy_(F.grid_sample(C, gr, mode="bilinear", padding_mode="border", align_corners=False)[0].permute(1, 2, 0))
                fr.add_(torch.randn_like(fr) * 1.3)        # зерно живой камеры
                lays = [hk_t]
                if i >= nA:                                # экран вылетает из телефона и встаёт панелью
                    s_ = (i - nA + 1) / NB
                    e_ = s_ * s_ * (3 - 2 * s_)
                    fr.mul_(1 - e_).add_(BG * e_)
                    Q0 = Camera.to_out(q, z, th_c, c)
                    Q = Q0 + (P1 - Q0) * e_
                    top, bot = PANEL_CROP[0] * e_, REC_H - (REC_H - PANEL_CROP[1]) * e_
                    bx0, by0 = np.floor(Q.min(0)).astype(int) - 2
                    bx1, by1 = np.ceil(Q.max(0)).astype(int) + 3
                    bx0, by0, bx1, by1 = max(bx0, 0), max(by0, 0), min(bx1, W), min(by1, H)
                    fg, u, v = homo_grid(Q, [[0, top], [REC_W, top], [REC_W, bot], [0, bot]], (by0, by1, bx0, bx1), d)
                    kpx = float(np.linalg.norm(Q[1] - Q[0])) / REC_W
                    ma = rr_alpha(u, v - top, REC_W, bot - top, REC_W * (0.13 + (34 / GW - 0.13) * e_), kpx)[..., None]
                    fs = F.grid_sample(g, fg, mode="bilinear", padding_mode="border", align_corners=False)[0].permute(1, 2, 0)
                    fs = fs * (0.93 + 0.07 * e_)
                    rg = fr[by0:by1, bx0:bx1]
                    rg.mul_(1 - ma).add_(fs * ma)
                    lays = [hk_t, bar_t[0][:3] + (bar_t[0][3] * e_,)]
            else:                                          # запись экрана крупно поверх размытого стола
                fr.copy_(BG)
                g = torch.from_numpy(panel.next()).to(d).float()
                if t >= T_game:
                    g.mul_(0.35)
                reg = fr[gy:gy + GH, gx:gx + GW]
                reg.mul_(1 - gmask).add_(g * gmask)
                lays = [hk_t, bar_t[int(lvl_at[i])]] if t < T_game else [cta_t, card_t]
            for x0, y0, rgb, a in lays:
                r_ = fr[y0:y0 + rgb.shape[0], x0:x0 + rgb.shape[1]]
                r_.mul_(1 - a).add_(rgb * a)
            qw.put(M.yuv420(fr).cpu().numpy())
        qw.put(None)
        th.join()
        if werr:
            raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
        if fast:                                         # стол отдан — видеопамять больше не нужна, панель доделывает ffmpeg
            C0 = BG = grid = sal = glare = gmask = fr = None
            hw.empty_cache()
        pr.stdin.close()
        if pr.wait() != 0:
            raise RuntimeError(f"{dest.name}: ffmpeg {pr.returncode}")
    except BaseException:
        pr.kill()
        try:
            pr.wait(10)
        except subprocess.TimeoutExpired:
            pass
        qw.put(None)
        th.join(10)
        part.unlink(missing_ok=True)
        raise
    finally:
        wd.cancel()
        intro.close()
        if panel:
            panel.close()
        shutil.rmtree(LOCAL / "tmp" / dest.stem, ignore_errors=True)
        wav.unlink(missing_ok=True)
        del C0, BG, grid, sal, glare, gmask
        hw.empty_cache()
    if bad := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    part.replace(dest)


def plan() -> list[dict]:
    rows = []
    desks = DESKS
    for tag in ("tt", "yt", "ig"):
        pl = M.pool("yt" if tag == "yt" else "tt")
        for nn in range(COUNTS[tag]):
            for tr in range(len(pl)):
                r = pl[(nn * 7 + tr) % len(pl)] if len(pl) % 7 else pl[(nn + tr) % len(pl)]
                j = make_job(r, tag, f"2661-{tag}-{nn}-{tr}", desks[(nn + tr) % len(desks)])
                if j and len(j["layers"]) >= 3:
                    rows.append(dict(j, n=nn, plat=tag.upper()))
                    break
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / f"{ID}_bandle_{v['plat']}_{COUNTS[v['tag']]}" / f"{ID}_bandle_{v['tag']}_{v['n'] + 1:04d}_1.mp4"


def batch(jobs: int, reverse: bool, procs: int = 1) -> int:
    from concurrent.futures import ThreadPoolExecutor

    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2661_bandle.py")
    kids = []
    for k in range(procs - 1):
        lg = (LOCAL / f"proc{k + 1}.log").open("a", encoding="utf-8")
        kids.append(subprocess.Popen([sys.executable, "-X", "utf8", "-u", str(Path(__file__).resolve()), "--batch",
                                      "--jobs", str(jobs)] + (["--reverse"] if reverse else []),
                                     cwd=ROOT, stdout=lg, stderr=subprocess.STDOUT))
    made, t0 = [0], time.time()
    print(f"строк {len(rows)}; torch {dev()}", flush=True)

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for att in range(3):
            try:
                build(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
                v = dict(v, seed=v["seed"] + 1000 * (att + 1), t_in=round(v["t_in"] + 0.13, 2))
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2661 Bandle «угадай по барабанам», стол: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    for kp in kids:
        kp.wait()
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def test() -> int:
    rr = M.rounds()
    pool_ = sorted([r for r in rr if r["key"] and len(r["layers"]) >= 3], key=lambda r: -len(r["layers"]))
    seen, pick = set(), []
    for r in pool_:
        if r["key"] not in seen and r["decade"] not in {x["decade"] for x in pick[:3]}:
            seen.add(r["key"])
            pick.append(r)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob(f"{ID}_test_*.mp4"):
        f.unlink()
    desks = DESKS
    jobs = []
    for r in pick:
        i = len(jobs)
        if i == 6:
            break
        j = make_job(r, ("tt", "yt", "tt", "tt", "yt", "tt")[i], 2661 + i * 17, ["01", "09", "03", "04", "10", "07"][i], n_layers=4)
        if j and len(j["layers"]) >= 3:
            jobs.append(j)
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()

    def one(ij):
        i, j = ij
        nm = re.sub(r"[^a-z0-9]+", "_", j["song"].lower())[:24]
        dest = out / f"{ID}_test_{i + 1}_{j['desk']}_{nm}_{j['tag']}.mp4"
        t1 = time.time()
        build(j, dest)
        print(f"{dest.name}: {len(j['layers'])} сл., {sum(j['dk']) + j['ans']:.1f} с, хук «{j['hook']}», "
              f"{time.time() - t1:.1f} с сборки", flush=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, enumerate(jobs)))
    print(f"готово за {time.time() - t0:.0f} с")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--procs", type=int, default=1)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.procs)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
