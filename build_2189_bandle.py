#!/usr/bin/env python3
"""POST-2189 Bandle [D] «Guess it from the drums» — один ролик = одна песня.

Формула (ТЗ + реф marvinblend «Guess the song BEFORE level 6», 4,6 млн): хук сверху → барабаны → инструменты
добавляются по одному → ответ → «what instrument did you get it on? 👇». Менеджер: «соединить залипательный визуал
с игрой в приложении» → сверху/снизу «залипательный» визуал: шарик отскакивает от площадок ровно в удары музыки,
площадки цвета инструментов, с каждым уровнем добавляется новый цвет; шкала уровней 1…L (красные → зелёные).
Вторая половина — экран Bandle (ряды Drums / Bass / Synth …) из наших записей геймплея 2125.

Музыка НЕПРЕРЫВНА: в игре каждый слой играет отрывок с начала, поэтому слой k берём со сдвигом = сумма прошлых
уровней (сверка лага по огибающей ударов) — песня идёт дальше, а инструменты добавляются. Ответ: TT/IG — оригинал
(iTunes-превью 2126, место припева), YT — звук игры продолжается (как 2126: на ютубе без оригинала).

Раскладки: A — визуал сверху (светлый, как реф) + игра снизу; B — игра сверху + визуал снизу (тёмный неон).
Кадры визуала и вся склейка — torch на видеокарте; ряды игры — hevc_cuvid -crop -resize → обычная память;
кодирование NVENC; каждый ролик — bad_frames.

  python build_2189_bandle.py --test
  python build_2189_bandle.py --batch --upto 250 [--jobs 4] [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2125_bandle as B25  # noqa: E402  (шрифт, эмодзи, LUFS)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core import hw  # noqa: E402  (gpu_ffmpeg уже перевёл ffmpeg под ноутбук)

_DEV = None


def dev() -> str:
    """Устройство torch: cuda на ПК, xpu (Arc) на ноутбуке."""
    global _DEV
    if _DEV is None:
        _DEV = hw.device()
    return _DEV

ID = "2189"
W, H, FPS = 1080, 1920, 30
SR = 48000
WORK = ROOT / "output" / "_work" / "2189"
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / "2189" if os.environ.get("FARM_LOCAL_WORK") else WORK
LOCAL.mkdir(parents=True, exist_ok=True)
LAYERS = ROOT / "downloads" / "2189" / "layers.json"
ORIG = ROOT / "downloads" / "2126" / "orig.json"
COUNTS = {"tt": 1000, "yt": 1000}
CHUNK = 200
UPTO = 1000

HOOKS = {   # ТЗ дословно; перенос по смыслу
    "only 1% can guess this song from the drums": ["only 1% can guess this", "song from the drums"],
    "99% can't guess this song from the drums": ["99% can't guess this", "song from the drums"],
    "only 1% can guess this 80s song from the drums": ["only 1% can guess this", "80s song from the drums"],
}
CTA = ["what instrument did", "you get it on? 👇"]
DIFF = ["impossible", "almost impossible", "very hard", "hard", "medium", "easy"]
# цвета инструментов: слой 1 барабаны — красный, дальше зелёный, бирюзовый, фиолетовый, жёлтый
COLS = [(240, 58, 64), (52, 211, 102), (40, 200, 230), (170, 102, 240), (255, 200, 40), (255, 140, 50)]
GAME_CROP = (430, 1066)        # ряды 1–5 в записи 888×1920 (6-й «Get a clue» не нужен)
BANNED_EXTRA = re.compile(r"queen|jackson|disney", re.I)


# ---------------------------------------------------------------- данные
def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower().replace("&", " ")).split("(")[0]


@functools.lru_cache(maxsize=1)
def origs() -> dict:
    return json.loads(ORIG.read_text(encoding="utf-8"))


def match_orig(song: str) -> str | None:
    """Ответ с экрана игры (OCR, бывает обрезан) → ключ оригинала «Артист - Название»."""
    a = set(norm(song).split())
    best, sc = None, 0.0
    for k in origs():
        b = set(norm(k).split())
        if not b:
            continue
        s = len(a & b) / len(b)
        if s > sc:
            best, sc = k, s
    return best if sc >= 0.6 else None


def title_of(r: dict) -> str:
    k = match_orig(r["song"])
    return k if k else r["song"]


INSTR = ["Drums", "Bass", "Synth", "Electric Guitar", "Guitar", "Piano", "Organ", "Strings", "Brass", "Choir", "Bells",
         "Saxophone", "Backing Vocals", "Voice Cover", "Sound Effects", "Percussion", "Keys", "Flute", "Violin", "Trumpet"]


def instr(name: str, k: int) -> str:
    """OCR подписи ряда («Drume», «Cvnth 5 LL Rac», «Bass + Synth 1») → первый инструмент слоя из словаря."""
    import difflib
    first = re.split(r"\+", name)[0].strip()
    first = re.sub(r"[^A-Za-z ]", "", first).strip()
    m = difflib.get_close_matches(first.title(), INSTR, n=1, cutoff=0.5)
    if m:
        return m[0]
    w = first.split()[0].title() if first.split() else ""
    m = difflib.get_close_matches(w, INSTR, n=1, cutoff=0.5)
    return m[0] if m else ["Drums", "Bass", "Synth", "Guitar", "Voice Cover"][min(k, 4)]


@functools.lru_cache(maxsize=1)
def rounds() -> list[dict]:
    out = []
    for r in json.loads(LAYERS.read_text(encoding="utf-8")):
        lay = []
        for L in r["layers"]:                          # подряд 1, 2, 3 …, без 6-го («подсказка» — не инструмент)
            if L["k"] != len(lay) + 1 or L["k"] > 5:
                break
            nm = instr(L.get("name", ""), L["k"] - 1)
            if L["k"] == 1 and re.search(r"ba[s5][s5]|bass|race|racc", L.get("name", ""), re.I):
                nm = "Drums + Bass"
            lay.append(dict(L, name=nm))
        if r.get("banned") or BANNED_EXTRA.search(r.get("song", "")) or len(lay) < 2:
            continue
        r = dict(r, layers=lay)
        r["key"] = match_orig(r["song"])
        r["decade"] = r["clip"].rstrip("0123456789")
        out.append(r)
    return out


# ---------------------------------------------------------------- звук
def read_audio(src: str, ss: float, dur: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, ss):.3f}", "-t", f"{dur:.3f}", "-i", str(ROOT / src),
                          "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    n = int(round(dur * SR))
    return a[:n] if len(a) >= n else np.pad(a, ((0, n - len(a)), (0, 0)))


def envelope(a: np.ndarray, hop: int = 480) -> np.ndarray:
    """Огибающая ударов: положительный прирост энергии в полосах (шаг 10 мс, окно по центру)."""
    nfft = 2048
    x = np.pad(a.mean(1).astype(np.float32), (nfft // 2, nfft // 2), mode="reflect")
    nfr = 1 + (len(x) - nfft) // hop
    idx = np.arange(nfft)[None, :] + hop * np.arange(nfr)[:, None]
    S = np.log1p(np.abs(np.fft.rfft(x[idx] * np.hanning(nfft).astype(np.float32), axis=1)) * 50)
    return np.concatenate([[0.0], np.clip(S[1:] - S[:-1], 0, None).sum(1)])


def onsets(a: np.ndarray, min_gap: float = 0.21) -> list[float]:
    e = envelope(a)
    hop_t = 480 / SR
    k = int(0.5 / hop_t)
    med = np.array([np.median(e[max(0, i - k):i + k]) for i in range(len(e))])
    thr = med + 0.6 * np.std(e)
    pk = [i for i in range(1, len(e) - 1) if e[i] > thr[i] and e[i] >= e[i - 1] and e[i] >= e[i + 1]]
    res: list[float] = []
    for i in sorted(pk, key=lambda i: -e[i]):          # сильные — первыми, потом добираем слабые через промежуток
        t = i * hop_t
        if all(abs(t - u) >= min_gap for u in res):
            res.append(t)
    return sorted(res)


def xjoin(parts: list[np.ndarray], fade: float = 0.03) -> np.ndarray:
    f = int(fade * SR)
    out = parts[0]
    for p in parts[1:]:
        r = np.linspace(0, 1, f, dtype=np.float32)[:, None]
        out = np.concatenate([out[:-f], out[-f:] * (1 - r) + p[:f] * r, p[f:]])
    return out


# ---------------------------------------------------------------- текст (TikTok classic: чёрный на белой плашке)
def text_box(lines: list[str], px: int, y_top: int, small: str | None = None) -> tuple[Image.Image, int]:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh, padx, pady = round(px * 1.28), round(px * 0.42), round(px * 0.18)
    y = y_top + pady
    rects = []
    for ln in lines:
        w = B25.tw(ln, px)
        x0 = (W - w) / 2
        rects.append((x0 - padx, y - pady, x0 + w + padx, y + lh + pady, x0, ln, y))
        y += lh
    for x0, y0, x1, y1, *_ in rects:
        d.rounded_rectangle((round(x0), round(y0), round(x1), round(y1)), radius=round(px * 0.42), fill=(255, 255, 255, 255))
    for *_, tx, ln, ty in rects:
        B25.draw_line(img, d, tx, ty + round(px * 0.08), ln, px)
    return img, int(rects[-1][3])


def level_bar(k: int, n: int, name: str, dark: bool, y: int) -> Image.Image:
    """Шкала уровней как в рефе: n квадратиков, k зелёных справа налево; ниже плашка «Level k · Drums · impossible»."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s_, g = 50, 12
    x0 = (W - (n * s_ + (n - 1) * g)) // 2
    for i in range(n):
        on = i >= n - k
        c = (46, 214, 96) if on else (236, 56, 60)
        d.rounded_rectangle((x0 + i * (s_ + g), y, x0 + i * (s_ + g) + s_, y + s_), radius=10, fill=c + (255,),
                            outline=(255, 255, 255, 255), width=3)
    f = B25.font(44)
    lab = f"Level {k} · {name}"
    w = d.textlength(lab, font=f)
    while w > 760:
        f = B25.font(f.size - 2)
        w = d.textlength(lab, font=f)
    ty = y + s_ + 14
    d.rounded_rectangle(((W - w) / 2 - 22, ty, (W + w) / 2 + 22, ty + f.size + 22), radius=20, fill=(14, 18, 42, 235))
    d.text(((W - w) / 2, ty + 9), lab, font=f, fill=(255, 255, 255, 255))
    return img


def answer_card(title: str, y: int, dark: bool) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if " - " in title:
        art, song = title.split(" - ", 1)
    else:
        art, song = "", title
    song = re.sub(r"\s*\(.*?\)\s*", " ", song).strip()
    f1, f2, f3 = B25.font(36), B25.font(62), B25.font(40)
    lines2 = B25.wrap_bal(song, 62, 700)
    hh = 30 + 46 + len(lines2) * 76 + (54 if art else 0) + 30
    x0, x1 = 170, 910
    d.rounded_rectangle((x0, y, x1, y + hh), radius=34, fill=(255, 214, 10, 255))
    d.rounded_rectangle((x0 + 7, y + 7, x1 - 7, y + hh - 7), radius=28, fill=(18, 22, 46, 255))
    cy = y + 30
    t = "the song was:"
    d.text(((W - d.textlength(t, font=f1)) / 2, cy), t, font=f1, fill=(255, 214, 10, 255))
    cy += 46
    for ln in lines2:
        d.text(((W - d.textlength(ln, font=f2)) / 2, cy), ln, font=f2, fill=(255, 255, 255, 255))
        cy += 76
    if art:
        d.text(((W - d.textlength(art, font=f3)) / 2, cy + 4), art, font=f3, fill=(190, 198, 230, 255))
    return img


# ---------------------------------------------------------------- визуал: шарик в удары (torch, видеокарта, по кадру)
class Bouncer:
    """Траектория шарика: параболы между точками ударов (постоянная гравитация), площадки по нормали отскока."""

    G_ = 6200.0
    R = 21

    def __init__(self, hits: list[float], levels: list[float], rng: random.Random, zw: int, x_lo: int, x_hi: int):
        self.hits = hits
        pts = [(rng.uniform(x_lo + 120, x_hi - 120), 0.0)]
        vy0 = []
        for i in range(len(hits) - 1):
            dt = hits[i + 1] - hits[i]
            x, y = pts[-1]
            want = rng.uniform(30, 150)
            half = 0.5 * self.G_ * dt * dt
            h = ((half - want) / dt) ** 2 / (2 * self.G_)
            h = min(max(h, 28.0), 240.0)
            vy = -math.sqrt(2 * self.G_ * h)
            dy = vy * dt + half
            dx = rng.uniform(110, 300) * rng.choice((-1, 1))
            if not (x_lo + 60 < x + dx < x_hi - 60):
                dx = -dx
            pts.append((x + dx, y + dy))
            vy0.append(vy)
        self.pts, self.vy0 = pts, vy0
        # уровень каждого удара → цвет площадки (новый инструмент чаще)
        self.cols = []
        for t in hits:
            lv = max(1, sum(1 for s in levels if s <= t + 1e-6))
            pick = lv - 1 if rng.random() < 0.55 else rng.randrange(lv)
            self.cols.append(pick % len(COLS))
        self.norm = []
        for i in range(len(hits)):
            vin = self.vel(i - 1, hits[i] - hits[i - 1]) if i > 0 else (0.0, 900.0)
            vout = self.vel(i, 0.0) if i < len(hits) - 1 else (vin[0], -abs(vin[1]))
            nx, ny = vout[0] - vin[0], vout[1] - vin[1]
            ln = math.hypot(nx, ny) or 1.0
            self.norm.append((nx / ln, ny / ln))

    def vel(self, i: int, t: float) -> tuple[float, float]:
        dt = self.hits[i + 1] - self.hits[i]
        vx = (self.pts[i + 1][0] - self.pts[i][0]) / dt
        return vx, self.vy0[i] + self.G_ * t

    def pos(self, t: float) -> tuple[float, float]:
        h = self.hits
        if t <= h[0]:                                     # падает сверху к первому удару
            dt = h[0] - t
            return self.pts[0][0], self.pts[0][1] - (900 * dt + 0.5 * self.G_ * dt * dt) * 0.25
        if t >= h[-1]:
            dt = t - h[-1]
            x, y = self.pts[-1]
            return x, y - 500 * dt + 0.5 * self.G_ * dt * dt
        i = int(np.searchsorted(h, t, side="right") - 1)
        dt = t - h[i]
        x0, y0 = self.pts[i]
        vx, _ = self.vel(i, 0)
        return x0 + vx * dt, y0 + self.vy0[i] * dt + 0.5 * self.G_ * dt * dt


PW, PT, PR = 62.0, 11.0, 9.0                              # площадка: полуширина, полутолщина, скругление


class Visual:
    """Зона визуала по кадру (без хранения всех кадров): холст с полями, фон один раз; площадки с тенью/свечением и
    кругами — пачкой в окнах 320×320 и одним «умножить + прибавить» на площадку; след и шарик — так же."""

    S = 320
    PH, PV = 160, 320                                    # поля холста по горизонтали / вертикали

    def __init__(self, b: Bouncer, T: float, zh: int, dark: bool, ball_y: float, win_t: float):
        import torch
        self.torch, self.d = torch, dev()
        d = self.d
        self.b, self.zh, self.dark, self.win_t = b, zh, dark, win_t
        n = int(round(T * FPS)) + 2
        self.P = np.array([b.pos(i / FPS) for i in range(n)])
        cam = np.zeros(n)
        c = self.P[0, 1] - ball_y
        for i in range(n):                                # камера по вертикали плавно за шариком
            c += (self.P[i, 1] - ball_y - c) * 0.18
            cam[i] = c
        self.cam = cam
        yy, xx = torch.meshgrid(torch.arange(zh, device=d, dtype=torch.float32),
                                torch.arange(W, device=d, dtype=torch.float32), indexing="ij")
        if dark:
            top, bot = torch.tensor([14, 18, 44.], device=d), torch.tensor([6, 8, 22.], device=d)
        else:
            top, bot = torch.tensor([236, 238, 233.], device=d), torch.tensor([214, 217, 212.], device=d)
        k = (yy / zh)[..., None]
        bg = top * (1 - k) + bot * k
        rx = ((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - zh / 2) / (zh * 0.9)) ** 2
        self.bg = (bg * (1 - 0.18 * rx.clamp(0, 1))[..., None]).contiguous()
        del yy, xx, k, bg, rx
        self.cam = np.round(self.cam).astype(int)        # камера по целым пикселям: неподвижное — из «мира» как есть
        ys = np.array([p_[1] for p_ in b.pts])
        self.wy0 = int(min(self.cam.min(), ys.min())) - self.PV
        hw_ = int(max(self.cam.max() + zh, ys.max())) + self.PV - self.wy0
        self.Mw = torch.ones((hw_, W + 2 * self.PH, 1), device=d, dtype=torch.float16)
        self.Aw = torch.zeros((hw_, W + 2 * self.PH, 3), device=d, dtype=torch.float16)
        self.stamped = 0                                  # площадки по порядку ударов, уже лежащие в «мире»
        self.cv = torch.zeros((zh + 2 * self.PV, W + 2 * self.PH, 3), device=d, dtype=torch.float32)
        self.mid = self.cv[self.PV:self.PV + zh, self.PH:self.PH + W]
        self.pts = np.array(b.pts, np.float64)
        self.nrm = np.array(b.norm, np.float64)
        self.hit = np.array(b.hits, np.float64)
        self.colnp = np.array([COLS[i] for i in b.cols], np.float64)
        self.ar = torch.arange(self.S, device=d, dtype=torch.float32)
        self.trail: list[tuple[float, float]] = []
        self.tc = torch.tensor((255, 255, 255.) if dark else (230, 40, 50.), device=d)
        self.ball = torch.tensor((255, 255, 255.) if dark else (214, 26, 38.), device=d)
        self.glowc = torch.tensor((150, 190, 255.), device=d)

    def _put(self, M, A, x0: int, y0: int) -> None:
        """Окно (M, A) в холст с левым верхним углом (x0, y0) в координатах зоны: холст = холст·M + A."""
        X, Y = x0 + self.PH, y0 + self.PV
        h, w = M.shape[0], M.shape[1]
        if X < 0 or Y < 0 or X + w > self.cv.shape[1] or Y + h > self.cv.shape[0]:
            return
        reg = self.cv[Y:Y + h, X:X + w]
        reg.mul_(M).add_(A)

    def _tiles(self, sel: np.ndarray, t: float, cy: int, static: bool):
        """Окна площадок sel на момент t при камере cy → (M, A, ox, oy) в координатах зоны."""
        torch = self.torch
        S, h = self.S, self.S // 2
        pts, nrm = self.pts[sel], self.nrm[sel]
        if static:                                         # после удара всё затихло: без вспышки, толчка и круга
            age = np.full(len(sel), 10.0)
            appear = np.ones(len(sel))
        else:
            age = t - self.hit[sel]
            appear = np.clip((t + 0.9 - self.hit[sel]) / 0.25, 0, 1)
        on = age >= 0
        kick = np.where(on, np.exp(-np.clip(age, 0, None) * 14) * 9, 0)
        c_ = pts - nrm * (Bouncer.R + PT) - nrm * kick[:, None]
        flash = np.where(on, np.exp(-np.clip(age, 0, None) * 9), 0)
        col = self.colnp[sel] * (1 - 0.55 * flash[:, None]) + 255 * 0.55 * flash[:, None]
        ringk = np.where(on, np.clip((0.45 - age) / 0.45, 0, 1), 0)
        rad = np.clip(age, 0, None) * 260
        ox = np.clip(np.round(c_[:, 0]).astype(int) - h, -self.PH, W + self.PH - S)
        oy = np.round(c_[:, 1] - cy).astype(int) - h
        prm = np.stack([c_[:, 0] - ox, c_[:, 1] - cy - oy, nrm[:, 0], nrm[:, 1], appear, flash, ringk, rad,
                        pts[:, 0] - ox, pts[:, 1] - cy - oy, col[:, 0], col[:, 1], col[:, 2]], 1).astype(np.float32)
        q = torch.from_numpy(prm).to(self.d)
        cx, cyy, nx, ny, ap, fl, rk, rd, px, py = (q[:, k, None, None] for k in range(10))
        colt = q[:, None, None, 10:13]
        dx = self.ar[None, None, :] - cx
        dy = self.ar[None, :, None] - cyy
        u = dx * -ny + dy * nx
        v = dx * nx + dy * ny
        qx, qy = u.abs() - (PW - PR) * ap, v.abs() - (PT - PR)
        sd = torch.sqrt(qx.clamp(min=0) ** 2 + qy.clamp(min=0) ** 2) + torch.maximum(qx, qy).clamp(max=0) - PR
        a = ((0.5 - sd).clamp(0, 1) * ap)[..., None]
        pc = (colt * (1 + 0.18 * ((-v - (PT - 5)) / 4).clamp(0, 1)[..., None])).clamp(0, 255)
        if static:
            keep, A = 1 - a, pc * a
        else:
            rr = torch.sqrt((self.ar[None, None, :] - px) ** 2 + (self.ar[None, :, None] - py) ** 2)
            r_ = ((1 - ((rr - rd).abs() / 3).clamp(0, 1)) * rk * 0.7)[..., None]
            keep = (1 - a) * (1 - r_)
            A = pc * a * (1 - r_) + colt * r_
        if self.dark:                                      # неоновое свечение под площадкой
            glow = (torch.exp(-sd.clamp(min=0) / 16) * (0.35 + 0.65 * fl) * ap)[..., None] * colt * 0.55
            M, A = keep, A + glow * keep
        else:                                              # мягкая тень со сдвигом (12, 18)
            su = (dx - 12) * -ny + (dy - 18) * nx
            sv = (dx - 12) * nx + (dy - 18) * ny
            sqx, sqy = su.abs() - (PW - PR) * ap, sv.abs() - (PT - PR)
            ssd = torch.sqrt(sqx.clamp(min=0) ** 2 + sqy.clamp(min=0) ** 2) - PR
            M = (1 - (1 - (ssd / 16).clamp(0, 1)) * 0.22 * ap)[..., None] * keep
        return M, A, ox, oy

    def draw(self, i: int, img) -> None:
        """Кадр i зоны визуала → img (zh×W×3 float, вид на кадр)."""
        torch = self.torch
        t, cy = i / FPS, int(self.cam[i])
        # затихшие площадки (через 0,6 с после удара) — один раз в «мир»
        k1 = int(np.searchsorted(self.hit, t - 0.6, side="right"))
        if k1 > self.stamped:
            sel = np.arange(self.stamped, k1)
            M, A, ox, oy = self._tiles(sel, t, self.wy0, True)   # координаты «мира»: камера = wy0
            for j in range(len(sel)):
                X, Y = int(ox[j]) + self.PH, int(oy[j])
                if Y < 0 or Y + self.S > self.Mw.shape[0]:
                    continue
                mw, aw = self.Mw[Y:Y + self.S, X:X + self.S], self.Aw[Y:Y + self.S, X:X + self.S]
                aw.mul_(M[j]).add_(A[j])
                mw.mul_(M[j])
            self.stamped = k1
        self.mid.copy_(self.bg)
        r0 = cy - self.wy0
        self.mid.mul_(self.Mw[r0:r0 + self.zh, self.PH:self.PH + W]).add_(self.Aw[r0:r0 + self.zh, self.PH:self.PH + W])
        # живые площадки: появляются за 0,9 с до удара, после удара вспышка, толчок и круг 0,6 с
        ry = self.pts[:, 1] - cy
        idx = np.arange(len(self.hit))
        sel = np.nonzero((idx >= k1) & (self.hit < t + 0.9) & (ry > -150) & (ry < self.zh + 150))[0]
        if len(sel):
            M, A, ox, oy = self._tiles(sel, t, cy, False)
            for j in range(len(sel)):
                self._put(M[j], A[j], int(ox[j]), int(oy[j]))
        # след (пачкой) и шарик
        bx, by = float(self.P[i, 0]), float(self.P[i, 1] - cy)
        self.trail.append((bx, float(self.P[i, 1])))
        self.trail = self.trail[-7:]
        R = Bouncer.R
        tr = self.trail[:-1]
        if tr:
            k_ = len(tr)
            tx_ = np.array([p_[0] for p_ in tr])
            ty_ = np.array([p_[1] - cy for p_ in tr])
            x0 = np.round(tx_).astype(int) - 32
            y0 = np.round(ty_).astype(int) - 32
            prm = np.stack([tx_ - x0, ty_ - y0, R * (0.55 + 0.06 * np.arange(k_)), 0.10 + 0.05 * np.arange(k_)], 1)
            q = torch.from_numpy(prm.astype(np.float32)).to(self.d)
            a64 = self.ar[:64]
            rr = torch.sqrt((a64[None, None, :] - q[:, 0, None, None]) ** 2 + (a64[None, :, None] - q[:, 1, None, None]) ** 2)
            m = ((1 - (rr - q[:, 2, None, None]).clamp(0, 1)) * q[:, 3, None, None])[..., None]
            M, A = 1 - m, self.tc * m
            for j in range(k_):
                self._put(M[j], A[j], int(x0[j]), int(y0[j]))
        x0, y0 = int(round(bx)) - 80, int(round(by)) - 80
        a160 = self.ar[:160]
        lx = a160[None, :] + float(x0 - bx)
        ly = a160[:, None] + float(y0 - by)
        rr = torch.sqrt(lx ** 2 + ly ** 2)
        ma = (R + 0.5 - rr).clamp(0, 1)[..., None]
        shade = (1 - (torch.sqrt((lx + 7) ** 2 + (ly + 7) ** 2) / (R * 1.6)).clamp(0, 1))[..., None]
        bc = self.ball * (0.78 + 0.22 * shade) + 255 * shade ** 6 * 0.9
        if not self.dark:
            srr = torch.sqrt((lx - 10) ** 2 + (ly - 16) ** 2)
            M = (1 - (1 - ((srr - R) / 10).clamp(0, 1)) * 0.25)[..., None] * (1 - ma)
            A = bc * ma
        else:
            M = 1 - ma
            A = (torch.exp(-(rr - R).clamp(min=0) / 14) * 0.6)[..., None] * self.glowc * (1 - ma) + bc * ma
        self._put(M, A, x0, y0)
        img.copy_(self.mid)
        if t >= self.win_t:                                # ответ: короткая вспышка
            fl_ = max(0.0, 1 - (t - self.win_t) / 0.35) * 0.35
            if fl_ > 0:
                img.mul_(1 - fl_).add_(255 * fl_)


# ---------------------------------------------------------------- игра (ряды): распаковка на видеокарте, по кадру
class GameStream:
    """Кадры слоёв игры подряд: hevc_cuvid -crop -resize → обычная память, читаются по кадру (следующий слой
    открывается заранее). Короче нужного — держим последний кадр."""

    def __init__(self, src: str, parts: list[tuple[float, int]], w: int, h: int):
        self.src, self.parts, self.w, self.h = src, parts, w, h
        self.fb = w * h * 3
        self.k, self.left, self.last = -1, 0, None
        self.procs: dict[int, subprocess.Popen] = {}
        self._open(0)

    def _open(self, k: int) -> None:
        if k >= len(self.parts) or k in self.procs:
            return
        ss, n = self.parts[k]
        top, bot = GAME_CROP[0], 1920 - GAME_CROP[1]
        cmd = ["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-surfaces", "8", "-crop", f"{top}x{bot}x0x0",
               "-resize", f"{self.w}x{self.h}", "-ss", f"{ss:.3f}", "-i", str(ROOT / self.src), "-vf", f"fps={FPS}",
               "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.procs[k] = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.fb * 2)

    def next(self) -> np.ndarray:
        while self.left == 0 and self.k + 1 < len(self.parts):
            self.k += 1
            self.left = self.parts[self.k][1]
            self._open(self.k)
            self._open(self.k + 1)
        if self.left == 0:
            return self.last
        self.left -= 1
        p = self.procs[self.k]
        buf = p.stdout.read(self.fb)
        if buf and len(buf) == self.fb:
            self.last = np.frombuffer(bytearray(buf), np.uint8).reshape(self.h, self.w, 3)
        elif self.last is None:
            raise RuntimeError(f"игра {self.src}: нет кадров")
        return self.last

    def close(self) -> None:
        for p in self.procs.values():
            try:
                p.kill()
                p.wait(5)
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------- план одного ролика
def make_job(r: dict, tag: str, mode: str, seed, n_layers: int | None = None) -> dict | None:
    rng = random.Random(seed)
    L = r["layers"]
    nl = min(len(L), n_layers or rng.choice((3, 4, 4, 5)))
    if nl < 2:
        return None
    d1 = rng.uniform(3.2, 3.6)
    dk = [d1] + [rng.uniform(2.3, 2.7) for _ in range(nl - 1)]
    off = np.cumsum([0] + dk[:-1])
    for k in range(nl):                               # каждый слой должен звучать столько, сколько нужно со сдвигом
        if L[k]["b"] - L[k]["a"] < off[k] + dk[k] + 0.3:
            nl = k
            break
    if nl < 2:
        return None
    dk, off = dk[:nl], off[:nl]
    hooks = list(HOOKS)
    if r["decade"] != "80s":
        hooks = hooks[:2]
    if tag in ("tt", "ig") and not r.get("key"):
        return None                                   # нет оригинала для ответа
    return dict(clip=r["clip"], src=r["src"], t0=r["t0"], song=title_of(r), key=r.get("key"), layers=L[:nl],
                dk=[round(x, 3) for x in dk], off=[round(float(x), 3) for x in off], hook=rng.choice(hooks),
                mode=mode, tag=tag, seed=rng.randrange(1 << 30), ans=rng.uniform(3.6, 4.0))


# ---------------------------------------------------------------- сборка
def yuv420(fr):
    """Кадр H×W×3 (0–255) → байты yuv420p BT.709 (ограниченный диапазон) на видеокарте."""
    import torch
    fr = fr.clamp(0, 255)
    y = fr[..., 0] * 0.2126 + fr[..., 1] * 0.7152 + fr[..., 2] * 0.0722
    Y = (16 + y * (219 / 255)).round_().to(torch.uint8)
    rs = fr.view(H // 2, 2, W // 2, 2, 3).mean((1, 3))
    ys = rs[..., 0] * 0.2126 + rs[..., 1] * 0.7152 + rs[..., 2] * 0.0722
    U = (128 + (rs[..., 2] - ys) * (224 / 255 / 1.8556)).round_().clamp_(0, 255).to(torch.uint8)
    V = (128 + (rs[..., 0] - ys) * (224 / 255 / 1.5748)).round_().clamp_(0, 255).to(torch.uint8)
    return torch.cat([Y.reshape(-1), U.reshape(-1), V.reshape(-1)])


def overlay_t(im: Image.Image):
    """Слой текста → только его прямоугольник на видеокарте (смешиваем не весь кадр)."""
    import torch
    x0, y0, x1, y1 = im.getbbox()
    a = torch.from_numpy(np.asarray(im.crop((x0, y0, x1, y1)), np.float32).copy()).to(dev())
    return x0, y0, a[..., :3].contiguous(), (a[..., 3:4] / 255).contiguous()


def build(job: dict, dest: Path) -> None:
    import queue
    import threading

    import torch
    d = dev()
    rng = random.Random(job["seed"] + 5)
    nl = len(job["layers"])
    # --- звук: слой k со сдвигом на прошедшее время (в игре каждый слой играет отрывок с начала, лаг 0) → песня идёт дальше
    parts, starts = [], []
    for k, Lk in enumerate(job["layers"]):
        ss = Lk["a"] + job["off"][k]
        parts.append(read_audio(job["src"], ss, job["dk"][k] + 0.03))
        starts.append(ss)
    T_game = sum(job["dk"])
    if job["tag"] == "yt":                            # ютуб: без оригинала — звучит игра (все слои)
        ans = read_audio(job["src"], starts[-1] + job["dk"][-1], job["ans"] + 0.03)
    else:
        o = origs()[job["key"]]
        ans = read_audio(o["file"], max(0.0, (o.get("hook") or o.get("dur", 30) * 0.3) - 0.25), job["ans"] + 0.03)
    au = xjoin(parts + [ans])
    T = T_game + job["ans"]
    n = int(round(T * FPS))
    au = au[:int(round(T * SR))]
    fo = int(0.35 * SR)
    au[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = np.clip(au * 10 ** ((-14.0 - B25.lufs(au)) / 20), -0.98, 0.98)
    wav = LOCAL / "tmp" / f"{dest.stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- удары для шарика: по готовой дорожке игры + по ответу
    hits = onsets(au[:int(T_game * SR)]) + [T_game + t for t in onsets(au[int(T_game * SR):])][:12]
    hits = [x for x in hits if x > 0.25]
    lv_starts = list(np.cumsum([0] + job["dk"][:-1]))
    dark = job["mode"] == "B"
    gw = 800
    gh = round((GAME_CROP[1] - GAME_CROP[0]) * gw / 888 / 2) * 2
    if job["mode"] == "A":                            # визуал сверху, игра снизу
        zy, zh, gx, gy, bg_low, ball_y = 0, 956, (W - gw) // 2, 964, (14, 20, 48), 720
    else:                                             # игра сверху, визуал снизу
        gx, gy, zy, zh, bg_low, ball_y = (W - gw) // 2, 384, 1074, 846, (14, 18, 44), 270
    # --- тексты (проверка безопасной зоны)
    hk, hb = text_box(HOOKS[job["hook"]], 56, 214)
    cta, _ = text_box(CTA, 56, 214)
    names = [Lk["name"] if k == 0 else f"+ {Lk['name']}" for k, Lk in enumerate(job["layers"])]
    bar_y = hb + 24 if job["mode"] == "A" else gy + gh + 22
    bars = [level_bar(k + 1, nl, f"{names[k]} · {DIFF[min(k, 5)]}", dark, bar_y) for k in range(nl)]
    card = answer_card(job["song"], gy + gh // 2 - 130, dark)
    for im in [hk, cta, *bars, card]:
        if bad := check_overlay(im):
            raise RuntimeError(f"{dest.name}: текст вне безопасной зоны {bad}")
    hk_t, cta_t, card_t = overlay_t(hk), overlay_t(cta), overlay_t(card)
    bar_t = [overlay_t(x) for x in bars]
    vis = Visual(Bouncer(hits, lv_starts, rng, W, 150, 930), T, zh, dark, ball_y, T_game)
    gs = GameStream(job["src"], [(starts[k], int(round(job["dk"][k] * FPS))) for k in range(nl)], gw, gh)
    base = torch.empty((H, W, 3), device=d, dtype=torch.float32)
    base[:] = torch.tensor(bg_low, device=d, dtype=torch.float32)
    yy, xx = torch.meshgrid(torch.arange(gh, device=d), torch.arange(gw, device=d), indexing="ij")
    rad = 30
    cx_ = torch.clamp(torch.minimum(xx - rad, gw - 1 - rad - xx), max=0).float()
    cy_ = torch.clamp(torch.minimum(yy - rad, gh - 1 - rad - yy), max=0).float()
    gmask = (rad + 0.5 - torch.sqrt(cx_ ** 2 + cy_ ** 2)).clamp(0, 1)[..., None]
    del yy, xx, cx_, cy_
    lvl_at = np.searchsorted(np.array(lv_starts), np.arange(n) / FPS, side="right") - 1
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav),
           "-map", "0:v", "-map", "1:a", *G.NVENC, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-shortest", *G.CLEAN, str(part)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    qw: queue.Queue = queue.Queue(maxsize=6)
    werr: list = []

    def writer():                                     # запись в ffmpeg параллельно со счётом следующего кадра
        try:
            while (b_ := qw.get()) is not None:
                pr.stdin.write(memoryview(b_))
        except Exception as e:  # noqa: BLE001        кодировщик упал → не держать очередь (иначе сборка виснет)
            werr.append(e)
            while qw.get() is not None:
                pass
    th = threading.Thread(target=writer, daemon=True)
    th.start()

    def stuck():                                      # 150 с на ролик (обычно 10–40): зависший ffmpeg — убить, пересобрать
        werr.append(TimeoutError("сборка > 150 с"))
        gs.close()
        pr.kill()
    wd = threading.Timer(150, stuck)
    wd.daemon = True
    wd.start()
    try:
        fr = torch.empty((H, W, 3), device=d, dtype=torch.float32)
        for i in range(n):
            if i % 30 == 0 and (werr or pr.poll() is not None):
                raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
            t = i / FPS
            fr.copy_(base)
            vis.draw(i, fr[zy:zy + zh])
            g = torch.from_numpy(gs.next()).to(d).float()
            if t >= T_game:                           # под ответом игра темнее
                g.mul_(0.35)
            reg = fr[gy:gy + gh, gx:gx + gw]
            reg.mul_(1 - gmask).add_(g * gmask)
            for x0, y0, rgb, a in ([hk_t, bar_t[int(lvl_at[i])]] if t < T_game else [cta_t, card_t]):
                r_ = fr[y0:y0 + rgb.shape[0], x0:x0 + rgb.shape[1]]
                r_.mul_(1 - a).add_(rgb * a)
            qw.put(yuv420(fr).cpu().numpy())
        qw.put(None)
        th.join()
        if werr:
            raise RuntimeError(f"{dest.name}: кодировщик остановился {werr[:1]}")
        pr.stdin.close()
        if pr.wait() != 0:
            raise RuntimeError(f"{dest.name}: ffmpeg {pr.returncode}")
    except BaseException:
        pr.kill()                                     # сначала убить: запись падает, поток дочищает очередь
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
        gs.close()
        wav.unlink(missing_ok=True)
        del vis, base, gmask
        hw.empty_cache()
    if bad := G.bad_frames(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    part.replace(dest)


# ---------------------------------------------------------------- тесты / партия
def pool(tag: str) -> list[dict]:
    """Раунды, где получается ≥ 3 уровня (для TT — ещё и оригинал для ответа)."""
    out = []
    for r in sorted(rounds(), key=lambda r: (r["clip"], r["t0"])):
        if tag in ("tt", "ig") and not r.get("key"):
            continue
        j = make_job(r, tag, "A", "probe", n_layers=3)
        if j and len(j["layers"]) >= 3:
            out.append(r)
    return out


def plan() -> list[dict]:
    """Все строки обеих площадок (одинаково на ПК и ноутбуке): песни по кругу, A/B через одну, остальное — сид строки."""
    rows = []
    for tag in ("tt", "yt"):
        pl = pool(tag)
        for nn in range(COUNTS[tag]):
            for tr in range(len(pl)):
                r = pl[(nn * 7 + tr) % len(pl)] if len(pl) % 7 else pl[(nn + tr) % len(pl)]
                j = make_job(r, tag, "AB"[nn % 2], f"2189-{tag}-{nn}-{tr}")
                if j and len(j["layers"]) >= 3:
                    rows.append(dict(j, n=nn, plat=tag.upper()))
                    break
    return rows


def out_path(v: dict) -> Path:
    i = v["n"] // CHUNK + 1
    size = min(CHUNK, min(UPTO, COUNTS[v["tag"]]) - (i - 1) * CHUNK)
    return ROOT / "output" / f"{ID}_bandle_{v['plat']}_{size}_p{i}" / f"{ID}_bandle_{v['tag']}_{v['n'] + 1:04d}_1.mp4"


def batch(jobs: int, reverse: bool, procs: int = 1) -> int:
    from concurrent.futures import ThreadPoolExecutor

    from core.farm_node import Claims, Progress
    rows = [v for v in plan() if v["n"] < UPTO]
    cl = Claims(WORK / "claims")
    prog = Progress("build_2189_bandle.py")
    kids = []
    for k in range(procs - 1):                       # остальные процессы — те же заявки, свой Python
        lg = (LOCAL / f"proc{k + 1}.log").open("a", encoding="utf-8")
        kids.append(subprocess.Popen([sys.executable, "-X", "utf8", "-u", str(Path(__file__).resolve()), "--batch",
                                      "--upto", str(UPTO), "--jobs", str(jobs)] + (["--reverse"] if reverse else []),
                                     cwd=ROOT, stdout=lg, stderr=subprocess.STDOUT))
    made, t0 = [0], time.time()
    print(f"строк {len(rows)}: TT {sum(v['tag'] == 'tt' for v in rows)}, YT {sum(v['tag'] == 'yt' for v in rows)}; "
          f"песен TT {len(pool('tt'))}, YT {len(pool('yt'))}; torch {dev()}", flush=True)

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
                v = dict(v, seed=v["seed"] + 1000 * (att + 1))
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2189 Bandle «угадай по барабанам»: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    for kp in kids:
        kp.wait()
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def test(only: int = 0) -> int:
    rr = rounds()
    print(f"раундов с 2+ слоями: {len(rr)}; с оригиналом: {sum(1 for r in rr if r['key'])}; "
          f"с 3+ уровнями TT {len(pool('tt'))}, YT {len(pool('yt'))}")
    pool_ = sorted([r for r in rr if r["key"] and len(r["layers"]) >= 3], key=lambda r: -len(r["layers"]))
    seen, pick = set(), []
    for r in pool_:
        if r["key"] not in seen:
            seen.add(r["key"])
            pick.append(r)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for r in pick:
        i = len(jobs)
        if i == 6:
            break
        j = make_job(r, ("tt", "yt", "tt", "tt", "yt", "tt")[i], "AB"[i % 2], 2189 + i * 17, n_layers=5)
        if j and len(j["layers"]) >= 3:
            jobs.append(j)
    if only:
        jobs = jobs[:only]
        out = WORK / "speed"
        out.mkdir(parents=True, exist_ok=True)
    else:
        for f in out.glob("2189_test_*.mp4"):
            f.unlink()
    t0 = time.time()
    for i, j in enumerate(jobs):
        nm = re.sub(r"[^a-z0-9]+", "_", j["song"].lower())[:28]
        dest = out / f"2189_test_{i + 1}_{j['mode']}_{nm}_{j['tag']}.mp4"
        t1 = time.time()
        build(j, dest)
        print(f"{dest.name}: {len(j['layers'])} сл., {sum(j['dk']) + j['ans']:.1f} с, {time.time() - t1:.1f} с сборки", flush=True)
    print(f"готово за {time.time() - t0:.0f} с")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--speed", type=int, default=0, help="замер: собрать N тестов в _work/2189/speed")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--procs", type=int, default=1, help="столько процессов по --jobs потоков (заявки общие)")
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--upto", type=int, default=1000, help="первые N на площадку TT/YT (остальное — потом)")
    a = ap.parse_args()
    global UPTO
    UPTO = a.upto
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test or a.speed:
        return test(a.speed)
    if a.batch:
        return batch(a.jobs, a.reverse, a.procs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
