#!/usr/bin/env python3
"""
1626 June's Journey (ночь 18→19.11): 1000 TT + 1000 YT по 7 с, папки по 250 (8 папок), схожесть 0–1 %.

Реф (@spencer.wade17 7709102993102163214, downloads/night_1118/refs/1626_ref.mp4) — это наш June's Journey 4 в версии
7 с (build_jj4.py + trim_jj4_7s.py): 9:16, картинка игры 16:9 1080×608 на всю ширину (y 656), 2 с на скриншот
(появление 0.5 с от 35 % яркости, 1 с держится, уход 0.5 с до 35 %), 3 полных + 4-й появляется, подпись Cormorant
поверх игры по центру, «June’s journey btw» под картинкой с 6.0 с (появление 0.2 с), звук рефа JJ4 со своим тоном.

«Фотографии максимально меняем»: у каждого слайда своё окно скриншота (зум 1.0–1.7 — разные части сцены, при
зуме > 1.35 без нижней панели предметов), свой цвет (яркость, тепло, насыщенность) и своё мягкое «поле света»
(±4–6 % волнами и по клеткам сетки отпечатка). Пул — 30 одобренных юзером скриншотов JJ4 (без пляжа, c005, c022):
новых чистых видов в записях уровней нет (pool_cands.py: 24 вида, все уже в пуле или с окнами наград/диалогов).
Ёмкость (output/_work/1626_jj/capacity.py): зум до 1.35 — ~10 тыс. различимых слайдов, до 1.7 — ~20 тыс. (нужно ~8 тыс.
новых + 1.6 тыс. сданных JJ4).

Рецепт build_inspoy_moveon_v2.py / build_skinive10.py:
- скриншоты загружены в видеокарту один раз; выбор окна — прогноз отпечатков пачкой (roi_align) против банка
  (сданные JJ 2/3/4/5 каждый кадр + принятые) и роликов «в работе» у соседних потоков;
- кадры склеивает torch на видеокарте, точные отпечатки всех кадров ДО кодирования (≤ 2 кадров ближе 42 бит);
- в ffmpeg — сырые кадры yuv420p только полосы y 640–1408 (остальное — pad чёрным), NVENC;
- одна распаковка готового (-hwaccel cuda): серые 1/8 → покадровая сверка с планом, RGB полосы → bad_frames,
  17×16 полосы 656–1264 → отпечатки; принимается при ≤ 2 кадрах ближе 40 бит к банку в обе стороны (прямые и зеркальные);
- две машины: заявки core/farm_node.Claims, общий банк acc/*.npy под acc/.bank.lock, промежуточные — local_dir.

  python build_1626_jj.py --test 6                       # → output/_work/1626_jj/test (+ QA-лист)
  python build_1626_jj.py --tt 1000 --yt 1000 --jobs 8   # партия (ПК); ноутбук — та же команда через farm_jobs.py
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_jj4 as J  # noqa: E402
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

ID = 1687
W, H, FPS = 1080, 1920, 30
TOTAL = 7.0
NF = 210
SF, FADE, KMIN = 60, 15, 0.35                         # 2 с на слайд, появление/уход 0.5 с, до 35 % яркости
NS = 4                                                 # 3 полных слайда + 4-й появляется (как реф)
BW, BH, BY = 1080, 608, 656                            # картинка игры 16:9 на всю ширину
STRIP = (BY, BY + BH)
R0, R1 = 640, 1408                                     # в ffmpeg идёт только эта полоса (картинка + подпись + btw)
BTW_T = 6.0
SW_, SH_ = 2340, 1080
ZMIN, ZMAX, Z_HUD = 1.0, float(os.environ.get("JJ_ZMAX", "1.7")), 1.35                     # при зуме > Z_HUD окно выше панели предметов (y ≤ 990)
HUD_Y = 990
THR = 40
# итоговая проверка (check_uniq_allframes) считает в паре кадры ОБОИХ роликов: ≤ 1 кадра с каждой стороны → ≤ 2 из 210
# = 0,95 % (при 2 было бы до 4 = 1,9 %)
ACC_MAX = int(os.environ.get("JJ_ACC_MAX", "1"))
THR_PRED, THR_PRE = 45, 42                             # прогноз окна / точные кадры до кодирования (сжатие ±1–4 бита)
DIMS = (KMIN, 0.6, 1.0)
Q8 = 8
CAP = ["rare aesthetic:", "2000s hidden objects games"]     # слова рефа; перенос — по смыслу (feedback-logical-line-breaks)
BTW = "June’s journey btw"
AUDIO = J.AUDIO                                       # звук рефа JJ4 (−14 LUFS), тон у каждого ролика свой

WORK = ROOT / "output" / "_work" / "1687_jj"
ACC = WORK / "acc"
OLD_BANK = ROOT / "output" / "_work" / "1626_jj" / "old_bank.npz"   # каждый кадр JJ 2/3/4/5 (old_bank.py)
OLD_ACC = ROOT / "output" / "_work" / "1626_jj" / "acc"              # + все 2000 сданных 1626 (тот же «rare aesthetic»)
JOBS_DIR = NODE.local_dir(WORK / "jobs")
POOL = J.POOL
GDEV = HW.device()
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("JJ_GPU_SEM", "1" if GDEV == "xpu" else "3")))
BANK_LOCK = threading.Lock()


def out_dir(tag: str, n: int) -> Path:
    return ROOT / "output" / f"{ID}_junes_journey_{tag.upper()}_250_p{(n - 1) // 250 + 1}"


def vname(tag: str, n: int) -> str:
    return f"junes_journey_{tag}_{n:04d}_{ID}.mp4"


_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


# ---------------- текст ----------------
def base_px() -> int:
    """Самая длинная строка = 70 % ширины картинки (в рефе первая строка ≈ 72 %)."""
    longest = max(CAP, key=lambda s: J._font(80).getlength(s))
    for px in range(40, 160):
        if J._font(px).getlength(longest) > 0.70 * BW:
            return px - 1
    return 72


PX0 = base_px()
PXS = [PX0 - k for k in range(4)]
CYS = [BY + BH // 2 + d for d in (-12, -6, 0, 6, 12)]
BYS = [BY + BH + 70 + d for d in (-6, 0, 6)]


class Texts:
    """Слои подписи и btw для всех размеров/высот — на видеокарте (rgb 0..1, альфа), строки в полосе R0..R1."""

    def __init__(self):
        self.cap, self.btw, self.cap_low = {}, {}, {}
        for px in PXS:
            for cy in CYS:
                im = J.text_layer(CAP, px, cy)
                v = check_overlay(im)
                if v:
                    raise SystemExit(f"подпись {px}px cy {cy} вне безопасной зоны: {v}")
                self.cap[(px, cy)] = self._t(im)
                a = np.asarray(im.crop((0, BY, W, BY + BH)).resize((272, 256), Image.BOX), np.float32)
                al = a[..., 3] / 255
                lum = (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2])   # BOX премультипл. не нужен: текст белый
                self.cap_low[(px, cy)] = (torch.tensor(al, device=GDEV), torch.tensor(lum * al, device=GDEV))
            for by in BYS:
                im = J.text_layer([BTW], int(px * 0.82), by)
                v = check_overlay(im)
                if v:
                    raise SystemExit(f"btw вне безопасной зоны: {v}")
                self.btw[(px, by)] = self._t(im)

    @staticmethod
    def _t(im: Image.Image):
        a = np.asarray(im, np.float32)
        rows = np.nonzero(a[..., 3].max(1))[0]
        y0, y1 = int(rows[0]) // 2 * 2, (int(rows[-1]) + 2) // 2 * 2
        assert R0 <= y0 and y1 <= R1, (y0, y1)
        rgb = torch.tensor(a[y0:y1, :, :3] / 255, device=GDEV).permute(2, 0, 1).contiguous()
        al = torch.tensor(a[y0:y1, :, 3] / 255, device=GDEV)[None]
        return y0 - R0, y1 - R0, rgb, al


# ---------------- скриншоты на видеокарте ----------------
class Stills:
    def __init__(self):
        self.full, self.half = [], []
        for p, _, _ in POOL:
            im = Image.open(p).convert("RGB")
            assert im.size == (SW_, SH_), (p, im.size)
            self.full.append(torch.from_numpy(np.asarray(im).copy()).to(GDEV).permute(2, 0, 1).contiguous())  # uint8
            hf = np.asarray(im.resize((SW_ // 2, SH_ // 2), Image.BOX), np.float32) / 255
            self.half.append(torch.from_numpy(hf).to(GDEV).permute(2, 0, 1)[None].contiguous())


def rand_window(rng: random.Random, i: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = POOL[i][2]
    zmin = max(ZMIN, SH_ / (y1 - y0), SH_ * BW / BH / (x1 - x0))
    z = rng.uniform(zmin, ZMAX)
    h = int(SH_ / z) // 2 * 2
    w = min(int(h * BW / BH) // 2 * 2, (x1 - x0) // 2 * 2)
    yb = y1 if z <= Z_HUD else min(y1, HUD_Y)
    if yb - y0 < h:
        yb = y1
    x = rng.randint(x0 // 2, (x1 - w) // 2) * 2
    y = rng.randint(y0 // 2, (yb - h) // 2) * 2
    return (x, y, w, h)


def motion_window(rng: random.Random, i: int, w0: tuple) -> tuple[int, int, int, int]:
    """20.11 (1687, «можно динамики добавить»): конечное окно слайда — зум внутрь/наружу на 6–14 % + сдвиг до 5 %,
    в границах чистой части скриншота (и выше панели предметов при крупном зуме)."""
    x0, y0, x1, y1 = POOL[i][2]
    x, y, w, h = w0
    for _ in range(40):
        k = rng.uniform(0.86, 0.94) if rng.random() < 0.6 else rng.uniform(1.06, 1.14)
        h2 = int(h * k) // 2 * 2
        w2 = int(h2 * BW / BH) // 2 * 2
        if w2 > x1 - x0 or h2 > y1 - y0 or h2 < SH_ / ZMAX * 0.92:
            continue
        cx = x + w / 2 + rng.uniform(-0.05, 0.05) * w
        cy = y + h / 2 + rng.uniform(-0.05, 0.05) * h
        z2 = SH_ / h2
        yb = y1 if z2 <= Z_HUD else min(y1, HUD_Y)
        if yb - y0 < h2:
            yb = y1
        nx = int(min(max(cx - w2 / 2, x0), x1 - w2)) // 2 * 2
        ny = int(min(max(cy - h2 / 2, y0), yb - h2)) // 2 * 2
        return (nx, ny, w2, h2)
    return tuple(w0)


def ease(u: float) -> float:
    return u * u * (3 - 2 * u)


def win_at(sl: dict, u: float) -> tuple:
    a, b = sl["win"], sl.get("win1", sl["win"])
    e = ease(u)
    return tuple(a[k] + (b[k] - a[k]) * e for k in range(4))


def field_params(rng: random.Random) -> dict:
    return dict(seed=rng.randrange(2 ** 31), amp=round(rng.uniform(0.04, 0.06), 4))


def light_field(fp: dict, hw: tuple[int, int]) -> torch.Tensor:
    """Мягкое поле света на картинке (1 ± amp): волны + клетки сетки отпечатка 16×17 (плавно). hw — размер."""
    rng = random.Random(fp["seed"])
    gh, gw = 64, 114
    y = torch.linspace(0, 1, gh)[:, None]
    x = torch.linspace(0, 1, gw)[None, :]
    ph = rng.uniform(0, 6.28) + y * rng.uniform(-5, 5)
    wave = (0.6 * torch.sin(2 * math.pi * rng.uniform(0.8, 2.2) * x + ph)
            + 0.4 * torch.sin(2 * math.pi * rng.uniform(1.5, 3.5) * x + ph * 1.7 + rng.uniform(0, 6.28)))
    g = torch.Generator().manual_seed(fp["seed"])
    cells = torch.rand((1, 1, 16, 17), generator=g) * 2 - 1
    cells = TF.interpolate(cells, size=(gh, gw), mode="bicubic", align_corners=False)[0, 0].clamp(-1, 1)
    v = (0.45 * wave + 0.55 * cells)[None, None]
    v = TF.interpolate(v.to(GDEV), size=hw, mode="bilinear", align_corners=False)[0]
    return 1 + fp["amp"] * v


def grade(x: torch.Tensor, gr: dict) -> torch.Tensor:
    """x 3×h×w (или n×3×h×w) 0..1: насыщенность, яркость, тепло."""
    L = 0.2126 * x[..., 0:1, :, :] + 0.7152 * x[..., 1:2, :, :] + 0.0722 * x[..., 2:3, :, :]
    x = L + (x - L) * gr["sat"]
    g = torch.tensor([gr["br"] * (1 + gr["warm"]), gr["br"], gr["br"] * (1 - gr["warm"])], device=x.device)
    shape = [1] * x.dim()
    shape[-3] = 3
    return (x * g.view(shape)).clamp(0, 1)


def grade_params(rng: random.Random) -> dict:
    return dict(br=round(rng.uniform(0.95, 1.06), 4), warm=round(rng.uniform(-0.035, 0.035), 4),
                sat=round(rng.uniform(0.92, 1.14), 4))


# ---------------- огибающая ----------------
def env(fs: int) -> float:
    e = min(1.0, (fs + 0.5) / FADE, (SF - fs - 0.5) / FADE)
    e = e * e * (3 - 2 * e)
    return KMIN + (1 - KMIN) * e


def frame_keys() -> list[tuple[int, float, float]]:
    """Кадр → (слайд, яркость, btw)."""
    out = []
    for f in range(NF):
        s, fs = divmod(f, SF)
        t = f / FPS
        bt = min(1.0, max(0.0, (t - BTW_T) / 0.2))          # как fade 0.2 с от 6.0 с в рефе
        out.append((s, fs, round(env(fs), 5), round(bt, 4)))
    return out


KEYS = frame_keys()


# ---------------- банк (видеокарта) ----------------
class Bank:
    """Прямые отпечатки ±1 (half) всех кадров: сданные JJ + принятые. Запрос — прямые и зеркальные кадры кандидата.
    Место выделяется ОДИН раз (cap строк) и заполняется кусками ≤ 64 МБ: 18.11 22:43 повторный запуск с 1993
    готовыми склеивал банк torch.cat-ом ~60 раз (150→360 МБ) — кэш видеопамяти дорос до 8 ГБ, всё встало."""
    CH = 131072                                          # строк в куске: 131072 × 256 × 2 Б = 64 МБ

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.n = 0

    @property
    def t(self) -> torch.Tensor:
        return self.buf[:self.n]

    def add(self, h01: np.ndarray) -> None:
        """h01 (n, 256) 0/1 — прямые."""
        h01 = np.asarray(h01)
        k = len(h01)
        if self.n + k > len(self.buf):                   # редко: запас кончился — один раз шире
            nb = torch.empty((max(int(len(self.buf) * 1.25), self.n + k), 256), dtype=BDT, device=GDEV)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            self.buf = nb
            HW.empty_cache()
        for i in range(0, k, self.CH):
            c = torch.from_numpy(h01[i:i + self.CH].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.n += k

    def flush(self) -> None:
        pass


def bits_t(cells: torch.Tensor) -> torch.Tensor:
    """Клетки (N,16,17) → ±1 (2N,256): прямые, затем зеркальные."""
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return torch.cat([h, m]).to(BDT) * 2 - 1


def min_dist(q: torch.Tensor, banks: list[torch.Tensor]) -> torch.Tensor:
    """q (2n,256) ±1 (прямые+зеркальные) → ближайший чужой кадр каждого из n, бит."""
    n = len(q) // 2
    mx = torch.full((len(q),), -256.0, device=GDEV, dtype=q.dtype)
    with torch.no_grad():
        for b in banks:
            for i in range(0, len(b), 65536):                  # скалярное ±1 — целое ≤ 256, half хранит точно
                mx = torch.maximum(mx, (q @ b[i:i + 65536].T).max(1).values)
    best = (256 - mx.float()) / 2
    return torch.minimum(best[:n], best[n:])


def near_count(q: torch.Tensor, banks: list[torch.Tensor], thr: int) -> tuple[int, torch.Tensor]:
    """Кадров кандидата ближе thr (маска n) и кадров банка рядом с кандидатом — максимум (обе стороны)."""
    n = len(q) // 2
    hit = torch.zeros(n, dtype=torch.bool, device=GDEV)
    rev = 0
    with torch.no_grad():
        for b in banks:
            for i in range(0, len(b), 65536):                  # 420 × 65536 × 2 Б ≈ 55 МБ
                m = (q @ b[i:i + 65536].T) >= 256 - 2 * thr
                hit |= m[:n].any(1) | m[n:].any(1)
                rev += int(m.any(0).sum())
    return max(int(hit.sum()), rev), hit


# ---------------- план ----------------
def pick_stills(rng: random.Random, use: dict) -> list[int]:
    for _ in range(300):
        seq: list[int] = []
        lv: dict = {}
        ok = True
        for _s in range(NS):
            cand = [i for i in range(len(POOL)) if i not in seq and lv.get(POOL[i][1], 0) < 2
                    and (not seq or POOL[seq[-1]][1] != POOL[i][1])]
            if not cand:
                ok = False
                break
            m = min(use.get(i, 0) for i in cand)
            cand = [i for i in cand if use.get(i, 0) <= m + 2]
            i = rng.choice(cand)
            seq.append(i)
            lv[POOL[i][1]] = lv.get(POOL[i][1], 0) + 1
        if ok:
            return seq
    raise RuntimeError("не собрать 4 скриншота")


def pred_cells(ctx, i: int, wins: list[tuple], gr: dict, fp: dict, cap_key: tuple) -> torch.Tensor:
    """Окна скриншота i → клетки 16×17 полосы для уровней яркости DIMS: (len(wins)*len(DIMS), 16, 17), 0..255."""
    img = ctx.S.half[i]
    bx = torch.tensor([[0, x / 2, y / 2, (x + w) / 2, (y + h) / 2] for x, y, w, h in wins], dtype=torch.float32,
                      device=GDEV)
    b = roi_align(img, bx, (256, 272), spatial_scale=1.0, sampling_ratio=2, aligned=True)   # n,3,256,272
    b = grade(b, gr) * light_field(fp, (256, 272))[None]
    Y = (0.2126 * b[:, 0] + 0.7152 * b[:, 1] + 0.0722 * b[:, 2]).clamp(0, 1) * 255
    al, ca = ctx.T.cap_low[cap_key]
    fr = torch.stack([Y * k * (1 - al) + ca for k in DIMS], 1)              # n,d,256,272
    cells = TF.avg_pool2d(fr.reshape(-1, 1, 256, 272), 16)[:, 0]            # n*d,16,17
    return cells


def plan_video(ctx, rng: random.Random, key: str) -> dict:
    px, cy, by = rng.choice(PXS), rng.choice(CYS), rng.choice(BYS)
    pl = dict(px=px, cy=cy, by=by, pitch=round(rng.uniform(0.96, 1.0), 4), slides=[])
    seq = pick_stills(rng, ctx.use)
    tries = int(os.environ.get("JJ_TRIES", "48"))
    banks = ctx.banks(exclude=key)
    for s in range(NS):
        cands = [seq[s]] + [i for i in rng.sample(range(len(POOL)), len(POOL))
                            if i not in seq and POOL[i][1] != (POOL[seq[s - 1]][1] if s else -1)
                            and (s == NS - 1 or POOL[i][1] != POOL[seq[s + 1]][1])]
        chosen = None
        for i in cands[:6]:
            gr, fp = grade_params(rng), field_params(rng)
            wins0 = [rand_window(rng, i) for _ in range(tries)]
            wins1 = [motion_window(rng, i, w) for w in wins0]
            mids = [tuple(int(round((a + b) / 4)) * 2 for a, b in zip(w0, w1)) for w0, w1 in zip(wins0, wins1)]
            cells = pred_cells(ctx, i, wins0 + mids + wins1, gr, fp, (px, cy))
            d = min_dist(bits_t(cells), banks).reshape(3, len(wins0), len(DIMS)).amin(dim=(0, 2))
            ok = torch.nonzero(d > THR_PRED).flatten().tolist()
            if ok:
                k = rng.choice(ok)
                chosen = dict(i=i, win=list(wins0[k]), win1=list(wins1[k]), grade=gr, field=fp,
                              pred=round(float(d[k]), 1))
                seq[s] = i
                break
        if chosen is None:
            raise LookupError(f"слайд {s}: нет окна дальше {THR_PRED} бит")
        pl["slides"].append(chosen)
    return pl


# ---------------- склейка кадров ----------------
class SlideBand:
    """Слайд в движении: кадр fs (0..SF−1) → картинка 3×608×1080 (0..1). Окно едет от win к win1 (плавно), берётся
    субпиксельно (roi_align, 3×3 точки на пиксель — без дрожания и лесенки при уменьшении до 2.2×)."""

    def __init__(self, ctx, sl: dict):
        self.sl = sl
        self.img = ctx.S.full[sl["i"]][None].float() / 255
        self.lf = light_field(sl["field"], (BH, BW))

    def __call__(self, fs: int) -> torch.Tensor:
        x, y, w, h = win_at(self.sl, fs / (SF - 1))
        bx = torch.tensor([[0, x, y, x + w, y + h]], dtype=torch.float32, device=GDEV)
        b = roi_align(self.img, bx, (BH, BW), spatial_scale=1.0, sampling_ratio=3, aligned=True)[0]
        return (grade(b, self.sl["grade"]) * self.lf).clamp(0, 1)


def slide_band(ctx, sl: dict) -> SlideBand:
    return SlideBand(ctx, sl)


def _over(base: torch.Tensor, lay, mult: float = 1.0) -> None:
    y0, y1, rgb, al = lay
    a = al * mult
    base[:, y0:y1] = base[:, y0:y1] * (1 - a) + rgb * a


def compose(ctx, pl: dict, bands: list, key: tuple) -> torch.Tensor:
    s, fs, k, bt = key
    can = torch.zeros((3, R1 - R0, W), device=GDEV)
    can[:, BY - R0:BY - R0 + BH] = bands[s](fs) * k
    _over(can, ctx.T.cap[(pl["px"], pl["cy"])])
    if bt > 0:
        _over(can, ctx.T.btw[(pl["px"], pl["by"])], bt)
    return can


def luma(can: torch.Tensor) -> torch.Tensor:
    return (0.2126 * can[0] + 0.7152 * can[1] + 0.0722 * can[2]) * 255


def yuv_bytes(can: torch.Tensor) -> bytes:
    r, g, b = can[0] * 255, can[1] * 255, can[2] * 255
    y = 16 + (0.2126 * r + 0.7152 * g + 0.0722 * b) * 219 / 255
    u = 128 + (-0.1146 * r - 0.3854 * g + 0.5 * b) * 224 / 255
    v = 128 + (0.5 * r - 0.4542 * g - 0.0458 * b) * 224 / 255
    u = TF.avg_pool2d(u[None, None], 2)[0, 0]
    v = TF.avg_pool2d(v[None, None], 2)[0, 0]
    return torch.cat([y.flatten(), u.flatten(), v.flatten()]).round().clamp(0, 255).to(torch.uint8).cpu().numpy().tobytes()


def exact_cells(ctx, pl: dict, bands: list) -> tuple[torch.Tensor, np.ndarray, list]:
    """Все разные кадры ролика → клетки 16×17 полосы (точно как ролик до сжатия) и эталон 1/8 каждого кадра."""
    uniq = sorted(set(KEYS), key=KEYS.index)
    cel, thumbs = {}, {}
    pl["_yuv"] = {}                                       # кадры уже склеены — сборка их не склеивает второй раз
    for kk in uniq:
        can = compose(ctx, pl, bands, kk)
        Y = luma(can)
        cel[kk] = TF.adaptive_avg_pool2d(Y[BY - R0:BY - R0 + BH][None, None], (16, 17))[0, 0]
        thumbs[kk] = TF.avg_pool2d(Y[None, None], Q8)[0, 0]
        pl["_yuv"][kk] = yuv_bytes(can)
    cells = torch.stack([cel[kk] for kk in KEYS])
    full = torch.zeros((NF, H // Q8, W // Q8), device=GDEV)
    full[:, R0 // Q8:R1 // Q8] = torch.stack([thumbs[kk] for kk in KEYS])
    return cells, full.cpu().numpy(), uniq


def render(ctx, pl: dict, bands: list, dest: Path) -> None:
    a_f = (f"asetrate=48000*{pl['pitch']},aresample=48000,volume=4dB,atrim=0:{TOTAL},asetpts=PTS-STARTPTS,"
           f"afade=t=in:st=0:d=0.15,afade=t=out:st={TOTAL - 0.4}:d=0.4")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{R1 - R0}",
           "-r", str(FPS), "-i", "-", "-i", str(AUDIO), "-filter_complex",
           f"[0:v]pad={W}:{H}:0:{R0}:black,setsar=1,format=yuv420p[v];[1:a]{a_f}[a]", "-map", "[v]", "-map", "[a]",
           "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", f"{TOTAL}", *G.CLEAN,
           str(dest)]
    errf = dest.with_suffix(".err.txt")
    with gpu_slot(), open(errf, "w", encoding="utf-8", errors="replace") as fe:
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=fe)
        try:
            prev, buf = None, b""
            with torch.no_grad():
                for kk in KEYS:
                    if kk != prev:
                        buf = pl["_yuv"][kk] if kk in pl.get("_yuv", {}) else yuv_bytes(compose(ctx, pl, bands, kk))
                        prev = kk
                    pr.stdin.write(buf)
            pr.stdin.close()
            code = pr.wait(timeout=180)
        except Exception:
            pr.kill()
            raise
    if code != 0:
        raise RuntimeError(f"{dest.name}: ffmpeg {errf.read_text(encoding='utf-8', errors='replace')[-500:]}")
    errf.unlink(missing_ok=True)


def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка: серые 1/8 (сверка), RGB полосы 54×96 (пустые/повторы), 17×16 полосы (отпечатки)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    crop = f"crop=iw:{BH}:0:{BY}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]scale={W // Q8}:{H // Q8}:flags=area,format=gray[g];"
                    f"[b]{crop},scale=54:96,format=rgb24[r];[c]{crop},scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // Q8, W // Q8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def frame_check(out: np.ndarray, exp: np.ndarray, margin: float = 0.8, junk: float = 12.0) -> list:
    """КАЖДЫЙ кадр против плана: ближе всего свой кадр (не соседний ±3 — повтор/скачок) и не мусор."""
    if len(out) != NF:
        return [("кадров", len(out), NF)]
    flags = []
    for f in range(NF):
        d = {k: float(np.abs(out[f] - exp[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < NF}
        best = min(d, key=d.get)
        if d[best] > junk:
            flags.append((f, "мусор", round(d[best], 1)))
        elif best != 0 and d[0] - d[best] > margin:
            flags.append((f, best, round(d[0] - d[best], 2)))
    return flags


def hash01(H_: np.ndarray) -> np.ndarray:
    """17×16 → прямые 0/1 (n,256)."""
    H_ = np.asarray(H_, np.int16)
    return (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)


# ---------------- контекст ----------------
class Ctx:
    def __init__(self, bank: Bank, test: bool):
        self.bank, self.test = bank, test
        self.loaded: set[str] = set()
        self.pending: dict[str, torch.Tensor] = {}
        self.use: dict = {}
        self.done = 0
        self.stat = dict(plan_rej=0, pre_rej=0, real_rej=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0
        self.S = Stills()
        self.T = Texts()

    def sync(self, force: bool = True) -> None:
        if not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        arrs, names = [], []
        for f in ACC.glob("*.npy"):
            if f.name not in self.loaded:
                try:
                    arrs.append(np.unpackbits(np.load(f), axis=1)[:, :256])
                    names.append(f.name)
                except (OSError, ValueError):
                    pass
        if arrs:                                          # одной записью в заранее выделенный банк
            self.bank.add(np.concatenate(arrs))
            self.loaded.update(names)

    def banks(self, exclude: str) -> list[torch.Tensor]:
        with BANK_LOCK:
            self.sync(force=False)
            out = [self.bank.t]
            pend = [v for k, v in self.pending.items() if k != exclude]
        if pend:
            out.append(torch.cat(pend))
        return out


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def build_one(ctx: Ctx, tag: str, n: int, dest: Path) -> str:
    key = f"{tag}_{n:04d}"
    keep = JOBS_DIR / key
    for att in range(int(os.environ.get("JJ_ATT", "12"))):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        seed = (({"tt": 1, "yt": 2, "test": 3}[tag] * 100000 + n) * 100 + att) * 7919 + int(time.time()) % 100000
        rng = random.Random(seed)
        try:
            with GPU_SEM, torch.no_grad():
                pl = plan_video(ctx, rng, key)
                bands = [slide_band(ctx, sl) for sl in pl["slides"]]
                cells, exp, _ = exact_cells(ctx, pl, bands)
                q = bits_t(cells)
                nn, hit = near_count(q, ctx.banks(exclude=key), THR_PRE)
                if nn > ACC_MAX:
                    with ctx.lock:
                        ctx.stat["pre_rej"] += 1
                    continue
                with BANK_LOCK:                              # «в работе»: соседние потоки не берут похожие окна
                    ctx.pending[key] = q[:NF].clone()
                for sl in pl["slides"]:
                    with ctx.lock:
                        ctx.use[sl["i"]] = ctx.use.get(sl["i"], 0) + 1
        except LookupError:
            with ctx.lock:
                ctx.stat["plan_rej"] += 1
            continue
        try:
            tmp = keep / "out.mp4"
            render(ctx, pl, bands, tmp)
            del bands
            G_, R_, H_ = decode_checks(tmp, keep)
            bad = G.bad_frames_arr(R_)
            fr = frame_check(G_, exp)
            if bad or fr:
                with ctx.lock:
                    ctx.stat["bad" if bad else "fr"] += 1
                print(f"  {key} попытка {att}: bad {bad[:4]} кадры {fr[:4]}", flush=True)
                continue
            h01 = hash01(H_)
            q = bits_t(torch.from_numpy(H_.astype(np.float32)).to(GDEV))
            part = Path(str(dest) + f".part_{NODE.HOST}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp), str(part))
            with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, \
                    NODE.shared_lock(ACC / ".bank.lock"):
                ctx.pending.pop(key, None)
                ctx.sync()
                nn, _ = near_count(q, [ctx.bank.t], THR)
                if nn > ACC_MAX:
                    with ctx.lock:
                        ctx.stat["real_rej"] += 1
                    print(f"  {key} попытка {att}: готовый похож ({nn} кадров)", flush=True)
                    part.unlink(missing_ok=True)
                    continue
                ctx.bank.add(h01)
                ctx.bank.flush()
                ACC.mkdir(parents=True, exist_ok=True)
                os.replace(part, dest)
                NODE.save_atomic(ACC / f"{dest.name}.npy", lambda t: _save_npy(t, np.packbits(h01, axis=1)))
                ctx.loaded.add(f"{dest.name}.npy")
        finally:
            with BANK_LOCK:
                ctx.pending.pop(key, None)
        pl.pop("_yuv", None)
        pj = dict(pl, host=NODE.HOST, att=att, near=nn)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{dest.stem}.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        return f"{dest.name} (попытка {att}, похожих кадров {nn}, {NODE.HOST})"
    raise RuntimeError(f"{key}: попытки кончились без приёмки")


def load_old(bank: Bank) -> int:
    d = np.load(OLD_BANK, allow_pickle=True)["d"].item()
    bank.add(np.concatenate([np.asarray(v[0][:, 0]) for v in d.values()]))
    acc = [np.unpackbits(np.load(f), axis=1)[:, :256] for f in sorted(OLD_ACC.glob("*.npy"))]
    if acc:
        bank.add(np.concatenate(acc))
    return len(d) + len(acc)


def qa_sheet(files: list[Path], out: Path) -> None:
    """QA-лист: кадры 1.0/3.0/5.0/6.6 с каждого ролика + безопасная рамка draw_overlay."""
    from core.safe_zones import draw_overlay
    rows = []
    for f in files:
        ims = []
        for t in (1.0, 3.0, 5.0, 6.6):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            im = Image.frombytes("RGB", (W, H), raw)
            ims.append(draw_overlay(im).resize((270, 480), Image.BOX))
        row = Image.new("RGB", (270 * 4, 480))
        for k, im in enumerate(ims):
            row.paste(im, (270 * k, 0))
        rows.append(row)
    sheet = Image.new("RGB", (270 * 4 * 2 + 10, 480 * ((len(rows) + 1) // 2)), (40, 40, 40))
    for k, r in enumerate(rows):
        sheet.paste(r, ((k % 2) * (270 * 4 + 10), (k // 2) * 480))
    sheet.save(out, quality=85)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}"
          + (" (из общей папки)" if NODE.REMOTE else ""), flush=True)
    t0 = time.time()
    prog("подготовка: банк прошлых JJ", 0, None)
    n_old = sum(len(v[0]) for v in np.load(OLD_BANK, allow_pickle=True)["d"].item().values()) + 2000 * NF
    bank = Bank(n_old + (max(a.tt + a.yt, a.test) + 200) * NF)
    print(f"сданных роликов JJ в банке: {load_old(bank)}, кадров {len(bank.t)} ({time.time() - t0:.0f} с)", flush=True)
    global ACC
    if a.test:
        ACC = WORK / "acc_test"
        shutil.rmtree(ACC, ignore_errors=True)
    ctx = Ctx(bank, bool(a.test))
    print(f"скриншоты и тексты на видеокарте ({len(POOL)} скриншотов, подпись {PXS} px), {time.time() - t0:.0f} с",
          flush=True)
    if a.test:
        tdir = WORK / "test"
        shutil.rmtree(tdir, ignore_errors=True)
        jobs = [("test", k, tdir / f"junes_journey_test_{k:02d}_{ID}.mp4") for k in range(1, a.test + 1)]
    else:
        jobs = []
        for k in range(1, max(a.tt, a.yt) + 1):
            for tag, cnt in (("tt", a.tt), ("yt", a.yt)):
                if k <= cnt:
                    jobs.append((tag, k, out_dir(tag, k) / vname(tag, k)))
        ctx.sync()
        print(f"в банке с принятыми: {len(bank.t)} кадров", flush=True)
    total = len(jobs)
    HW.empty_cache()
    if GDEV == "cuda":
        print(f"видеопамять torch после загрузки: {torch.cuda.memory_allocated() >> 20} МБ занято, "
              f"{torch.cuda.memory_reserved() >> 20} МБ в кэше", flush=True)
    if a.test:
        shutil.rmtree(WORK / "claims" / "test", ignore_errors=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else "batch"))
    errors: list = []
    t_build = time.time()
    last_ec = time.time()

    def claimed(tag: str, n: int, dest: Path):
        key = f"{tag}_{n:04d}"
        if not claims.take(key):
            return None
        try:
            if not a.test and dest.exists() and (ACC / f"{dest.name}.npy").exists():
                claims.done(key)
                return None
            msg = build_one(ctx, tag, n, dest)
            claims.done(key)
            return msg
        except BaseException:
            claims.drop(key)
            raise

    left = list(jobs)
    tries: dict = {}
    while left:
        with ThreadPoolExecutor(a.jobs) as ex:
            futs = {}
            it = iter(left)
            for j in it:                                     # не больше 2×jobs+4 в очереди (заявки берутся по ходу)
                futs[ex.submit(claimed, *j)] = j
                if len(futs) >= 2 * a.jobs + 4:
                    break
            while futs:
                f = next(as_completed(futs))
                j = futs.pop(f)
                try:
                    msg = f.result()
                    if msg:
                        el = time.time() - t_build
                        print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин "
                              f"(эта машина)  {ctx.stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[j] = tries.get(j, 0) + 1
                    if tries[j] >= 2:
                        errors.append((j[:2], repr(e)))
                    print(f"  ОШИБКА {j[:2]}: {e}\n{traceback.format_exc()[-800:]}", flush=True)
                prog(f"сборка + проверка {ctx.stat}", ctx.done, total)
                if time.time() - last_ec > 10:
                    HW.empty_cache()
                    last_ec = time.time()
                for j2 in it:
                    futs[ex.submit(claimed, *j2)] = j2
                    break
        left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:04d}") and tries.get(j, 0) < 2]
        if left and all(claims.busy_elsewhere(f"{t}_{k:04d}") for t, k, _ in left):
            prog(f"жду соседа: {len(left)} роликов собирает другая машина", ctx.done, total)
            time.sleep(15)
    n_all = sum(claims.is_done(f"{t}_{k:04d}") for t, k, _ in jobs)
    print(f"всего готово (все машины): {n_all} из {total}", flush=True)
    prog("готово", ctx.done, total)
    print(f"ГОТОВО: {ctx.done} из {total}, ошибок {len(errors)}, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    for e in errors[:20]:
        print("  ", e)
    if a.test:
        files = sorted((WORK / "test").glob("*.mp4"))
        qa_sheet(files, WORK / "test_qa_sheet.jpg")
        print("QA-лист:", WORK / "test_qa_sheet.jpg", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
