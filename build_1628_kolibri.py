#!/usr/bin/env python3
"""
1628 Kolibri (Idle Bank Tycoon) — 400 TT + 400 YT по 200 в папке, схожесть 0–1 % (ночь 18→19.11).

Реф (@itdapukwkmo 7709102878715022606) = наш Kolibri 1 «7 с, плашки» (build_calibri_reels.py --short): плашка
«day 9 of playing ad games / and i'm starting to understand / why billionaires are like that» (чёрный TikTok-шрифт на
белых плашках) + «Oh my god!» ×3 (ohmygod.mp3 3.3–4.95, в 0 / середине / конце) + почти неслышный звук игры.
ТЗ: «звуки фона с деньгами — поднимаем громкость / текст перенести на середину».
  • звук игры (окна с частым звоном монет, downloads/calibri/k1628/bed) ≈ −19 LUFS под OMG ≈ −14 (в K1 было ×0.11 ≈ −42);
  • плашка — в середину кадра (центр 0.46–0.54 H, кегль 44–50), в безопасной зоне;
  • монтаж как в рефе: хук ~1.1 с (мир с деньгами B03/B06) → склейки 0.5–0.73 с мир/панель улучшений по времени игры
    (B03 → B06 → B11, сумма растёт) → финал: новый банк (диалог NEXT BANK → карта, замок ломается) / 220.15M / 657.43ad.
  • ×4 — точным прореживанием кадров (заготовки downloads/calibri/k1628/fast4: каждый 4-й кадр proxy30 = каждый 8-й
    кадр 60 к/с), куски читаются со скоростью 1 (без повторов/пропусков).
  • куски только из чистых мест: мир — интервалы game_ok.json (Kolibri 2, покадровая проверка 30 к/с) без панели;
    панель — открыта целиком (профиль тёмной панели как у всех панелей файла, кнопка UPGRADE, без экрана статистики,
    яркость панели ровная), без склеек внутри куска (--prep → output/_work/1628/prep).
Рецепт быстрой партии (build_inspoy_moveon_v2.py): кадры исходников (серые 1/6) в видеокарте → прогноз отпечатков
и эталон сверки roi_align, перебор кадрирования за миллисекунды; ffmpeg: cuvid -crop -resize (кадры в память) → concat →
слой (поле света + плашка) overlay в памяти → NVENC; одна распаковка готового (-hwaccel cuda) на все проверки:
bad_frames + покадровая сверка с планом + отпечатки (≤ 2 кадров ближе 40 бит к принятым в обе стороны, запрос прямыми
и зеркальными; к прошлым Kolibri ≤ 2). Две машины: заявки (core/farm_node.Claims), банк acc/*.npy под acc/.bank.lock.

  python build_1628_kolibri.py --prep                  # заготовки → классы кадров, пулы, хранилище 1/6
  python build_1628_kolibri.py --test 6                # → output/_work/1628/test (+ QA-лист)
  python build_1628_kolibri.py --tt 400 --yt 400 --jobs 6
  python farm_jobs.py run --hosts ttshop --copies 3 build_1628_kolibri.py --tt 400 --yt 400 --jobs 4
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
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
ID = "1628"
D = ROOT / "downloads" / "calibri"
K = D / "k1628"
WORK = ROOT / "output" / "_work" / "1628"
PREP = WORK / "prep"
ACC = WORK / "acc"
OLD = WORK / "old30.npz"
JOBS_DIR = NODE.local_dir(WORK / "jobs")
S6 = 6                                                    # хранилище кадров: серые 1/6 (180×320)
SW_, SH_ = W // S6, H // S6
Q8 = 8
THR, THR_PRED = int(os.environ.get("K_THR", "40")), int(os.environ.get("K_THR_PRED", "44"))   # пересборка: строже
ACC_MAX, OLD_MAX = 2, 2
NEW, B03, B06, B11 = "IBT_new-account.mp4.mp4", "IBT_bank-03.mp4", "IBT_bank-06.mp4", "IBT_bank-11.mp4"
# источники: заготовка, исходный файл, время кадра 0, шаг времени исходника на кадр
SRCS = {
    "B03": dict(path=K / "fast4" / "IBT_bank-03.mp4", file=B03, t0=0.0, step=4 / 30),
    "B06": dict(path=K / "fast4" / "IBT_bank-06.mp4", file=B06, t0=0.0, step=4 / 30),
    "B11": dict(path=K / "fast4" / "IBT_bank-11.mp4", file=B11, t0=0.0, step=4 / 30),
    "FN": dict(path=K / "fin_new.mp4", file=NEW, t0=843.0, step=8 / 59.94),      # ×4: диалог → карта
    "FM": dict(path=K / "fin_m220.mp4", file=B03, t0=601.8, step=3 / 59.94),     # ×1.5: 220.15M (602.2–607.4, проезд камеры)
    "FA": dict(path=K / "fin_ad657.mp4", file=B11, t0=560.2, step=3 / 59.94),    # ×1.5: 657.43ad
}
RANGES = {"B03": (32, 598), "B06": (25, 860), "B11": (25, 555)}   # без логотипа/обучения; B11 до финала 657ad
TEXT = "day 9 of playing ad games\nand i'm starting to understand\nwhy billionaires are like that"   # реф дословно
OMG = (D / "sounds" / "ohmygod.mp3", 3.3, 4.95)

_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


# ======================= подготовка (один раз) =======================
def _decode_rgb6(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *G.gpu_input(path, resize=(SW_, SH_)), "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, SH_, SW_, 3)


def _feats(rgb: np.ndarray) -> dict:
    out = {k: [] for k in ("navy", "btn", "orange", "lum", "plum", "prof")}
    gray_all = []
    for i in range(0, len(rgb), 400):
        f = rgb[i:i + 400].astype(np.int16)
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
        mx = f.max(-1)
        navy_m = (b > r + 15) & (mx < 95)
        y = lambda a: int(SH_ * a)  # noqa: E731
        x = lambda a: int(SW_ * a)  # noqa: E731
        out["navy"].append(navy_m[:, y(.45):y(.9)].mean((1, 2)))
        out["btn"].append(((g > 165) & (r < 120) & (b < 150))[:, y(.55):y(.74), x(.58):x(.98)].mean((1, 2)))
        out["orange"].append(((r > 200) & (g > 120) & (g < 205) & (b < 100))[:, y(.3):y(.85)].mean((1, 2)))
        gr = (r * 0.299 + g * 0.587 + b * 0.114).astype(np.float32)
        out["lum"].append(gr.mean((1, 2)))
        out["plum"].append(gr[:, y(.38):y(.96)].mean((1, 2)))
        out["prof"].append(navy_m[:, y(.34):y(.62)].mean(2))                  # профиль панели по строкам
        gray_all.append(np.clip(gr + 0.5, 0, 255).astype(np.uint8))
    return {k: np.concatenate(v) for k, v in out.items()}, np.concatenate(gray_all)


def _runs(mask: np.ndarray, cut: np.ndarray, minlen: int = 15) -> list[tuple[int, int]]:
    """Отрезки подряд идущих True без склеек (cut[i] — между i-1 и i)."""
    runs, a = [], None
    for i, m in enumerate(mask):
        if m and a is not None and cut[i]:
            if i - a >= minlen:
                runs.append((a, i))
            a = i
        elif m and a is None:
            a = i
        elif not m and a is not None:
            if i - a >= minlen:
                runs.append((a, i))
            a = None
    if a is not None and len(mask) - a >= minlen:
        runs.append((a, len(mask)))
    return runs


def prep() -> None:
    PREP.mkdir(parents=True, exist_ok=True)
    good = json.loads((D.parent / "calibri2" / "game_ok.json").read_text(encoding="utf-8"))["good"]
    scan = json.loads((D / "scan7.json").read_text(encoding="utf-8"))
    pools = {}
    for key, s in SRCS.items():
        t1 = time.time()
        rgb = _decode_rgb6(s["path"])
        ft, gray = _feats(rgb)
        del rgb
        np.save(PREP / f"{key}_g6.npy", gray)
        n = len(gray)
        t = s["t0"] + np.arange(n) * s["step"]
        diff = np.zeros(n, np.float32)
        diff[1:] = np.abs(gray[1:].astype(np.int16) - gray[:-1].astype(np.int16)).mean((1, 2))
        cut = diff > 30
        if key in RANGES:
            lo, hi = RANGES[key]
            inr = (t >= lo) & (t <= hi)
            gi = good[s["file"]]
            ing = np.zeros(n, bool)
            for a, b in gi:
                ing |= (t >= a + 0.2) & (t <= b - 0.2)
            world = inr & ing & (ft["navy"] < .12) & (ft["lum"] > 60)
            pok = inr & (ft["btn"] > .03) & (ft["orange"] < .02) & (ft["navy"] > .3)
            prof_med = np.median(ft["prof"][pok], 0)
            pdev = np.abs(ft["prof"] - prof_med[None]).mean(1)
            plum_med = float(np.median(ft["plum"][pok]))
            panel = pok & (pdev < .10) & (np.abs(ft["plum"] - plum_med) < 9)
            # деньги в кадре (scan7: крупные белые суммы, шаг 0.5 с исходника)
            sm = {round(r["t"] * 2): bool(r["nums"]) for r in scan[s["file"]]}
            money = np.array([sm.get(round(tt * 2), False) for tt in t])
            wr, pr = _runs(world, cut), _runs(panel, cut)
            pools[key] = dict(world=wr, panel=pr, money=np.nonzero(money)[0].tolist(),
                              t=[round(float(v), 3) for v in (t[0], s["step"])])
            print(f"{key}: кадров {n}, мир чистый {int(world.sum())} ({len(wr)} отрезков, в них {sum(b - a for a, b in wr)}), "
                  f"панель {int(panel.sum())} из {int(pok.sum())} ({len(pr)} отрезков, {sum(b - a for a, b in pr)}), "
                  f"с деньгами {int(money.sum())}, склеек {int(cut.sum())} ({time.time() - t1:.0f} с)", flush=True)
        else:
            if key == "FN":
                pools[key] = dict(dialog=[int(np.searchsorted(t, 843.05)), int(np.searchsorted(t, 847.2))],
                                  map=[int(np.searchsorted(t, 849.0)), int(np.searchsorted(t, 853.9))])
            elif key == "FM":
                pools[key] = dict(run=[int(np.searchsorted(t, 602.2)), int(np.searchsorted(t, 604.15))])
            else:                                          # FA: от склейки (вид моста → хранилище) около 560.4
                c = [i for i in range(1, n) if cut[i] and t[i] < 561.0]
                a = (c[-1] if c else int(np.searchsorted(t, 560.45))) + 1
                pools[key] = dict(run=[a, int(np.searchsorted(t, 562.5))])
            print(f"{key}: кадров {n}, {pools[key]}, склейки на {[round(float(t[i]), 2) for i in np.nonzero(cut)[0]]}", flush=True)
    (PREP / "pools.json").write_text(json.dumps(pools), encoding="utf-8")
    # общий звук: OMG (−14 LUFS) — один раз
    omg = WORK / "omg.wav"
    if not omg.exists():
        p, a, b = OMG
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-af",
                        f"atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=44100,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100",
                        "-ac", "2", str(omg)], check=True)
    pool_sheet(pools)


def pool_sheet(pools: dict) -> None:
    """QA: середины 120 случайных кусков мира/панели — посмотреть глазами, нет ли грязи (Пункт управления, окна)."""
    rng = random.Random(5)
    tiles = []
    for kind in ("world", "panel"):
        cand = [(k, a, b) for k in ("B03", "B06", "B11") for a, b in pools[k][kind]]
        for k, a, b in rng.sample(cand, min(60, len(cand))):
            g = np.load(PREP / f"{k}_g6.npy", mmap_mode="r")
            f = rng.randrange(a, b)
            tiles.append((Image.fromarray(np.asarray(g[f])).convert("RGB").resize((90, 160)), f"{kind[0]}{k[1:]}:{f}"))
    from PIL import ImageDraw
    cols = 20
    sheet = Image.new("RGB", (cols * 90, math.ceil(len(tiles) / cols) * 160), "black")
    d = ImageDraw.Draw(sheet)
    for i, (im, lab) in enumerate(tiles):
        x, y = (i % cols) * 90, (i // cols) * 160
        sheet.paste(im, (x, y))
        d.text((x + 2, y + 2), lab, fill=(255, 255, 0))
    sheet.save(WORK / "pool_sheet.jpg", quality=85)


# ======================= текст и поле света =======================
TEXT_LOCK = threading.Lock()
_TXT: dict = {}
PX = (44, 46, 48, 50)
CY = tuple(range(880, 981, 10))                             # центр плашки: середина кадра (0.46–0.51 H)


def plate_img(px: int) -> Image.Image:
    with TEXT_LOCK:
        if px not in _TXT:
            import build_1307_carousels as P
            clean = lambda t: P.C.B.A.sanitize_overlay_text(P.C.B.R._normalize_text(t))  # noqa: E731
            blk = P.plate_block([clean(ln) for ln in TEXT.split("\n")], px)
            _TXT[px] = blk
        return _TXT[px]


def plate_pos(px: int, cy: int) -> tuple[int, int, tuple[int, int, int, int]]:
    blk = plate_img(px)
    x, y = (W - blk.width) // 2, cy - blk.height // 2
    pad = int(0.42 * px)
    return x, y, (x + pad, y + pad // 2, x + blk.width - pad, y + blk.height - pad // 2)


FQ = 4


def wave_field(rng: random.Random) -> np.ndarray:
    w4, h4 = W // FQ, H // FQ
    x = np.linspace(0, 1, w4, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, h4, dtype=np.float32)[:, None]
    ph = (rng.uniform(0, 6.28) + y * rng.uniform(-6, 6)
          + np.sin(y * rng.uniform(2, 5) + rng.uniform(0, 6.28)) * rng.uniform(0.5, 1.5))
    return (0.6 * np.sin(2 * math.pi * rng.uniform(1.2, 2.6) * x + ph)
            + 0.4 * np.sin(2 * math.pi * rng.uniform(2.5, 4.5) * x + ph * 1.7 + rng.uniform(0, 6.28))).astype(np.float32)


def cell_field(rng: random.Random) -> np.ndarray:
    r = np.random.default_rng(rng.randrange(2 ** 32)).random((16, 17), dtype=np.float32)
    im = Image.fromarray(r, "F").resize((W // FQ, H // FQ), Image.Resampling.BICUBIC)
    return np.clip(np.asarray(im, np.float32), 0, 1)


# ======================= видеокарта =======================
import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

GDEV = HW.device()
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("K_GPU_SEM", "1" if GDEV == "xpu" else "3")))
BANK_LOCK = threading.Lock()


class Bank:
    """Прямые отпечатки ±1 (half). Место выделяется ОДИН раз и заполняется кусками ≤ 64 МБ (1626: torch.cat-банк
    дорос до 8 ГБ видеопамяти). Запрос — прямые и зеркальные кадры кандидата."""
    CH = 131072

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=GDEV)   # номер ролика каждой строки
        self.n = 0
        self.nv = 0                                       # роликов в банке

    @property
    def t(self) -> torch.Tensor:
        return self.buf[:self.n]

    def add(self, h01: np.ndarray) -> None:
        """h01 (n, 256) 0/1 — прямые кадры ОДНОГО ролика."""
        h01 = np.asarray(h01)
        k = len(h01)
        if self.n + k > len(self.buf):
            cap = max(int(len(self.buf) * 1.25), self.n + k)
            nb = torch.empty((cap, 256), dtype=BDT, device=GDEV)
            nv = torch.empty(cap, dtype=torch.int64, device=GDEV)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            nv[:self.n] = self.vid[:self.n]
            self.buf, self.vid = nb, nv
            HW.empty_cache()
        for i in range(0, k, self.CH):
            c = torch.from_numpy(h01[i:i + self.CH].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.vid[self.n:self.n + k] = self.nv
        self.n += k
        self.nv += 1


def near_t(q: torch.Tensor, bank: torch.Tensor, thr: int, rev: bool = True) -> tuple[torch.Tensor, int]:
    """q (2n,256) ±1: прямые, затем зеркальные кадры кандидата → (маска n кадров кандидата рядом с банком,
    сколько кадров банка рядом с кандидатом)."""
    n = len(q) // 2
    hit = torch.zeros(n, dtype=torch.bool, device=GDEV)
    r = 0
    if len(bank):
        with torch.no_grad():
            for i in range(0, len(bank), 65536):
                m = (256 - q @ bank[i:i + 65536].T) / 2 <= thr
                hit |= m[:n].any(1) | m[n:].any(1)
                if rev:
                    r += int(m.any(0).sum())
                del m
    return hit, r


def pair_hits(q: torch.Tensor, bank: Bank, thr: int, limit: int, rev: bool = True) -> tuple[np.ndarray, int]:
    """Схожесть ПО ПАРАМ (как check_uniq_allframes: кадры A, узнанные в B, + кадры B, узнанные в A).
    q (2n,256) ±1: прямые, затем зеркальные кадры кандидата. → (маска кадров кандидата, из-за которых какая-то пара
    больше limit; худшая пара, кадров)."""
    n = len(q) // 2
    if not bank.n:
        return np.zeros(n, bool), 0
    js, vs = [], []
    rv = torch.zeros(bank.nv, device=GDEV)
    with torch.no_grad():
        for i in range(0, bank.n, 65536):
            b = bank.buf[i:min(i + 65536, bank.n)]
            m = (256 - q @ b.T) / 2 <= thr
            ma = m[:n] | m[n:]
            del m
            if bool(ma.any()):
                nz = ma.nonzero()
                js.append(nz[:, 0])
                vs.append(bank.vid[i + nz[:, 1]])
                if rev:
                    rv.index_add_(0, bank.vid[i:i + len(b)], ma.any(0).float())
            del ma
    if not js:
        return np.zeros(n, bool), 0
    j, v = torch.cat(js), torch.cat(vs)
    key = torch.unique(v * n + j)
    score = torch.bincount(key // n, minlength=bank.nv).float() + rv
    worst = int(score.max().item())
    badv = score > limit
    bad = torch.zeros(n, dtype=torch.bool, device=GDEV)
    bad[j[badv[v]]] = True
    return bad.cpu().numpy(), worst


def bits_t(cells: torch.Tensor) -> torch.Tensor:
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return torch.cat([h, m]).to(BDT) * 2 - 1


def hash01(H_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Кадры 17×16 → (прямые 0/1, зеркальные 0/1) (как core.uniq_fast.real_hash)."""
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


class Store:
    """Кадры заготовок (серые 1/6) в видеокарте: прогноз отпечатков и эталон сверки — roi_align."""

    def __init__(self):
        self.g = {}
        for k in SRCS:
            a = np.load(PREP / f"{k}_g6.npy")
            self.g[k] = torch.from_numpy(a).to(GDEV)
        self.pools = json.loads((PREP / "pools.json").read_text(encoding="utf-8"))


# ======================= план ролика =======================
FINALS = ("new", "m220", "new", "m220", "ad657")      # 40 / 40 / 20 % (657ad — 40 кадров: тесно)
PROG = {"new": ("B03", "B06", "B11"), "m220": ("B03",), "ad657": ("B03", "B06", "B11")}


def _pick(rng: random.Random, runs: list, n: int, lo: int = 0, hi: int = 10 ** 9) -> int | None:
    """Случайный старт куска n кадров внутри отрезков (вес — длина), в пределах [lo, hi)."""
    cand = [(max(a, lo), min(b, hi)) for a, b in runs if min(b, hi) - max(a, lo) >= n]
    if not cand:
        return None
    w = [b - a - n + 1 for a, b in cand]
    a, b = rng.choices(cand, weights=w)[0]
    return rng.randint(a, b - n)


def roll_crop(rng: random.Random, p: dict) -> dict:
    """Кадрирование куска (полный кадр 1080×1920, числа чётные). Панель: строка вкладок (0.50–0.56 H исходника) — под
    плашкой в середине, шапка и доход — выше, карточка с UPGRADE и уровень — ниже."""
    kind = p["kind"]
    if kind == "panel":
        z = rng.uniform(1.28, 1.6)
        r = rng.uniform(0.50, 0.56)
        y0 = min(max(0.0, r - 0.5 / z), 1 - 1 / z)
        cx = rng.uniform(0.3, 0.7)
        x0 = min(max(0.0, cx - 0.5 / z), 1 - 1 / z)
    else:
        z = rng.uniform(1.04, 1.5) if kind in ("world", "hook") else rng.uniform(1.0, 1.45)
        x0 = rng.uniform(0, 1 - 1 / z)
        y0 = rng.uniform(0, 1 - 1 / z)
        if kind in ("map", "ad657"):                       # банк с замком / 657.43ad (0.30–0.60 H) — НАД плашкой
            z = rng.uniform(1.36, 1.46) if kind == "map" else rng.uniform(1.36, 1.62)
            x0 = (1 - 1 / z) * (rng.uniform(0.25, 0.75) if kind == "map" else rng.uniform(0, 1))
            y0 = 1 - 1 / z
        if kind == "dialog":                               # окно NEXT BANK: значки банка/дохода — ПОД плашкой
            z = rng.uniform(1.34, 1.45)
            x0 = (1 - 1 / z) * rng.uniform(0.3, 0.7)
            y0 = 0.0
        if kind == "m220":                                 # 220.15M — верх кадра: не уводить вниз
            y0 = (1 - 1 / z) * rng.uniform(0.0, 0.6)
    cw, ch = G._even(W / z), G._even(H / z)
    x, y = G._even(x0 * W), G._even(y0 * H)
    x, y = min(x, W - cw), min(y, H - ch)
    p["crop"] = (x, y, cw, ch)
    p["z"] = round(z, 3)
    return p


def plan(st: Store, tag: str, i: int, seed: int) -> dict:
    rng = random.Random(seed)
    P = st.pools
    total = rng.uniform(6.74, 6.95)                         # ≥ 202 кадра: 1 общий кадр пары (2 кадра) < 1 %
    nf = round(total * FPS)
    fin = FINALS[(i + (1 if tag == "yt" else 0)) % len(FINALS)]
    pieces = []
    if fin == "new":
        d0, d1 = P["FN"]["dialog"]
        nd = rng.randint(6, 10)
        pieces_f = [dict(src="FN", kind="dialog", f0=rng.randint(d0, d1 - nd), n=nd)]
        m0, m1 = P["FN"]["map"]
        nm = rng.randint(30, min(36, m1 - m0))
        pieces_f.append(dict(src="FN", kind="map", f0=rng.randint(m0, m1 - nm), n=nm))
    else:
        key = "FM" if fin == "m220" else "FA"
        a, b = P[key]["run"]
        nn = rng.randint(min(28, b - a), min(36, b - a))
        pieces_f = [dict(src=key, kind=fin, f0=rng.randint(a, b - nn), n=nn)]
    n_fin = sum(p["n"] for p in pieces_f)
    n_hook = round(rng.uniform(1.0, 1.25) * FPS)
    mid = nf - n_fin - n_hook
    durs = []
    while mid - sum(durs) >= 15:
        d = min(rng.randint(15, 22), mid - sum(durs))
        durs.append(d)
    j = 0
    while mid - sum(durs) > 0 and durs:                    # остаток — по кадру к склейкам (≤ 24 кадров)
        if durs[j % len(durs)] < 24:
            durs[j % len(durs)] += 1
        elif all(d >= 24 for d in durs):
            n_hook += mid - sum(durs)
            break
        j += 1
    if not durs:
        n_hook += mid
    # хук: мир с деньгами — B03 (60 %) или B06 (тогда середина B06 → B11: сумма только растёт)
    hk = "B03" if rng.random() < 0.6 or len(PROG[fin]) == 1 else "B06"
    banks = tuple(b for b in PROG[fin] if not (hk == "B06" and b == "B03"))
    per = [len(durs) // len(banks) + (1 if j < len(durs) % len(banks) else 0) for j in range(len(banks))]
    money = set(P[hk]["money"])
    hruns = [(a, b) for a, b in P[hk]["world"] if sum(1 for f in range(a, b) if f in money) >= 0.3 * (b - a)]
    lo_h, hi_h = (0, 10 ** 9)
    if hk == "B03" and len(banks) == 1:                     # только B03: хук в первой половине файла
        hi_h = int((300 - SRCS["B03"]["t0"]) / SRCS["B03"]["step"])
    f0 = _pick(rng, hruns or P[hk]["world"], n_hook, lo_h, hi_h)
    if f0 is None:
        f0 = _pick(rng, P[hk]["world"], n_hook)
    pieces.append(dict(src=hk, kind="hook", f0=f0, n=n_hook))
    di = 0
    kind = rng.choice(("panel", "world"))
    last = {hk: f0 + n_hook}
    for bk, k in zip(banks, per):
        lo = last.get(bk, 0) + int(6 / SRCS[bk]["step"])    # ≥ 6 с игры после прошлого куска этого банка
        r0, r1 = RANGES[bk]
        hi = int((r1 - SRCS[bk]["t0"]) / SRCS[bk]["step"])
        span = max(1, (hi - lo) // max(1, k))
        for j in range(k):
            n = durs[di]
            di += 1
            seg_lo, seg_hi = lo + j * span, lo + (j + 1) * span
            f = _pick(rng, P[bk][kind], n, seg_lo, seg_hi)
            kk = kind
            if f is None:
                kk = "world" if kind == "panel" else "panel"
                f = _pick(rng, P[bk][kk], n, seg_lo, seg_hi)
            if f is None:
                f = _pick(rng, P[bk]["panel"], n, lo)
                kk = "panel"
            if f is None:
                f = _pick(rng, P[bk]["panel"], n)
            pieces.append(dict(src=bk, kind=kk, f0=f, n=n))
            kind = "world" if kind == "panel" else "panel"
    pieces += pieces_f
    for p in pieces:
        roll_crop(rng, p)
    assert sum(p["n"] for p in pieces) == nf, (sum(p["n"] for p in pieces), nf)
    px, cy = rng.choice(PX), rng.choice(CY) + rng.randint(-6, 6)
    return dict(tag=tag, i=i, seed=seed, nf=nf, fin=fin, pieces=pieces, px=px, cy=cy, fseed=rng.randrange(10 ** 9),
                bed=rng.randrange(48), bed_off=round(rng.uniform(0, 0.6), 3), bed_vol=round(rng.uniform(0.85, 1.15), 3),
                bed_pitch=round(rng.uniform(0.97, 1.03), 4), omg_vol=round(rng.uniform(0.9, 1.0), 3))


def layer_t(pl: dict) -> None:
    """Слой ролика (видеокарта): поле света со знаком (белое/чёрное с прозрачностью) + плашка с текстом."""
    rng = random.Random(pl["fseed"])
    wv, cf = wave_field(rng), cell_field(rng)
    v = torch.from_numpy(0.045 * wv + 0.05 * (cf * 2 - 1)).to(GDEV)[None, None]
    v = TF.interpolate(v, size=(H, W), mode="bilinear", align_corners=False)[0, 0]
    a = v.abs().clamp(0, 1)
    col = (v < 0).float()                                  # белый — осветление, чёрный — затемнение
    blk = plate_img(pl["px"])
    x, y, box = plate_pos(pl["px"], pl["cy"])
    pl["box"] = box
    t = torch.from_numpy(np.asarray(blk, np.uint8).copy()).to(GDEV).permute(2, 0, 1).float() / 255
    h, w = t.shape[1:]
    ta, tc = t[3], t[:3].mean(0)
    sl = (slice(y, y + h), slice(x, x + w))
    a_old = a[sl].clone()
    a[sl] = ta + a_old * (1 - ta)
    col[sl] = torch.where(a[sl] > 0, (tc * ta + col[sl] * a_old * (1 - ta)) / a[sl].clamp(min=1e-6), col[sl])
    pl["_la"], pl["_lc"] = a, col
    rgba = torch.zeros((H, W, 4), dtype=torch.uint8, device=GDEV)
    rgba[..., :3] = (col * 255).round().to(torch.uint8)[..., None]
    rgba[..., 3] = (a * 255).round().to(torch.uint8)
    m = ta[..., None] > 0
    rgba[sl[0], sl[1], :3] = torch.where(m, t[:3].permute(1, 2, 0) * 255, rgba[sl][..., :3].float()).round().to(torch.uint8)
    pl["_rgba"] = rgba
    A, C = 1 - a[None, None], (a * col * 255)[None, None]
    pl["_a16"], pl["_c16"] = TF.adaptive_avg_pool2d(A, (16, 17))[0, 0], TF.adaptive_avg_pool2d(C, (16, 17))[0, 0]
    pl["_a8"], pl["_c8"] = (TF.adaptive_avg_pool2d(A, (H // Q8, W // Q8))[0, 0],
                            TF.adaptive_avg_pool2d(C, (H // Q8, W // Q8))[0, 0])


def piece_pred(st: Store, p: dict) -> None:
    """Кусок → клетки 16×17 (_c) и эталон 1/8 (_r) без слоя: roi_align по кадрам хранилища."""
    g = st.g[p["src"]]
    sel = g[p["f0"]:p["f0"] + p["n"]].float()[:, None]
    if len(sel) < p["n"]:
        raise RuntimeError(f"кусок за концом {p['src']} {p['f0']}+{p['n']}")
    x, y, cw, ch = p["crop"]
    b = torch.tensor([[j, x / S6, y / S6, (x + cw) / S6, (y + ch) / S6] for j in range(p["n"])],
                     dtype=torch.float32, device=GDEV)
    p["_c"] = roi_align(sel, b, (16, 17), spatial_scale=1.0, sampling_ratio=-1, aligned=True)[:, 0]
    p["_r"] = roi_align(sel, b, (H // Q8, W // Q8), spatial_scale=1.0, sampling_ratio=2, aligned=True)[:, 0]


def all_cells(pl: dict) -> torch.Tensor:
    c = torch.cat([p["_c"] for p in pl["pieces"]])
    return c * pl["_a16"] + pl["_c16"]


def all_ref(pl: dict) -> np.ndarray:
    r = torch.cat([p["_r"] for p in pl["pieces"]])
    return (r * pl["_a8"] + pl["_c8"]).cpu().numpy()


# ======================= сборка и проверки =======================
def render(pl: dict, keep: Path, dest: Path) -> None:
    inputs, fc = [], []
    share_pre = ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"]
    share_in = ["-hwaccel", "cuda", "-hwaccel_device", "gpu"]
    for i, p in enumerate(pl["pieces"]):
        gi = G.gpu_input(SRCS[p["src"]]["path"], crop=p["crop"], resize=(W, H), ss=max(0.0, (p["f0"] - 0.5) / FPS))
        inputs += share_in + gi
        fc.append(f"[{i}:v]fps={FPS},trim=end_frame={p['n']},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[s{i}]")
    n = len(pl["pieces"])
    nf = pl["nf"]
    inputs += ["-f", "rawvideo", "-video_size", f"{W}x{H}", "-framerate", str(FPS), "-pixel_format", "rgba",
               "-i", str(keep / "layer.rgba")]
    fc.append(f"[{n}:v]format=yuva420p,loop=loop={nf - 1}:size=1:start=0,settb=1/{FPS},setpts=N[lay]")
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[b]")
    fc.append(f"[b][lay]overlay=0:0:format=yuv420:shortest=1,trim=end_frame={nf},setpts=PTS-STARTPTS,format=yuv420p[v]")
    # звук: OMG ×3 (0 / середина / конец, как в рефе) + звук игры со звоном монет (громче, чем в K1)
    total = nf / FPS
    L = OMG[2] - OMG[1]
    marks = [0.0, max(0.0, total / 2 - L / 2), max(0.0, total - L - 0.05)]
    inputs += ["-i", str(WORK / "omg.wav"), "-i", str(K / "bed" / f"bed_{pl['bed']:02d}.wav")]
    ia, ib = n + 1, n + 2
    fc.append(f"[{ia}:a]volume={pl['omg_vol']},asplit=3[o0][o1][o2]")
    for j, t in enumerate(marks):
        fc.append(f"[o{j}]adelay={int(t * 1000)}:all=1[d{j}]")
    fc.append(f"[{ib}:a]asetrate={round(44100 * pl['bed_pitch'])},aresample=44100,atrim=start={pl['bed_off']}:"
              f"duration={total + 0.2:.3f},asetpts=PTS-STARTPTS,volume={pl['bed_vol']},afade=t=in:d=0.05,"
              f"afade=t=out:st={max(0, total - 0.3):.3f}:d=0.3[bd]")
    fc.append(f"[d0][d1][d2][bd]amix=inputs=4:normalize=0:duration=longest,atrim=0:{total:.3f},alimiter=limit=0.89[a]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *share_pre, *inputs, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", "[a]", "-frames:v", str(nf), "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{total:.3f}", *G.CLEAN, str(dest)]
    with gpu_slot():
        for attempt in range(2):
            try:
                subprocess.run(cmd, check=True, timeout=300, capture_output=True)
                return
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                if attempt == 1:
                    raise RuntimeError(f"ffmpeg: {getattr(e, 'stderr', b'')[-600:]!r}")


def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка готового ролика: серые 1/8 (сверка), RGB 54×96 (пустые/повторы), 17×16 (отпечатки)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    hw = ["-hwaccel", "cuda"] if HW.nvidia() else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", *hw, "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]scale={W // Q8}:{H // Q8}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // Q8, W // Q8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def frame_check(out: np.ndarray, ref: np.ndarray, pl: dict, margin: float = 1.0, junk: float = 18.0) -> list:
    """КАЖДЫЙ кадр против плана: ближайший из ±3 кадров своего куска — свой (не соседний) и не мусор."""
    if len(out) != pl["nf"]:
        return [("кадров", len(out), pl["nf"])]
    flags, j0 = [], 0
    for k, p in enumerate(pl["pieces"]):
        for t in range(p["n"]):
            j = j0 + t
            d = {dk: float(np.abs(out[j] - ref[j + dk]).mean()) for dk in range(-3, 4) if 0 <= t + dk < p["n"]}
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((j, k, "мусор", round(d[best], 1)))
            elif best != 0 and d[0] - d[best] > margin:
                flags.append((j, k, best, round(d[0] - d[best], 2)))
        j0 += p["n"]
    return flags


class Ctx:
    def __init__(self, st: Store, bank: Bank, old: Bank, out: dict, test: bool):
        self.st, self.bank, self.old, self.out, self.test = st, bank, old, out, test
        self.loaded: set[str] = set()
        self.done = 0
        self.stat = dict(pred=0, real=0, old=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0

    def sync(self, force: bool = True) -> None:
        """Подтянуть в банк ролики, принятые другими процессами/машиной (acc/*.npy)."""
        if not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        for f in ACC.glob("*.npy"):
            if f.name not in self.loaded:
                try:
                    self.bank.add(np.unpackbits(np.load(f), axis=1)[:, :256])
                    self.loaded.add(f.name)
                except (OSError, ValueError):
                    pass


def name_of(tag: str, i: int) -> str:
    return f"kolibri_{tag}_{i:03d}_{ID}.mp4"


def dest_of(ctx: Ctx, tag: str, i: int) -> Path:
    if tag == "test":
        return ctx.out["test"] / name_of(tag, i)
    return ctx.out[tag][(i - 1) // 200] / name_of(tag, i)


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def fit(ctx: "Ctx", pl: dict, rr: random.Random, rounds: int = 60) -> tuple[bool, torch.Tensor | None, int]:
    """Прогноз на видеокарте: слой, клетки кусков; перебор кадрирования/места совпавших кусков, пока кадров рядом с
    принятыми ≤ ACC_MAX (обе стороны) и с прошлыми Kolibri ≤ OLD_MAX. → (ок, прогноз ±1 прямые+зеркальные, кругов)."""
    st = ctx.st
    ok = False
    q = None
    layer_t(pl)
    for p in pl["pieces"]:
        piece_pred(st, p)
    fails = [0] * len(pl["pieces"])
    for _rnd in range(rounds):                         # прогноз на видеокарте: перебор кадрирования совпавших кусков
        with BANK_LOCK:
            ctx.sync(force=False)
            bm, wn = pair_hits(q := bits_t(all_cells(pl)), ctx.bank, THR_PRED, ACC_MAX)
        om, wo = pair_hits(q, ctx.old, THR_PRED, OLD_MAX, rev=False)
        if wn <= ACC_MAX and wo <= OLD_MAX:
            ok = True
            break
        hm = bm | om
        bad, j0 = [], 0
        for k, p in enumerate(pl["pieces"]):
            if hm[j0:j0 + p["n"]].any():
                bad.append(k)
            j0 += p["n"]
        if not bad:                                # совпали только «в обратную сторону» — менять всё
            bad = list(range(len(pl["pieces"])))
        with ctx.lock:
            for k in bad:
                kk = "k_" + pl["pieces"][k]["kind"]
                ctx.stat[kk] = ctx.stat.get(kk, 0) + 1
        for k in bad:
            p = pl["pieces"][k]
            fails[k] += 1
            if fails[k] >= 3 and p["kind"] in ("world", "panel", "hook"):   # другое место того же банка
                P = st.pools[p["src"]]
                runs = P["world"] if p["kind"] in ("world", "hook") else P["panel"]
                f = _pick(rr, runs, p["n"])
                if f is not None:
                    p["f0"] = f
                fails[k] = 0
            elif fails[k] >= 3 and p["kind"] in ("dialog", "map") + FINALS:
                a, b = (st.pools["FN"][p["kind"]] if p["src"] == "FN" else st.pools[p["src"]]["run"])
                p["f0"] = rr.randint(a, max(a, b - p["n"]))
            roll_crop(rr, p)
            piece_pred(st, p)
        with ctx.lock:
            ctx.stat["pred"] += 1
    return ok, q, _rnd


def build_one(ctx: Ctx, tag: str, i: int) -> str:
    name = name_of(tag, i)
    dest = dest_of(ctx, tag, i)
    keep = JOBS_DIR / f"{tag}_{i:03d}"
    st = ctx.st
    for att in range(int(os.environ.get("K_ATT", "12"))):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        seed = ({"yt": 1, "tt": 2, "test": 3}[tag] * 100000 + i) * 100 + att + int(os.environ.get("K_SEED", "0")) * 7919
        pl = plan(st, tag, i, seed)
        rr = random.Random(seed * 7 + 1)
        ok = False
        with GPU_SEM, torch.no_grad():
            ok, _q, _r = fit(ctx, pl, rr)
            if ok:
                refg = all_ref(pl)
                pl["_rgba"].cpu().numpy().tofile(keep / "layer.rgba")
        for p in pl["pieces"]:
            p.pop("_c", None)
            p.pop("_r", None)
        for k_ in [k for k in pl if k.startswith("_")]:
            pl.pop(k_, None)
        HW.empty_cache()
        if not ok:
            print(f"  {name} попытка {att}: прогноз не сошёлся за 60 кругов", flush=True)
            continue
        tmp = keep / "out.mp4"
        render(pl, keep, tmp)
        G_, R_, H_ = decode_checks(tmp, keep)
        bad = G.bad_frames_arr(R_)
        fr = frame_check(G_, refg, pl)
        if bad or fr:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {name} попытка {att}: bad {bad[:4]} кадры {fr[:6]}", flush=True)
            if ctx.test and os.environ.get("K_KEEP_FAIL"):
                shutil.copy(tmp, ctx.out["test"] / f"FAIL_{name}")
            continue
        hd, hm_ = hash01(H_)
        q = torch.from_numpy(np.concatenate([hd, hm_]).astype(np.float32) * 2 - 1).to(GDEV).to(BDT)
        part = Path(str(dest) + f".part_{NODE.HOST}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), str(part))
        with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, NODE.shared_lock(ACC / ".bank.lock"):
            ctx.sync()
            _, nn = pair_hits(q, ctx.bank, THR, ACC_MAX)
            _, no = pair_hits(q, ctx.old, THR, OLD_MAX, rev=False)
            if (nn > ACC_MAX or no > OLD_MAX) and not ctx.test:
                with ctx.lock:
                    ctx.stat["real" if nn > ACC_MAX else "old"] += 1
                print(f"  {name} попытка {att}: готовый похож (новые {nn}, прошлые {no})", flush=True)
                part.unlink(missing_ok=True)
                continue
            ctx.bank.add(hd)
            ACC.mkdir(parents=True, exist_ok=True)
            os.replace(part, dest)
            if not ctx.test:
                NODE.save_atomic(ACC / f"{name}.npy", lambda t: _save_npy(t, np.packbits(hd, axis=1)))
                ctx.loaded.add(f"{name}.npy")
        pj = json.dumps(dict(pl, host=NODE.HOST), ensure_ascii=False)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{tag}_{i:03d}.json").write_text(pj, encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        return f"{name} (попытка {att}, новые {nn}, прошлые {no}, {NODE.HOST})"
    raise RuntimeError(f"{name}: попытки кончились без приёмки")


def qa_sheet(files: list[Path], dest: Path) -> None:
    """QA-лист: каждый ролик — кадры через 0.5 с с зонами интерфейса (draw_overlay)."""
    rows = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", "fps=2,scale=270:480", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270, 3)
        rows.append([draw_overlay(Image.fromarray(x)) for x in fr])
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 270, len(rows) * 480), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 270, y * 480))
    sheet.save(dest, quality=82)


def load_old(old: Bank) -> int:
    d = np.load(OLD, allow_pickle=True)["d"].item()
    for v in d.values():
        old.add(np.asarray(v[0])[:, 0])
    return len(d)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", default="", help="через запятую: tag_i — собрать только эти (пересборка)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--probe", type=int, default=0, help="ёмкость: N планов (tt/yt по очереди) только прогнозом, без сборки")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    if a.prep:
        prep()
        return 0
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}"
          + (" (из общей папки)" if NODE.REMOTE else ""), flush=True)
    for px in PX:                                          # плашка вне безопасной зоны — сразу ошибка
        for cy in (CY[0] - 6, CY[-1] + 6):
            if bad := check_box(W, H, plate_pos(px, cy)[2]):
                raise SystemExit(f"плашка {px}px cy {cy}: {bad}")
    t0 = time.time()
    prog("подготовка: кадры исходников в видеокарту", 0, None)
    st = Store()
    old = Bank(600000)
    print(f"хранилище: {sum(len(v) for v in st.g.values())} кадров; прошлых Kolibri: {load_old(old)} роликов, "
          f"{old.n} кадров ({time.time() - t0:.0f} с)", flush=True)
    bank = Bank(800 * 215)
    if a.probe:
        ctx = Ctx(st, bank, old, {}, True)
        t1, acc, rounds, fails = time.time(), 0, [], 0
        for k in range(1, a.probe + 1):
            tag, i = ("tt", "yt")[k % 2], (k + 1) // 2
            for att in range(6):
                seed = ({"yt": 1, "tt": 2}[tag] * 100000 + i) * 100 + att + 777
                pl = plan(st, tag, i, seed)
                with torch.no_grad():
                    ok, q, r = fit(ctx, pl, random.Random(seed * 7 + 1))
                if ok:
                    with BANK_LOCK:
                        bank.add((q[:len(q) // 2] > 0).cpu().numpy().astype(np.uint8))
                    acc += 1
                    rounds.append(r + att * 60)
                    break
                fails += 1
            if k % 50 == 0:
                print({kk: v for kk, v in ctx.stat.items() if kk.startswith("k_")}, flush=True)
                print(f"  {k}: принято {acc}, кругов в среднем {np.mean(rounds):.1f} (последние 50: "
                      f"{np.mean(rounds[-50:]):.1f}, макс {max(rounds[-50:])}), не сошлось {fails}, {time.time() - t1:.0f} с",
                      flush=True)
            HW.empty_cache()
        return 0
    if a.test:
        out = {"test": WORK / "test"}
        out["test"].mkdir(parents=True, exist_ok=True)
        jobs = [("test", k) for k in range(1, a.test + 1)]
    else:
        out = {t: [ROOT / "output" / f"{ID}_kolibri_{t.upper()}_200_p{k}" for k in (1, 2)] for t in ("tt", "yt")}
        jobs = [(t, k) for t, n in (("tt", a.tt), ("yt", a.yt)) for k in range(1, n + 1)]
        if a.only:
            want = set(a.only.split(","))
            jobs = [j for j in jobs if f"{j[0]}_{j[1]}" in want]
    ctx = Ctx(st, bank, old, out, bool(a.test))
    if not a.test:
        ctx.sync()
        print(f"в банке принятых: {bank.n} кадров", flush=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else ("redo" if a.only else "1")))
    total = len(jobs)
    errors = []
    t_build = time.time()
    last_ec = time.time()

    def claimed(tag: str, i: int):
        key = f"{tag}_{i:03d}"
        if not claims.take(key):
            return None
        try:
            if not a.test and not a.only and dest_of(ctx, tag, i).exists() and (ACC / f"{name_of(tag, i)}.npy").exists():
                claims.done(key)
                return None
            msg = build_one(ctx, tag, i)
            claims.done(key)
            return msg
        except BaseException:
            claims.drop(key)
            raise
    left = list(jobs)
    tries: dict = {}
    while left:
        with ThreadPoolExecutor(a.jobs) as ex:
            futs = {ex.submit(claimed, *j): j for j in left}
            for f in as_completed(futs):
                j = futs[f]
                try:
                    msg = f.result()
                    if msg is None:
                        continue
                    el = time.time() - t_build
                    print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин "
                          f"{ctx.stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[j] = tries.get(j, 0) + 1
                    if tries[j] >= 2:
                        errors.append((j, repr(e)))
                    print(f"  ОШИБКА {j}: {e}\n{traceback.format_exc()[-800:]}", flush=True)
                prog(f"1628 Kolibri: сборка + проверка каждого кадра {ctx.stat}", ctx.done, total)
                if time.time() - last_ec > 10:
                    HW.empty_cache()
                    last_ec = time.time()
        left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:03d}") and tries.get(j, 0) < 2]
        if left and all(claims.busy_elsewhere(f"{t}_{k:03d}") for t, k in left):
            prog(f"жду соседа: {len(left)} роликов собирает другая машина", ctx.done, total)
            time.sleep(15)
    n_all = sum(claims.is_done(f"{t}_{k:03d}") for t, k in jobs)
    print(f"всего готово (все машины): {n_all} из {total}", flush=True)
    if a.test:
        files = sorted(out["test"].glob("kolibri_*.mp4"))
        qa_sheet(files, WORK / "test_qa.jpg")
        print(f"QA-лист: {WORK / 'test_qa.jpg'}", flush=True)
    prog("готово", ctx.done, total)
    print(f"ГОТОВО: {ctx.done} из {total}, ошибок {len(errors)}, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    for e in errors:
        print("  ", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
