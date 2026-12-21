#!/usr/bin/env python3
"""
1633 Kolibri (Idle Bank Tycoon) — 400 TT + 400 YT по 200 в папке, схожесть 0–1 % (ночь 18→19.11).

Реф (@viacosfxwjd 7708743005548596494) = наш Kolibri 2 TT (build_kolibri2.py): часть 1 — трейлерная нарезка одного
фильма в полосе на чёрном, плашка «what the ad promised / vs what i got 😭», трек рефа до удара (4.05 с); часть 2 —
игра (мир → финал: новый банк / 220.15M / 657.43ad) и «…and i still can't put it down».
ТЗ: «вторую часть ускоряем и обрезаем на 2с» →
  • часть 2 = ровно 48 кадров (2.0 с) ×2 ТОЧНЫМ прореживанием: заготовки output/_work/k1633/fast2 = каждый 5-й кадр
    исходника 59.94 к/с, читаются со скоростью 1 (без повторов/пропусков);
  • выход 24000/1001 к/с: фильмы (23.976 к/с) идут кадр в кадр, без дублей 24→30;
  • 145 кадров (97 + 48): одна общая пара кадров = 1.38 % → приёмка 0 общих кадров (40 бит) с новыми и прошлыми
    Kolibri/Calibri (output/_work/1628/old30.npz) и 1628 (new30.npz).
Уникальность: у ролика своя полоса фильма (высота 960–1120, верх 500–640), своё кадрирование каждого плана
(зум 1.0–1.45, центр 0.3–0.7) и медленный сдвиг внутри плана, свой зум/сдвиг игры, «поле света» (moveon v2, 1628).
Рецепт быстрой партии (1628/moveon v2): кадры исходников в памяти (фильмы 1/4 — видеокарта, игра 1/6 — mmap) →
прогноз отпечатков и эталон сверки на видеокарте; ffmpeg: cuvid -crop -resize (кадры в память) → crop со сдвигом,
pad, concat → слои (поле + плашки) overlay в памяти → NVENC; одна распаковка готового на все проверки (bad_frames +
покадровая сверка с планом + отпечатки). Две машины: заявки core/farm_node.Claims, банк acc/*.npy под acc/.bank.lock.

  python build_1633_kolibri.py --prep
  python build_1633_kolibri.py --probe 800              # ёмкость прогнозом
  python build_1633_kolibri.py --test 6                 # → output/_work/k1633/test (+ QA-лист)
  python build_1633_kolibri.py --tt 400 --yt 400 --jobs 6
  python farm_jobs.py run --hosts ttshop --copies 3 build_1633_kolibri.py --tt 400 --yt 400 --jobs 4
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

W, H = 1080, 1920
FR, TB = "24000/1001", "1001/24000"
FPS = 24000 / 1001
ID = "1633"
WORK = ROOT / "output" / "_work" / "k1633"
MOV, FAST, PREP, ACC = WORK / "mov", WORK / "fast2", WORK / "prep", WORK / "acc"
OLD_FILES = [ROOT / "output" / "_work" / "1628" / "old30.npz", ROOT / "output" / "_work" / "1628" / "new30.npz"]
JOBS_DIR = NODE.local_dir(WORK / "jobs")
N_MOV, N_GAME = 97, 48                                    # 4.046 с до удара трека рефа + 2.002 с игры
NF = N_MOV + N_GAME
N_END = 30                                                 # «…and i still can't put it down» — последние 1.25 с
Q8 = 8
THR, THR_PRED = int(os.environ.get("K_THR", "40")), int(os.environ.get("K_THR_PRED", "44"))
ACC_MAX, OLD_MAX = int(os.environ.get("K_ACC_MAX", "0")), int(os.environ.get("K_OLD_MAX", "0"))
STEP = 5 * 1001 / 60000                                    # секунд исходника на кадр заготовки fast2 (×2)
SRC = ROOT / "downloads" / "calibri" / "src"
NEW, B03, B06, B11 = "IBT_new-account.mp4.mp4", "IBT_bank-03.mp4", "IBT_bank-06.mp4", "IBT_bank-11.mp4"
GAME = {"B03": (B03, 32.0), "B06": (B06, 25.0), "B11": (B11, 25.0), "NW": (NEW, 185.0),     # (файл, время кадра 0)
        "FN": (NEW, 843.0), "FM": (B03, 601.8), "FA": (B11, 560.0)}
WORLD = ("B03", "B06", "B11", "NW")
RANGES_K2 = {NEW: (185, 820), B03: (32, 595), B06: (18, 860), B11: (12, 690)}   # build_calibri_reels.RANGES
REF_SOUND = ROOT / "downloads" / "calibri2" / "ref" / "ref_sound.mp3"
REF_T0 = 0.09
HOOK = "what the ad promised\nvs what i got 😭"            # реф дословно
ENDING = "…and i still can't put it down"
HOOK_PX, END_PX = 58, 52
FINALS = ("new", "m220", "new", "ad657")                    # 50 / 25 / 25 % (220.15M — в сотнях прошлых Kolibri: тесно)

_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


def probe_size(p: Path) -> tuple[int, int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,nb_read_packets", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip().split(",")
    return int(out[0]), int(out[1]), int(out[2])


# ======================= подготовка (один раз) =======================
def _gray(path: Path, w: int, h: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *G.gpu_input(path, resize=(w, h)), "-vf", "format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


def prep() -> None:
    PREP.mkdir(parents=True, exist_ok=True)
    mok = json.loads((ROOT / "downloads" / "calibri2" / "montage_ok.json").read_text(encoding="utf-8"))
    meta = {"mov": {}, "game": {}}

    def mov_one(item):
        name, k = item
        p = MOV / f"{name}_{k}.mp4"
        sw, sh, n = probe_size(p)
        w4, h4 = G._even(sw / 4), G._even(sh / 4)
        dest = PREP / f"mov_{name}_{k}.npy"
        if not dest.exists():
            np.save(dest, _gray(p, w4, h4))
        a = np.load(dest).astype(np.int16)
        d = np.abs(np.diff(a, axis=0)).mean((1, 2))
        n_ok = len(a)                                     # повтор кадра у конца окна (хвост цикла decimate) — отрезать
        for r in range(len(d)):
            if d[r] < 0.35 and r + 1 >= 0.5 * len(a):
                n_ok = r + 1
                break
        return f"{name}_{k}", [int(n_ok), sw, sh]

    def game_one(key):
        p = FAST / f"{key}.mp4"
        dest = PREP / f"{key}_g6.npy"
        if not dest.exists():
            np.save(dest, _gray(p, W // 6, H // 6))
        return key, int(np.load(dest, mmap_mode="r").shape[0])

    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for key, v in ex.map(mov_one, [(nm, k) for nm, ws in mok.items() for k in range(len(ws))]):
            meta["mov"][key] = v
        for key, n in ex.map(game_one, list(GAME)):
            meta["game"][key] = n
    print(f"кадры: фильмы {sum(v[0] for v in meta['mov'].values())}, игра {meta['game']} ({time.time() - t0:.0f} с)", flush=True)
    # мир: проверенные куски Kolibri 2 (game_pool.json — каждый кадр 30 к/с прошёл детектор) → кадры заготовок fast2
    pool = json.loads((ROOT / "downloads" / "calibri2" / "game_pool.json").read_text(encoding="utf-8"))
    world = {k: [] for k in WORLD}
    by_file = {GAME[k][0]: k for k in WORLD}
    for g in pool:
        k = by_file.get(g["file"])
        lo_, hi_ = RANGES_K2[g["file"]]
        if k is None or not (lo_ <= g["start"] and g["start"] + g["max_src"] <= hi_):   # как build_kolibri2.load_ok
            continue
        t0_ = GAME[k][1]
        a = math.ceil((g["start"] + 0.05 - t0_) / STEP)
        b = math.floor((g["start"] + g["max_src"] - 0.05 - t0_) / STEP)
        if a >= 0 and b <= meta["game"][k] and b - a >= 24:
            world[k].append([a, b])
    # финалы: окна по листам fin_*.png (время исходника) + склейка в FA по кадрам
    fa = np.load(PREP / "FA_g6.npy").astype(np.int16)
    d = np.abs(np.diff(fa, axis=0)).mean((1, 2))
    cut = int(np.argmax(d[:12])) + 1                      # смена вида (мост → хранилище) около 560.35
    ix = lambda key, t: int(round((t - GAME[key][1]) / STEP))  # noqa: E731
    pools = dict(world=world,
                 FN=dict(dialog=[ix("FN", 843.7), ix("FN", 846.95)], map_end=[ix("FN", 853.45), ix("FN", 853.95)],
                         map_lo=ix("FN", 849.3)),
                 FM=dict(run=[ix("FM", 602.2), ix("FM", 604.0)]),            # дальше камера едет, 220.15M всплывает под плашки
                 FA=dict(run=[cut + 1, min(meta["game"]["FA"], ix("FA", 562.2))]))
    print("финалы:", {k: v for k, v in pools.items() if k != "world"}, f"FA склейка на кадре {cut} (diff {d[cut - 1]:.0f})",
          flush=True)
    print("мир:", {k: (len(v), sum(b - a for a, b in v)) for k, v in world.items()}, flush=True)
    (PREP / "pools.json").write_text(json.dumps(dict(meta=meta, pools=pools)), encoding="utf-8")
    ref = WORK / "ref_part.wav"
    if not ref.exists():
        L = N_MOV / FPS
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{REF_T0:.3f}", "-i", str(REF_SOUND), "-t", f"{L + 0.4:.3f}",
                        "-af", f"atrim=0:{L:.5f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
                               f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,afade=t=out:st={L - 0.04:.4f}:d=0.04",
                        "-c:a", "pcm_s16le", str(ref)], check=True)
    sheet_finals()


def sheet_finals() -> None:
    """QA: кадры заготовок финалов (через 2) с номерами — проверить окна глазами."""
    from PIL import ImageDraw
    tiles = []
    for key in ("FN", "FM", "FA"):
        g = np.load(PREP / f"{key}_g6.npy", mmap_mode="r")
        for f in range(0, len(g), 2 if key != "FN" else 3):
            tiles.append((Image.fromarray(np.asarray(g[f])).convert("RGB").resize((90, 160)), f"{key}:{f}"))
    cols = 24
    sheet = Image.new("RGB", (cols * 90, math.ceil(len(tiles) / cols) * 160), "black")
    dr = ImageDraw.Draw(sheet)
    for i, (im, lab) in enumerate(tiles):
        x, y = (i % cols) * 90, (i // cols) * 160
        sheet.paste(im, (x, y))
        dr.text((x + 2, y + 2), lab, fill=(255, 255, 0))
    sheet.save(WORK / "finals_sheet.jpg", quality=85)


# ======================= текст и поле света =======================
TEXT_LOCK = threading.Lock()
_TXT: dict = {}


def plate(kind: str) -> tuple[Image.Image, int]:
    with TEXT_LOCK:
        if kind not in _TXT:
            import build_drops_beats_reels as DB
            _TXT[kind] = DB.plate(HOOK if kind == "hook" else ENDING, HOOK_PX if kind == "hook" else END_PX)
        return _TXT[kind]


def plate_pos(kind: str, cy: int) -> tuple[int, int, tuple[int, int, int, int]]:
    im, q = plate(kind)
    x, y = (W - im.width) // 2, cy - im.height // 2
    pad = int(0.42 * q)
    return x, y, (x + pad, y + pad // 2, x + im.width - pad, y + im.height - pad // 2)


FQ = 4
BAR_LO, BAR_CELL, BAR_WAVE = float(os.environ.get("K_BAR_LO", "0.012")), float(os.environ.get("K_BAR_CELL", "0.03")), \
    float(os.environ.get("K_BAR_WAVE", "0.012"))     # подсветка чёрных полей (доля белого)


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
    дорос до 8 ГБ видеопамяти). Запрос — прямые и зеркальные кадры кандидата. (Копия build_1628_kolibri.Bank.)"""
    CH = 131072

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=GDEV)
        self.n = 0
        self.nv = 0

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


def pair_hits(q: torch.Tensor, bank: Bank, thr: int, limit: int, rev: bool = True) -> tuple[np.ndarray, int]:
    """Схожесть ПО ПАРАМ (как check_uniq_allframes): кадры кандидата, узнанные в ролике банка, + кадры ролика,
    узнанные в кандидате. q (2n,256) ±1: прямые, затем зеркальные. → (маска кадров кандидата из-за пар > limit,
    худшая пара, кадров)."""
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
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


def _area_mat(n_out: int, n_in: int) -> torch.Tensor:
    """Матрица усреднения по площади n_in → n_out (как scale flags=area): доли перекрытия клеток."""
    m = np.zeros((n_out, n_in), np.float32)
    s = n_in / n_out
    for o in range(n_out):
        a, b = o * s, (o + 1) * s
        for i in range(int(a), min(n_in, math.ceil(b))):
            m[o, i] = max(0.0, min(b, i + 1) - max(a, i))
        m[o] /= m[o].sum()
    return torch.from_numpy(m).to(GDEV)


RY, RX = _area_mat(16, H // 4), _area_mat(17, W // 4)       # 1/4 кадра → клетки отпечатка 16×17


class Store:
    """Кадры: фильмы (серые 1/4) — в видеокарте; игра (серые 1/6) — mmap, в видеокарту только нужные куски."""

    def __init__(self):
        d = json.loads((PREP / "pools.json").read_text(encoding="utf-8"))
        self.meta, self.pools = d["meta"], d["pools"]
        self.mv = {k: torch.from_numpy(np.load(PREP / f"mov_{k}.npy")).to(GDEV) for k in self.meta["mov"]}
        self.g = {k: np.load(PREP / f"{k}_g6.npy", mmap_mode="r") for k in GAME}
        mok = json.loads((ROOT / "downloads" / "calibri2" / "montage_ok.json").read_text(encoding="utf-8"))
        self.mont = {nm: [f"{nm}_{k}" for k in range(len(ws))] for nm, ws in mok.items()}
        # ролики по нарезкам пропорционально числу кадров окон (у длинных нарезок больше места)
        wt = {nm: sum(self.meta["mov"][k][0] for k in ks) for nm, ks in self.mont.items()}
        tot = sum(wt.values())
        cnt = {nm: int(800 * w / tot) for nm, w in wt.items()}
        for nm in sorted(wt, key=lambda x: -(800 * wt[x] / tot - cnt[x]))[:800 - sum(cnt.values())]:
            cnt[nm] += 1
        self.assign = [nm for nm, c in cnt.items() for _ in range(c)]
        random.Random(1633).shuffle(self.assign)

    def montage(self, tag: str, i: int) -> str:
        idx = (i - 1) * 2 + (1 if tag == "yt" else 0) if tag != "test" else (i * 137) % 800
        return self.assign[idx % len(self.assign)]


# ======================= план ролика =======================
def _pick(rng: random.Random, runs: list, n: int) -> int | None:
    cand = [(a, b) for a, b in runs if b - a >= n]
    if not cand:
        return None
    a, b = rng.choices(cand, weights=[b - a - n + 1 for a, b in cand])[0]
    return rng.randint(a, b - n)


def cut_shots(st: Store, nm: str, rng: random.Random) -> list[dict]:
    """Нарезка 97 кадров из окон нарезки (порядок окон сохраняется, последнее — самый сильный удар — всегда)."""
    keys = st.mont[nm]
    nk = [st.meta["mov"][k][0] - 1 for k in keys]
    last = len(keys) - 1
    sel = list(range(len(keys)))
    for _ in range(60):
        k_ = rng.randint(min(2, last), min(4, last))
        s = sorted(rng.sample(range(last), k_)) + [last]
        if sum(nk[k] for k in s) >= N_MOV + 6:
            sel = s
            break
    tot = sum(nk[k] for k in sel)
    n = [min(nk[k], max(11, round(N_MOV * nk[k] / tot))) for k in sel]
    while sum(n) != N_MOV:
        j = rng.randrange(len(sel))
        if sum(n) < N_MOV and n[j] < nk[sel[j]]:
            n[j] += 1
        elif sum(n) > N_MOV and n[j] > min(11, nk[sel[j]]):
            n[j] -= 1
    return [dict(src=keys[k], kind="mov", f0=rng.randint(0, nk[k] - nn), n=nn) for k, nn in zip(sel, n)]


def roll_crop(rng: random.Random, p: dict, pl: dict) -> dict:
    """Кадрирование куска + медленный сдвиг внутри него. Окно распаковки RW×RH (cuvid -crop -resize), из него
    вырезается выход ow×oh со сдвигом (ax,ay) → (bx,by). Все числа чётные."""
    kind = p["kind"]
    if kind == "mov":
        sw, sh = st_size(pl, p)
        ow, oh = W, pl["bh"]
        mx, my = 32, G._even(32 * oh / W)
        z = rng.uniform(1.0, 1.45)
    else:
        sw, sh = W, H
        ow, oh = W, H
        mx, my = 32, 56
        z = {"world": rng.uniform(1.0, 1.3), "dialog": rng.uniform(1.0, 1.3), "m220": rng.uniform(1.15, 1.3)}.get(kind, rng.uniform(1.0, 1.22))
    RW, RH = ow + 2 * mx, oh + 2 * my
    ch = sh / z
    cw = ch * RW / RH
    if cw > sw:
        cw, ch = sw, sw * RH / RW
    if kind == "mov":
        x = min(max(0.0, rng.uniform(0.3, 0.7) * sw - cw / 2), sw - cw)
        y = (sh - ch) * rng.uniform(0.15, 0.85)
    elif kind == "world":
        x, y = (sw - cw) * rng.random(), (sh - ch) * rng.random()
    else:                                                  # финалы: цифры/замок/значки ниже плашек — кадр от верха
        x, y = (sw - cw) * rng.uniform(0.2, 0.8), (sh - ch) * rng.uniform(0.0, {"dialog": 0.3, "m220": 0.05}.get(kind, 0.1))
    cw_, ch_ = G._even(cw), G._even(ch)
    x_, y_ = min(G._even(x), sw - cw_), min(G._even(y), sh - ch_)
    p.update(crop=(x_, y_, cw_, ch_), rs=(RW, RH), out=(ow, oh), z=round(z, 3),
             pan=(rng.randint(0, 2 * mx), rng.randint(0, 2 * my), rng.randint(0, 2 * mx), rng.randint(0, 2 * my)))
    return p


def st_size(pl: dict, p: dict) -> tuple[int, int]:
    return tuple(pl["_st"].meta["mov"][p["src"]][1:3]) if "_st" in pl else tuple(pl["msz"][p["src"]])


def plan(st: Store, tag: str, i: int, seed: int) -> dict:
    rng = random.Random(seed)
    P = st.pools
    nm = st.montage(tag, i)
    by = 4 * rng.randint(125, 160)                         # верх полосы фильма 500–640
    bh = 8 * rng.randint(120, 140)                         # высота 960–1120
    while by + bh > 1720:
        bh -= 8
    shots = cut_shots(st, nm, rng)
    fin = FINALS[(i + (2 if tag == "yt" else 0)) % len(FINALS)]
    if fin == "new":
        d0, d1 = P["FN"]["dialog"]
        nd = rng.randint(5, 8)
        e0, e1 = P["FN"]["map_end"]
        e = rng.randint(e0, e1)
        nm_ = rng.randint(22, min(27, e - P["FN"]["map_lo"]))
        finals = [dict(src="FN", kind="dialog", f0=rng.randint(d0, d1 - nd), n=nd),
                  dict(src="FN", kind="map", f0=e - nm_, n=nm_)]
    else:
        key = "FM" if fin == "m220" else "FA"
        a, b = P[key]["run"]
        nn = rng.randint(min(16, b - a), min(21, b - a)) if fin == "m220" else rng.randint(min(18, b - a), min(24, b - a))
        finals = [dict(src=key, kind=fin, f0=rng.randint(a, b - nn), n=nn)]
    nw = N_GAME - sum(p["n"] for p in finals)
    wk = rng.choice([k for k in WORLD if any(b - a >= nw for a, b in P["world"][k])])
    world = dict(src=wk, kind="world", f0=_pick(rng, P["world"][wk], nw), n=nw)
    pl = dict(tag=tag, i=i, seed=seed, montage=nm, fin=fin, by=by, bh=bh, pieces=shots + [world] + finals,
              fseed=rng.randrange(10 ** 9), msz={k: st.meta["mov"][k][1:3] for k in st.mont[nm]})
    for p in pl["pieces"]:
        roll_crop(rng, p, pl)
    ph = plate("hook")[0].height
    pl["hook_cy"] = by - rng.randint(14, 40) - ph // 2
    pl["end_cy"] = pl["hook_cy"] + ph // 2 + rng.randint(28, 50) + plate("end")[0].height // 2
    assert sum(p["n"] for p in pl["pieces"]) == NF
    return pl


def layers_t(pl: dict) -> None:
    """Три слоя ролика (видеокарта): A — фильм (поле света только на полосе + плашка), B — игра (поле + плашка),
    C — конец игры (+ «…and i still can't put it down»). → _rgba[3], для прогноза _a4/_c4 (1/4 кадра)."""
    rng = random.Random(pl["fseed"])
    wv, cf = wave_field(rng), cell_field(rng)
    v = torch.from_numpy(0.045 * wv + 0.05 * (cf * 2 - 1)).to(GDEV)[None, None]
    v = TF.interpolate(v, size=(H, W), mode="bilinear", align_corners=False)[0, 0]
    a0 = v.abs().clamp(0, 1)
    c0 = (v < 0).float()                                   # белый — осветление, чёрный — затемнение
    cb, wb = cell_field(rng), wave_field(rng)
    bar = torch.from_numpy(BAR_LO + BAR_CELL * cb + BAR_WAVE * (0.5 + 0.5 * wb)).to(GDEV)[None, None]
    pl["_bar"] = TF.interpolate(bar, size=(H, W), mode="bilinear", align_corners=False)[0, 0].clamp(0, 1)
    pl["_rgba"], pl["_a4"], pl["_c4"], boxes = [], [], [], []
    for L in range(3):
        a, col = a0.clone(), c0.clone()
        rgb = torch.zeros((H, W, 3), device=GDEV)
        if L == 0:                                         # чёрные поля: еле заметная неровная подсветка (белый
            # 1–5 %, клетки отпечатка): иначе 7 из 16 строк отпечатка у всех роликов одинаковые (нули) и пары
            # различаются только полосой фильма (замер 19.11: 60 перекадрирований фильма на ролик)
            bar = torch.ones(H, dtype=torch.bool, device=GDEV)
            bar[pl["by"]:pl["by"] + pl["bh"]] = False
            a[bar] = pl["_bar"][bar]
            col[bar] = 1.0                                 # белый
        rgb[:] = (col * 255)[..., None]
        for kind, cy in (("hook", pl["hook_cy"]),) + ((("end", pl["end_cy"]),) if L == 2 else ()):
            im, _q = plate(kind)
            x, y, box = plate_pos(kind, cy)
            if L == 2 or kind == "hook":
                boxes.append(box)
            t = torch.from_numpy(np.asarray(im, np.uint8).copy()).to(GDEV).float() / 255
            h, w = t.shape[:2]
            ta = t[..., 3]
            sl = (slice(y, y + h), slice(x, x + w))
            a_old = a[sl].clone()
            a[sl] = ta + a_old * (1 - ta)
            col_rgb = rgb[sl]
            rgb[sl] = torch.where(a[sl][..., None] > 0,
                                  (t[..., :3] * 255 * ta[..., None] + col_rgb * (a_old * (1 - ta))[..., None])
                                  / a[sl].clamp(min=1e-6)[..., None], col_rgb)
        rgba = torch.zeros((H, W, 4), dtype=torch.uint8, device=GDEV)
        rgba[..., :3] = rgb.round().clamp(0, 255).to(torch.uint8)
        rgba[..., 3] = (a * 255).round().to(torch.uint8)
        pl["_rgba"].append(rgba)
        gray = rgba[..., :3].float() @ torch.tensor([0.299, 0.587, 0.114], device=GDEV)
        A = rgba[..., 3].float() / 255
        pl["_a4"].append(TF.avg_pool2d((1 - A)[None, None], 4)[0, 0])
        pl["_c4"].append(TF.avg_pool2d((A * gray)[None, None], 4)[0, 0])
    pl["boxes"] = boxes


def seg_of(j: int) -> int:
    return 0 if j < N_MOV else (2 if j >= NF - N_END else 1)


def piece_pred(st: Store, pl: dict, p: dict, j0: int) -> None:
    """Кусок → кадры 1/4 со слоем (roi_align по кадрам хранилища), клетки 16×17 (_c) и эталон 1/8 (_r)."""
    n = p["n"]
    if p["kind"] == "mov":
        arr = st.mv[p["src"]]
        sw, sh = st.meta["mov"][p["src"]][1:3]
        sel = arr[p["f0"]:p["f0"] + n]
    else:
        g = st.g[p["src"]]
        sw, sh = W, H
        sel = torch.from_numpy(np.ascontiguousarray(g[p["f0"]:p["f0"] + n])).to(GDEV)
    if len(sel) < n:
        raise RuntimeError(f"кусок за концом {p['src']} {p['f0']}+{n}")
    fy, fx = sel.shape[1] / sh, sel.shape[2] / sw
    x, y, cw, ch = p["crop"]
    RW, RH = p["rs"]
    ow, oh = p["out"]
    ax, ay, bx, byy = p["pan"]
    sx, sy = cw / RW, ch / RH
    bxs = []
    for j in range(n):
        t = j / (n - 1) if n > 1 else 0.0
        ox = (int(ax + (bx - ax) * t)) & ~1               # как crop: целое, вниз до чётного
        oy = (int(ay + (byy - ay) * t)) & ~1
        bxs.append([j, (x + ox * sx) * fx, (y + oy * sy) * fy, (x + (ox + ow) * sx) * fx, (y + (oy + oh) * sy) * fy])
    b = torch.tensor(bxs, dtype=torch.float32, device=GDEV)
    img = roi_align(sel.float()[:, None], b, (oh // 4, ow // 4), spatial_scale=1.0, sampling_ratio=2, aligned=True)[:, 0]
    fr = torch.zeros((n, H // 4, W // 4), device=GDEV)
    if p["kind"] == "mov":
        fr[:, pl["by"] // 4:pl["by"] // 4 + oh // 4] = img
    else:
        fr[:] = img
    for j in range(n):
        s = seg_of(j0 + j)
        fr[j] = fr[j] * pl["_a4"][s] + pl["_c4"][s]
    p["_c"] = torch.einsum("rh,nhw,cw->nrc", RY, fr, RX)
    p["_r"] = TF.avg_pool2d(fr[:, None], 2)[:, 0]


def pred_all(st: Store, pl: dict, ks=None) -> None:
    j0 = 0
    for k, p in enumerate(pl["pieces"]):
        if ks is None or k in ks:
            piece_pred(st, pl, p, j0)
        j0 += p["n"]


def all_cells(pl: dict) -> torch.Tensor:
    return torch.cat([p["_c"] for p in pl["pieces"]])


def all_ref(pl: dict) -> np.ndarray:
    return torch.cat([p["_r"] for p in pl["pieces"]]).cpu().numpy()


# ======================= сборка и проверки =======================
def src_path(p: dict) -> Path:
    return MOV / f"{p['src']}.mp4" if p["kind"] == "mov" else FAST / f"{p['src']}.mp4"


def render(pl: dict, keep: Path, dest: Path) -> None:
    inputs, fc = [], []
    nv = HW.nvidia()
    share_pre = ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"] if nv else []
    share_in = ["-hwaccel", "cuda", "-hwaccel_device", "gpu"] if nv else []
    for i, p in enumerate(pl["pieces"]):
        gi = G.gpu_input(src_path(p), crop=p["crop"], resize=p["rs"], ss=max(0.0, (p["f0"] - 0.5) / FPS))
        inputs += share_in + gi
        n = p["n"]
        ow, oh = p["out"]
        ax, ay, bx, byy = p["pan"]
        dn = max(1, n - 1)
        chain = (f"[{i}:v]fps={FR},trim=end_frame={n},setpts=PTS-STARTPTS,"
                 f"crop=w={ow}:h={oh}:x={ax}+({bx - ax})*n/{dn}:y={ay}+({byy - ay})*n/{dn}")
        if p["kind"] == "mov":
            chain += f",pad={W}:{H}:0:{pl['by']}:black"
        fc.append(chain + f",format=yuv420p,setsar=1[s{i}]")
    k = len(pl["pieces"])
    for L in range(3):
        inputs += ["-f", "rawvideo", "-video_size", f"{W}x{H}", "-framerate", FR, "-pixel_format", "rgba",
                   "-i", str(keep / f"layer{L}.rgba")]
        fc.append(f"[{k + L}:v]format=yuva420p,loop=loop={NF - 1}:size=1:start=0,settb={TB},setpts=N[l{L}]")
    fc.append("".join(f"[s{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[b]")
    fc.append(f"[b][l0]overlay=0:0:format=yuv420:enable='lte(n,{N_MOV - 1})'[o0]")
    fc.append(f"[o0][l1]overlay=0:0:format=yuv420:enable='between(n,{N_MOV},{NF - N_END - 1})'[o1]")
    fc.append(f"[o1][l2]overlay=0:0:format=yuv420:enable='gte(n,{NF - N_END})':shortest=1,trim=end_frame={NF},"
              f"setpts=PTS-STARTPTS,format=yuv420p[v]")
    # звук: трек рефа до удара (общий, −14 LUFS) → звук игры с места куска мира (обычная скорость, −17 LUFS)
    w = next(p for p in pl["pieces"] if p["kind"] == "world")
    f_, t0 = GAME[w["src"]]
    g_len = N_GAME / FPS
    inputs += ["-i", str(WORK / "ref_part.wav"), "-ss", f"{t0 + w['f0'] * STEP:.3f}", "-t", f"{g_len + 0.5:.3f}",
               "-i", str(SRC / f_)]
    ia, ib = k + 3, k + 4
    fc.append(f"[{ia}:a]aresample=44100,aformat=channel_layouts=stereo[ma]")
    fc.append(f"[{ib}:a]atrim=0:{g_len:.4f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
              f"loudnorm=I=-17:TP=-1.5:LRA=11,aresample=44100,afade=t=out:st={g_len - 0.3:.3f}:d=0.3[ga]")
    fc.append("[ma][ga]concat=n=2:v=0:a=1,alimiter=limit=0.89[a]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    total = NF / FPS
    cmd = ["ffmpeg", "-v", "error", "-y", *share_pre, *inputs, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", "[a]", "-frames:v", str(NF), "-r", FR, *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-t", f"{total:.4f}", *G.CLEAN, str(dest)]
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
    """КАЖДЫЙ кадр против плана: ближайший из ±3 кадров своего куска — свой (не соседний) и не мусор.
    Для части 2 соседние кадры плана — через 5 кадров исходника: прореживание проверяется этим же."""
    if len(out) != NF:
        return [("кадров", len(out), NF)]
    flags, j0 = [], 0
    for k, p in enumerate(pl["pieces"]):
        for t in range(p["n"]):
            j = j0 + t
            d = {dk: float(np.abs(out[j] - ref[j + dk]).mean()) for dk in range(-3, 4) if 0 <= t + dk < p["n"]}
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((j, k, "мусор", round(d[best], 1)))
            elif best != 0 and d[0] - d[best] > (margin if p["kind"] == "mov" else 3 * margin):   # игра: статичные экраны
                flags.append((j, k, best, round(d[0] - d[best], 2)))
        j0 += p["n"]
    return flags


def real_bad(bad: list, R_: np.ndarray, refg: np.ndarray) -> list:
    """bad_frames без ложных «повторов»: кадр с почти нулевой разницей к соседу — повтор, только если по ПЛАНУ эти
    кадры разные (искры/частицы на неподвижной карте нового банка дают крошечную разницу на 54×96 — это не фриз).
    Пустые/зелёные/чёрные — всегда брак."""
    out = []
    for b in bad:
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or m.mean() < 8 or b == 0 or b >= len(refg):
            out.append(b)
        elif float(np.abs(refg[b] - refg[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


class Ctx:
    def __init__(self, st: Store, bank: Bank, old: Bank, out: dict, test: bool):
        self.st, self.bank, self.old, self.out, self.test = st, bank, old, out, test
        self.loaded: set[str] = set()
        self.done = 0
        self.stat = dict(pred=0, real=0, old=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0

    def sync(self, force: bool = True) -> None:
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


def fit(ctx: Ctx, pl: dict, rr: random.Random, rounds: int = 60) -> tuple[bool, torch.Tensor | None, int]:
    """Прогноз на видеокарте; перебор кадрирования/места совпавших кусков, пока пары с принятыми ≤ ACC_MAX и с
    прошлыми Kolibri ≤ OLD_MAX кадров (порог THR_PRED строже приёмки)."""
    st = ctx.st
    ok, q = False, None
    layers_t(pl)
    pred_all(st, pl)
    fails = [0] * len(pl["pieces"])
    moves = [0] * len(pl["pieces"])
    _rnd = 0
    for _rnd in range(rounds):
        q = bits_t(all_cells(pl))
        with BANK_LOCK:
            ctx.sync(force=False)
            bm, wn = pair_hits(q, ctx.bank, THR_PRED, ACC_MAX)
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
        if not bad:
            bad = list(range(len(pl["pieces"])))
        with ctx.lock:
            for k in bad:
                kk = "k_" + pl["pieces"][k]["kind"]
                ctx.stat[kk] = ctx.stat.get(kk, 0) + 1
            ctx.stat["pred"] += 1
        for k in bad:
            p = pl["pieces"][k]
            fails[k] += 1
            if fails[k] >= 3:
                if p["kind"] == "mov":
                    nk = st.meta["mov"][p["src"]][0] - 1
                    p["f0"] = rr.randint(0, max(0, nk - p["n"]))
                elif p["kind"] == "world":
                    wk = rr.choice([w for w in WORLD if any(b - a >= p["n"] for a, b in st.pools["world"][w])])
                    p["src"], p["f0"] = wk, _pick(rr, st.pools["world"][wk], p["n"])
                elif p["kind"] == "dialog":
                    d0, d1 = st.pools["FN"]["dialog"]
                    p["f0"] = rr.randint(d0, d1 - p["n"])
                elif p["kind"] in ("m220", "ad657"):
                    moves[k] += 1
                    if moves[k] >= 2:                      # финал не помещается — другой финал той же длины
                        alt = "ad657" if p["kind"] == "m220" else "m220"
                        a, b = st.pools["FM" if alt == "m220" else "FA"]["run"]
                        if b - a >= p["n"]:
                            p.update(kind=alt, src="FM" if alt == "m220" else "FA")
                            pl["fin"] = alt
                        moves[k] = 0
                    a, b = st.pools["FM" if p["kind"] == "m220" else "FA"]["run"]
                    p["f0"] = rr.randint(a, b - p["n"])
                fails[k] = 0
            roll_crop(rr, p, pl)
        pred_all(st, pl, set(bad))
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
        with GPU_SEM, torch.no_grad():
            ok, _q, _r = fit(ctx, pl, rr)
            if ok:
                refg = all_ref(pl)
                for L in range(3):
                    pl["_rgba"][L].cpu().numpy().tofile(keep / f"layer{L}.rgba")
        for p in pl["pieces"]:
            p.pop("_c", None)
            p.pop("_r", None)
        for k_ in [k for k in pl if k.startswith("_")]:
            pl.pop(k_, None)
        HW.empty_cache()
        if not ok:
            print(f"  {name} попытка {att}: прогноз не сошёлся за 60 кругов", flush=True)
            continue
        for bx in pl["boxes"]:
            if bad := check_box(W, H, bx):
                raise RuntimeError(f"{name}: плашка вне безопасной зоны {bx}: {bad}")
        tmp = keep / "out.mp4"
        render(pl, keep, tmp)
        G_, R_, H_ = decode_checks(tmp, keep)
        bad = real_bad(G.bad_frames_arr(R_), R_, refg)
        fr = frame_check(G_, refg, pl)
        if bad or fr:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {name} попытка {att}: bad {bad[:4]} кадры {fr[:6]}", flush=True)
            if ctx.test and os.environ.get("K_KEEP_FAIL"):
                shutil.copy(tmp, ctx.out["test"] / f"FAIL_{name}")
                np.save(ctx.out["test"] / f"FAIL_{name}.npy", np.stack([G_, refg[:len(G_)]]) if len(G_) == NF else G_)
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
        pj = json.dumps(dict({k: v for k, v in pl.items() if k != "msz"}, host=NODE.HOST), ensure_ascii=False)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{tag}_{i:03d}.json").write_text(pj, encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        return f"{name} (попытка {att}, новые {nn}, прошлые {no}, {pl['montage']}, {pl['fin']}, {NODE.HOST})"
    raise RuntimeError(f"{name}: попытки кончились без приёмки")


def qa_sheet(files: list[Path], dest: Path, fps: int = 4) -> None:
    """QA-лист: каждый ролик — кадры через 0.25 с с зонами интерфейса (draw_overlay)."""
    rows = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"fps={fps},scale=180:320", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 320, 180, 3)
        rows.append([draw_overlay(Image.fromarray(x)) for x in fr])
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 180, len(rows) * 320), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 180, y * 320))
    sheet.save(dest, quality=82)


def load_old(old: Bank) -> int:
    n = 0
    for f in OLD_FILES:
        if not f.exists():
            continue
        d = np.load(f, allow_pickle=True)["d"].item()
        for v in d.values():
            old.add(np.asarray(v[0])[:, 0])
        n += len(d)
    return n


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--only", default="", help="через запятую: tag_i — собрать только эти (пересборка)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--probe", type=int, default=0, help="ёмкость: N планов (tt/yt по очереди) только прогнозом")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    if a.prep:
        prep()
        return 0
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}"
          + (" (из общей папки)" if NODE.REMOTE else ""), flush=True)
    t0 = time.time()
    prog("1633 Kolibri: подготовка — кадры исходников в видеокарту, банк прошлых", 0, None)
    st = Store()
    old = Bank(680000)
    print(f"фильмы: {sum(len(v) for v in st.mv.values())} кадров; прошлых Kolibri: {load_old(old)} роликов, "
          f"{old.n} кадров ({time.time() - t0:.0f} с)", flush=True)
    bank = Bank(800 * NF + 20000)
    if a.probe:
        ctx = Ctx(st, bank, old, {}, True)
        t1, acc, rounds, fails = time.time(), 0, [], 0
        for k in range(1, a.probe + 1):
            tag, i = ("tt", "yt")[(k - 1) % 2], (k + 1) // 2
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
                prog(f"1633 Kolibri: замер ёмкости прогнозом, принято {acc}", k, a.probe)
            HW.empty_cache()
        return 0
    if a.test:
        out = {"test": WORK / "test"}
        out["test"].mkdir(parents=True, exist_ok=True)
        jobs = [("test", k) for k in range(1, a.test + 1)]
    else:
        out = {t: [ROOT / "output" / f"{ID}_kolibri_{t.upper()}_200_p{k}" for k in (1, 2)] for t in ("tt", "yt")}
        jobs = [(t, k) for t, n in (("tt", a.tt), ("yt", a.yt)) for k in range(1, n + 1)]
        jobs.sort(key=lambda j: (j[1], j[0]))                # tt/yt вперемешку: обе папки растут вместе
        if a.only:
            want = set(a.only.split(","))
            jobs = [j for j in jobs if f"{j[0]}_{j[1]}" in want]
    ctx = Ctx(st, bank, old, out, bool(a.test))
    if not a.test:
        ctx.sync()
        print(f"в банке принятых: {bank.n} кадров", flush=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else ("redo_" + str(abs(hash(a.only)) % 10 ** 6) if a.only else "1")))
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
                prog(f"1633 Kolibri: сборка + проверка каждого кадра {ctx.stat}", ctx.done, total)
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
