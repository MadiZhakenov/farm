#!/usr/bin/env python3
"""
1632 Korean OneState — реф https://www.tiktok.com/@stellai9753vanwebbhq/video/7709111279385840927 = наш 1580
onestate_ko_gfx (build_onestate_ko.py: белый фон, корейская подпись сверху, геймплей, карточка X с комментарием про такси,
промокод STATEDQVH, логотип). ТЗ: «обрезаем до 9с / ускоряем х2 видео внутри чтобы было больше движения / 400 шт тт /
400 шт ют / по 200 в папке / схожесть 0-1 проц».

- 9 с (270 кадров). Геймплей ×2 БЕЗ дробной скорости: заготовки 30 к/с, в которые взят каждый 4-й кадр исходника
  60 к/с (Map Update, механик) / каждый 2-й кадр 30 к/с (такси) — кадр заготовки = кадр исходника, повторов нет; куски
  потом идут со скоростью ровно 1 (CLAUDE.md).
- Куски как в 1580: первый — человек в движении (механик), один — такси, иногда механик, остальные — облёты Map Update.
- Звук — звук рефа 0–9 с (клиент выложил реф с ним; речи нет — whisper 18.11), тон ±2 %, затухание в конце.

Быстрый рецепт (build_korea_onestate2_fast / build_1629_inspoy):
1. --prep: заготовки ×2 (полный размер, -g 10, без B) + серые 1/6 → видеокарта.
2. План ролика — прогноз на видеокарте: полоса из серых заготовок (roi_align) + поле света → отпечатки полосы 450–930
   (как check_uniq_allframes) → ПОПАРНО против банка (1580, Korean OneState 2, OneState 3/4/5/mic, принятые);
   перебор только совпавших кусков.
3. Сборка: куски cuvid crop/resize → кадры в памяти → обычные overlay (фон+тексты сырым кадром, слой полосы, баннер) → NVENC.
4. Одна распаковка готового: bad_frames, покадровая сверка с эталоном плана, отпечатки → попарная приёмка (≤ 2 кадров
   на пару при 40 бит, прямые и зеркальные) → acc/*.npy под общим замком (две машины: docs/TWO_MACHINES.md).

  python build_1632_ko_onestate.py --prep
  python build_1632_ko_onestate.py --test 6
  python build_1632_ko_onestate.py --capacity 300
  python build_1632_ko_onestate.py --tt 400 --yt 400 --jobs 8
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
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_onestate_ko as KO  # noqa: E402
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

ID, NAME = "1632", "korean_onestate"
W, H, FPS = 1080, 1920, 30
TOTAL = 9.0
NF = round(TOTAL * FPS)                                   # 270
STRIP = (450, 930)                                        # полоса отпечатков (как 1580 и итоговая проверка)
WORK = ROOT / "output" / "_work" / "k1632"
PX = WORK / "px"
ACC = WORK / "acc"
JOBS_DIR = NODE.local_dir(WORK / "jobs")
REF = ROOT / "downloads" / "night_1118" / "refs" / "1632_ref.mp4"
AUDIO = WORK / "ref_audio_10s.wav"
Q = 6                                                     # серые заготовки 1/6
THR, ACC_MAX, THR_PRED = 40, 2, 44
FIELD = (float(os.environ.get("K32_WAVE", "0.07")), float(os.environ.get("K32_CELL", "0.06")))
PX_ENC = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "18", "-g", "10", "-bf", "0"]
SP = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
OLD_1580 = ROOT / "output" / "_work" / "onestate_ko_gfx" / "hash30_51717_200_200.npz"
OLD_KO = WORK / "old_ko_hash30.npz"                       # korean_onestate_2*, korea_onestate_1*, 1604, 1618 (old_hash.py)
OLD_REFS6 = ROOT / "output" / "_work" / "onestate_ko_gfx" / "refs6.npz"   # OneState 3/4/5/mic (такси) — 6 к/с
# длины кусков (кадры ролика = кадры заготовки ×2)
L_OPEN, L_TAXI, L_MECH, L_AIR = (45, 66), (30, 54), (30, 48), (22, 40)
P_MECH = 0.5


# ───────────────────────── 1. заготовки ×2 ─────────────────────────
def _src_fps(src: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip()
    a, b = r.split("/")
    return float(a) / float(b)


def _px_one(k: str) -> dict:
    """Кусок SPANS → px/<k>.mp4 (каждый step-й кадр исходника, 30 к/с, -g 10) + серые 1/6 → px/<k>.npy."""
    kind, name, t0, t1, _pl, rule = KO.SPANS[k]
    src = KO.src_path(kind, name)
    out, npy = PX / f"{k}.mp4", PX / f"{k}.npy"
    _c, sw, sh = G.probe(src)
    if not (out.exists() and npy.exists()):
        fps = _src_fps(src)
        step = int(round(fps * 2 / FPS))                  # ×2: 60 к/с → 4, 30 к/с → 2
        sw_, sh_ = G._even(sw / Q), G._even(sh / Q)
        raw = PX / f"{k}.raw"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-hwaccel", "cuda",
                            "-i", str(src), "-filter_complex",
                            f"[0:v]select=not(mod(n\\,{step})),setpts=N/{FPS}/TB,fps={FPS},split[p][s];"
                            f"[s]scale={sw_}:{sh_}:flags=area,format=gray[g]",
                            "-map", "[p]", "-an", *PX_ENC, "-map_metadata", "-1", str(out),
                            "-map", "[g]", "-f", "rawvideo", str(raw)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"{k}: {r.stderr[-600:]}")
        a = np.fromfile(raw, np.uint8).reshape(-1, sh_, sw_)
        np.save(npy, a)
        raw.unlink()
    a = np.load(npy, mmap_mode="r")
    _c2, pw, ph = G.probe(out)
    d = np.abs(np.diff(np.asarray(a, np.int16), axis=0)).mean((1, 2))
    # повтор кадра посреди движения (сбой записи) — кусок через него не берём
    bad = [i + 1 for i in range(len(d)) if d[i] < 0.25 and ((i and d[i - 1] > 0.6) or (i + 1 < len(d) and d[i + 1] > 0.6))]
    return dict(k=k, kind=kind, file=name, rule=rule, n=len(a), sw=pw, sh=ph, small=list(a.shape[1:]), bad=bad,
                motion=[round(float(v), 2) for v in d])


def prep() -> dict:
    PX.mkdir(parents=True, exist_ok=True)
    mf = WORK / "sources.json"
    if mf.exists():
        meta = json.loads(mf.read_text(encoding="utf-8"))
        if set(meta) == set(KO.SPANS) and all((PX / f"{k}.npy").exists() for k in meta):
            return meta
    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(_px_one, list(KO.SPANS)))
    meta = {r["k"]: r for r in res}
    mf.write_text(json.dumps(meta), encoding="utf-8")
    print(f"заготовки ×2: {len(meta)} за {time.time() - t0:.0f} с; кадров {sum(m['n'] for m in meta.values())}; "
          f"повторов { {k: len(m['bad']) for k, m in meta.items() if m['bad']} }", flush=True)
    return meta


def make_audio() -> None:
    """Звук рефа 0–10 с (запас под тон), −15 LUFS, 48 кГц."""
    if AUDIO.exists():
        return
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(REF), "-vn", "-af",
                    "atrim=0:10,asetpts=PTS-STARTPTS,loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000", "-ac", "2",
                    str(AUDIO)], check=True)


# ───────────────────────── 2. прогноз на видеокарте ─────────────────────────
import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402
from torchvision.ops import roi_align  # noqa: E402

GDEV = HW.device()
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("K32_SEM", "1" if GDEV == "xpu" else "3")))
BANK_LOCK = threading.Lock()
LAYOUT_LOCK = threading.Lock()                            # PIL-тексты 1309 (эмодзи-кэш) — по одному


class Assets:
    def __init__(self, meta: dict):
        self.meta = meta
        self.fr = {k: torch.from_numpy(np.load(PX / f"{k}.npy")).to(GDEV) for k in meta}
        self.ok = {}                                      # ключ → длина куска → допустимые начала
        human = set(KO.HUMAN)
        self.pool = dict(open=[k for k in KO.HUMAN if k in meta], taxi=[k for k in KO.TAXI if k in meta],
                         mech=[k for k in KO.MECHS if k in meta and k not in human], air=[k for k in KO.MAPU if k in meta])
        self.pool["mech"] = self.pool["mech"] or [k for k in KO.MECHS if k in meta]

    def starts(self, k: str, n: int) -> list[int]:
        key = (k, n)
        if key not in self.ok:
            m = self.meta[k]
            bad = set(m["bad"])
            self.ok[key] = [f for f in range(0, m["n"] - n - 1) if not any(b in bad for b in range(f, f + n + 1))]
        return self.ok[key]


def src_rect(m: dict, p: dict, bh: int) -> tuple[int, int, int, int]:
    """Окно заготовки «заполнить полосу» W×bh с зумом z и положением ox/oy (чётные — как в распаковщике)."""
    sw, sh = m["sw"], m["sh"]
    s = max(W * p["z"] / sw, bh * p["z"] / sh)
    cw, ch = min(sw, W / s), min(sh, bh / s)
    x, y = max(0.0, (sw - cw) * p["ox"]), max(0.0, (sh - ch) * p["oy"])
    x, y, cw, ch = (G._even(t) for t in (x, y, cw, ch))
    cw, ch = min(cw, sw - x), min(ch, sh - y)
    return x, y, cw, ch


def geo(rng: random.Random, rule: str, big: bool) -> dict:
    """Как build_onestate_ko.geo (1580): облёты — шире зум и сдвиг; первый кусок — человек у центра; hud — окно ниже."""
    zmax = 1.75 if big else 1.52
    if rule == "air":
        return dict(z=round(rng.uniform(1.04, 1.62), 3), ox=round(rng.uniform(0.28, 0.72), 3),
                    oy=round(rng.uniform(0.32, 0.68), 3))
    if rule == "open":
        return dict(z=round(rng.uniform(1.0, 1.35 if big else 1.25), 3), ox=round(rng.uniform(0.4, 0.6), 3),
                    oy=round(rng.uniform(0.38, 0.62), 3))
    if rule == "hud":
        return dict(z=round(rng.uniform(1.2, zmax), 3), ox=round(rng.uniform(0.42, 0.58), 3),
                    oy=round(rng.uniform(0.55, 0.78), 3))
    return dict(z=round(rng.uniform(1.04, zmax), 3), ox=round(rng.uniform(0.42, 0.58), 3),
                oy=round(rng.uniform(0.42, 0.58), 3))


def roll_piece(A: Assets, rng: random.Random, role: str, n: int, bh: int, key: str | None = None,
               avoid: set | None = None) -> dict | None:
    """Кусок роли role длиной n кадров: ключ (или заданный), начало без повторов, окно."""
    if key is None:
        opts = [k for k in A.pool[role] if A.meta[k]["n"] >= n + 2 and k not in (avoid or set()) and A.starts(k, n)]
        if not opts:
            return None
        key = rng.choice(opts)
    st = A.starts(key, n)
    if not st:
        return None
    m = A.meta[key]
    for _ in range(30):
        f0 = rng.choice(st)
        p = dict(k=key, role=role, f0=f0, n=n)
        p.update(geo(rng, "open" if role == "open" else m["rule"], m["sw"] > 2000))
        if role == "open":                                 # движение в окне с первых кадров (клиент 17.11)
            mo = np.asarray(m["motion"][f0:f0 + 10])
            if len(mo) and mo.mean() < 0.8:
                continue
        p["rect"] = list(src_rect(m, p, bh))
        return p
    return None


def lengths(rng: random.Random) -> tuple[list[str], list[int]] | None:
    """Роли и длины кусков (сумма 270): человек → … такси … (механик) … облёты."""
    lo = rng.randint(*L_OPEN)
    lt = rng.randint(*L_TAXI)
    lm = rng.randint(*L_MECH) if rng.random() < P_MECH else 0
    rest = NF - lo - lt - lm
    k_min, k_max = math.ceil(rest / L_AIR[1]), rest // L_AIR[0]
    if k_min > k_max:
        return None
    k = k_min if rng.random() < 0.7 or k_max == k_min else k_min + 1   # меньше склеек
    for _ in range(50):
        xs = [rng.uniform(*L_AIR) for _ in range(k)]
        fr = [round(x * rest / sum(xs)) for x in xs]
        fr[-1] = rest - sum(fr[:-1])
        if all(L_AIR[0] <= f <= L_AIR[1] for f in fr):
            break
    else:
        return None
    mid = ["taxi"] + (["mech"] if lm else []) + ["air"] * k
    lens = {"taxi": lt, "mech": lm}
    for _ in range(30):
        rng.shuffle(mid)
        if mid[0] != "mech" and all(not (a == b == "mech") for a, b in zip(mid, mid[1:])):
            break
    roles, out, ai = ["open"], [lo], 0
    for r in mid:
        roles.append(r)
        if r == "air":
            out.append(fr[ai])
            ai += 1
        else:
            out.append(lens[r])
    return roles, out


def wave_field(rng: random.Random, w: int, h: int) -> np.ndarray:
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    ph = (rng.uniform(0, 6.28) + y * rng.uniform(-6, 6)
          + np.sin(y * rng.uniform(2, 5) + rng.uniform(0, 6.28)) * rng.uniform(0.5, 1.5))
    return (0.6 * np.sin(2 * math.pi * rng.uniform(1.2, 2.6) * x + ph)
            + 0.4 * np.sin(2 * math.pi * rng.uniform(2.5, 4.5) * x + ph * 1.7 + rng.uniform(0, 6.28))).astype(np.float32)


def cell_field(rng: random.Random, w: int, h: int) -> np.ndarray:
    r = np.random.default_rng(rng.randrange(2 ** 32)).random((max(4, round(16 * h / 120)), 17), dtype=np.float32)
    im = Image.fromarray(r, "F").resize((w, h), Image.Resampling.BICUBIC)
    return np.clip(np.asarray(im, np.float32), 0, 1)


def field_t(seed: int, bh4: int) -> torch.Tensor:
    """Поле света полосы в 1/4 (bh/4 × 270): v<0 — светлее, v>0 — темнее."""
    rng = random.Random(seed)
    v = FIELD[0] * wave_field(rng, W // 4, bh4) + FIELD[1] * (cell_field(rng, W // 4, bh4) * 2 - 1)
    return torch.from_numpy(v).to(GDEV)


def piece_band(A: Assets, p: dict, bh: int) -> torch.Tensor:
    """Кадры куска на полосе в 1/4 (n, bh/4, 270), серые 0–255."""
    m = A.meta[p["k"]]
    n = p["n"]
    arr = A.fr[p["k"]][p["f0"]:p["f0"] + n].float()[:, None]
    sh, sw = m["small"]
    fx, fy = sw / m["sw"], sh / m["sh"]
    x, y, cw, ch = p["rect"]
    b = torch.tensor([x * fx, y * fy, (x + cw) * fx, (y + ch) * fy], dtype=torch.float32, device=GDEV)
    bx = torch.cat([torch.arange(n, device=GDEV, dtype=torch.float32)[:, None], b[None].expand(n, 4)], 1)
    return roi_align(arr, bx, (bh // 4, W // 4), spatial_scale=1.0, sampling_ratio=2, aligned=True)[:, 0]


def piece_pred(A: Assets, pl: dict, j: int) -> None:
    """Клетки отпечатка полосы 450–930 (16×17) и эталон сверки 1/8 куска j."""
    bh, b0 = pl["bh"], pl["b0"]
    x = piece_band(A, pl["pieces"][j], bh)
    v = pl["_v"]
    fa = v.abs().clamp(0, 1)
    x = x * (1 - fa) + fa * (v < 0).float() * 255
    s0, s1 = (STRIP[0] - b0) // 4, (STRIP[1] - b0) // 4
    pl["_c"][j] = TF.adaptive_avg_pool2d(x[:, None, s0:s1], (16, 17))[:, 0]
    pl["_r"][j] = TF.avg_pool2d(x[:, None], 2)[:, 0][:, :(bh - 200) // 8]
    del x


def bits(cells: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Клетки (N,16,17) → прямые и зеркальные ±1 (N,256)."""
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return h.to(BDT) * 2 - 1, m.to(BDT) * 2 - 1


class Bank:
    """Прямые отпечатки ±1 уникальных кадров каждого ролика (+ номер ролика и вес) — выделен один раз, куски ≤ 64 МБ,
    half (build_1629_inspoy / build_1626_jj: растущий torch.cat довёл видеопамять до 8 ГБ)."""
    CH = 131072

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.n = 0
        self.vid = np.zeros(0, np.int32)
        self.w = np.zeros(0, np.float32)
        self.names: list[str] = []
        self.index: dict[str, int] = {}

    def add(self, name: str, h01: np.ndarray, weight: float = 1.0) -> None:
        if name in self.index:
            return
        u, cnt = np.unique(np.asarray(h01, np.uint8), axis=0, return_counts=True)
        v = len(self.names)
        self.names.append(name)
        self.index[name] = v
        k = len(u)
        if self.n + k > len(self.buf):
            nb = torch.empty((max(int(len(self.buf) * 1.25), self.n + k), 256), dtype=BDT, device=GDEV)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            self.buf = nb
            HW.empty_cache()
        for i in range(0, k, self.CH):
            c = torch.from_numpy(u[i:i + self.CH].astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.n += k
        self.vid = np.concatenate([self.vid, np.full(k, v, np.int32)])
        self.w = np.concatenate([self.w, cnt.astype(np.float32) * weight])

    def pairs(self, qd: torch.Tensor, qm: torch.Tensor, wq: np.ndarray, thr: int) -> tuple[int, set]:
        """Худшая пара (кадров кандидата, узнанных в ролике банка, + кадров ролика, узнанных в кандидате; прямые и
        зеркальные) и строки кандидата, из-за которых пары > ACC_MAX."""
        n = self.n
        if not n:
            return 0, set()
        lim = 256 - 2 * thr
        ii, jj = [], []
        with torch.no_grad():
            for i in range(0, n, self.CH):
                b = self.buf[i:min(i + self.CH, n)]
                m = ((qd @ b.T) >= lim) | ((qm @ b.T) >= lim)
                nz = m.nonzero()
                del m
                if len(nz):
                    if len(nz) > 200000:
                        return 10 ** 6, set(range(len(qd)))
                    nz = nz.cpu().numpy()
                    ii.append(nz[:, 0])
                    jj.append(nz[:, 1] + i)
        if not ii:
            return 0, set()
        ii, jj = np.concatenate(ii), np.concatenate(jj)
        vv = self.vid[jj]
        worst, rows = 0, set()
        for v in np.unique(vv):
            sel = vv == v
            ci, cj = np.unique(ii[sel]), np.unique(jj[sel])
            c = float(wq[ci].sum() + self.w[cj].sum())
            worst = max(worst, int(math.ceil(c - 1e-6)))
            if c > ACC_MAX:
                rows |= set(ci.tolist())
        return worst, rows


def load_old(bank: Bank) -> dict:
    """Банк прошлых партий того же футажа: 1580 (каждый кадр), Korean OneState 2 + b2 (каждый кадр; такси/механик
    onestate3), OneState 3/4/5/mic (6 к/с, вес 5)."""
    cnt = {}
    d = np.load(OLD_1580, allow_pickle=True)["d"].item()
    for k, (a, _mt) in d.items():
        bank.add("1580:" + k, a[:, 0])
    cnt["1580"] = len(d)
    if OLD_KO.exists():
        d = np.load(OLD_KO, allow_pickle=True)["d"].item()
        sel = {k: v for k, v in d.items() if "korean_onestate_2" in k}
        for k, (a, _mt) in sel.items():
            bank.add("ko2:" + k, a[:, 0])
        cnt["korean_onestate_2"] = len(sel)
    if OLD_REFS6.exists():
        d = np.load(OLD_REFS6, allow_pickle=True)["d"].item()
        for k, v in d.items():
            bank.add("os6:" + k, v[0][:, 0], weight=5.0)
        cnt["onestate_3/4/5/mic (6 к/с)"] = len(d)
    return cnt


# ───────────────────────── план ─────────────────────────
TABLE: dict = {}


def layout(rng: random.Random, comment: int, cap: int) -> dict | None:
    """Полоса (b0, bh кратны 8 — точная сетка 1/4 и 1/8 для прогноза) и карточка под ней — как 1580."""
    ch = TABLE[str(comment)]
    cb = TABLE["cap"][str(cap)]
    for _ in range(60):
        b0 = cb + rng.randint(26, 50)
        b0 -= b0 % 8
        lift = rng.randint(0, 60)
        card_top = TABLE["card_bottom"] - lift - ch
        bh = card_top - rng.randint(26, 46) - b0
        bh -= bh % 8
        gap = card_top - b0 - bh
        if b0 <= STRIP[0] - 10 and b0 + bh >= 1110 and bh >= 680 and 24 <= gap <= 56:
            return dict(b0=b0, bh=bh, gap=gap, card_lift=lift, card_top=card_top, cap=cap, cap_bottom=cb)
    return None


def plan(A: Assets, seed: int, tag: str, n: int) -> dict | None:
    rng = random.Random(seed)
    comment = (n - 1) % len(KO.COMMENTS_KO)
    cap = KO.cap_of(tag if tag in ("tt", "yt") else "tt", n)
    lay = layout(rng, comment, cap)
    if not lay:
        return None
    for _ in range(40):
        rl = lengths(rng)
        if not rl:
            continue
        roles, lens = rl
        pieces, used = [], set()
        for r, ln in zip(roles, lens):
            prev = pieces[-1]["k"] if pieces else None
            avoid = set(used)
            if prev and r != "mech":                       # соседние куски — разные ролики (механик — разные планы)
                avoid |= {k for k in A.pool[r] if A.meta[k]["file"] == A.meta[prev]["file"]}
            p = roll_piece(A, rng, r, ln, lay["bh"], avoid=avoid)
            if p is None:
                break
            pieces.append(p)
            used.add(p["k"])
        if len(pieces) == len(roles):
            break
    else:
        return None
    pl = dict(seed=seed, tag=tag, n=n, comment=comment, pieces=pieces, fseed=rng.randrange(10 ** 9),
              person=list(rng.choice(KO.PEOPLE_KO)), avatar_i=rng.randrange(10 ** 6), lseed=rng.randrange(10 ** 9),
              bg=rng.choice((255, 254, 253, 252, 251)), tint=rng.choice((0, 0, 1, -1, 2, -2)),
              pitch=round(rng.uniform(0.98, 1.02), 4), **lay)
    return pl


def starts_of(pl: dict) -> list[int]:
    return list(np.cumsum([0] + [p["n"] for p in pl["pieces"]]))


def converge(A: Assets, pl: dict, bank: Bank, ctx, rr: random.Random, rounds: int = 60) -> bool:
    """Прогноз → попарно с банком → перебор только совпавших кусков (3 неудачи — другой план того же типа; всё
    совпадает 3 круга подряд — новое поле света)."""
    pl["_v"] = field_t(pl["fseed"], pl["bh"] // 4)
    pl["_c"], pl["_r"] = {}, {}
    np_ = len(pl["pieces"])
    for j in range(np_):
        piece_pred(A, pl, j)
    fails, allbad = [0] * np_, 0
    wq = np.ones(NF, np.float32)
    for _ in range(rounds):
        cells = torch.cat([pl["_c"][j] for j in range(np_)])
        qd, qm = bits(cells)
        with BANK_LOCK:
            if ctx is not None:
                ctx.sync(force=False)
            worst, rows = bank.pairs(qd, qm, wq, THR_PRED)
        if worst <= ACC_MAX:
            return True
        st = starts_of(pl)
        bad = sorted({int(np.searchsorted(st, r, side="right")) - 1 for r in rows}) or list(range(np_))
        allbad = allbad + 1 if len(bad) == np_ else 0
        if allbad >= 3:
            pl["fseed"] = rr.randrange(10 ** 9)
            pl["_v"] = field_t(pl["fseed"], pl["bh"] // 4)
            allbad = 0
            bad = list(range(np_))
            if ctx is not None:
                ctx.stat["field"] = ctx.stat.get("field", 0) + 1
        for j in bad:
            p = pl["pieces"][j]
            fails[j] += 1
            key = p["k"]
            if fails[j] >= 3:
                fails[j] = 0
                used = {q["k"] for q in pl["pieces"]}
                nb = {pl["pieces"][i]["k"] for i in (j - 1, j + 1) if 0 <= i < np_}
                avoid = used | ({k for k in A.pool[p["role"]] for b in nb if A.meta[k]["file"] == A.meta[b]["file"]}
                                if p["role"] != "mech" else set())
                q = roll_piece(A, rr, p["role"], p["n"], pl["bh"], avoid=avoid)
                if q is not None:
                    pl["pieces"][j] = q
                    continue
            q = roll_piece(A, rr, p["role"], p["n"], pl["bh"], key=key)
            if q is not None:
                pl["pieces"][j] = q
        if ctx is not None:
            with ctx.lock:
                ctx.stat["pred_rej"] = ctx.stat.get("pred_rej", 0) + 1
        if len(bad) == np_:
            for j in range(np_):
                piece_pred(A, pl, j)
        else:
            for j in bad:
                piece_pred(A, pl, j)
    return False


def pred_hash01(pl: dict) -> np.ndarray:
    cells = torch.cat([pl["_c"][j] for j in range(len(pl["pieces"]))])
    return (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1).cpu().numpy().astype(np.uint8)


# ───────────────────────── 3. сборка ─────────────────────────
def _B():
    if "B" not in KO._M:
        KO._init_font("default")
    return KO._M["B"]


def avatars() -> list[Path]:
    B = _B()
    return [p for d in B.AVATAR_DIRS if d.is_dir() for p in sorted(d.glob("*.jpg")) if not p.name.startswith("_")]


def write_layers(pl: dict, keep: Path) -> dict:
    """Фон+подпись+карточка (непрозрачный кадр, rgb24) и слой полосы (поле света + логотип, rgba) — сырыми файлами."""
    B = _B()
    b0, bh = pl["b0"], pl["bh"]
    avs = avatars()
    av = avs[pl["avatar_i"] % len(avs)]
    with LAYOUT_LOCK:
        ch = B.card_png(pl["comment"], tuple(pl["person"]), av, keep / "card.png")
        if B.CARD_BOTTOM - pl["card_lift"] - ch != pl["card_top"]:
            raise RuntimeError(f"карточка {ch} не совпала с планом")
        if B.caption_png(pl["cap"], keep / "cap.png") != pl["cap_bottom"]:
            raise RuntimeError("подпись не совпала с планом")
        lx, ly, _ = B.logo_png(random.Random(pl["lseed"]), (b0, b0 + bh), keep / "logo.png")
    bgv, tint = pl["bg"], pl["tint"]
    base = Image.new("RGBA", (W, H), (bgv, min(255, bgv + tint), min(255, bgv - tint), 255))
    base.alpha_composite(Image.open(keep / "cap.png").convert("RGBA"), (0, 0))
    base.alpha_composite(Image.open(keep / "card.png").convert("RGBA"), (0, pl["card_top"]))
    np.asarray(base.convert("RGB")).tofile(keep / "base.rgb")
    v = TF.interpolate(pl["_v"][None, None], size=(bh, W), mode="bilinear", align_corners=False)[0, 0]
    lay = torch.zeros((bh, W, 4), dtype=torch.uint8, device=GDEV)
    lay[..., :3] = ((v < 0).to(torch.uint8) * 255)[..., None]
    lay[..., 3] = (v.abs().clamp(0, 1) * 255).round().to(torch.uint8)
    im = Image.fromarray(lay.cpu().numpy(), "RGBA")
    im.alpha_composite(Image.open(keep / "logo.png").convert("RGBA"), (lx, ly - b0))
    np.asarray(im).tofile(keep / "band.rgba")
    cw_, ch_ = B.banner_anim()
    pos = dict(bx=G._even((W - cw_) // 2), by=G._even(b0 + bh - 16 - ch_ + round(ch_ * 0.06)), banner_h=ch_,
               logo=(lx, ly), card_h=ch)
    if keep.name.startswith("test") or os.environ.get("K32_KEEP_QA"):
        base.save(keep / "base.png")
    return pos


def render(A: Assets, pl: dict, keep: Path, dest: Path) -> None:
    B = _B()
    b0, bh = pl["b0"], pl["bh"]
    RAW = ["-f", "rawvideo", "-framerate", str(FPS)]
    ins = [*RAW, "-video_size", f"{W}x{H}", "-pixel_format", "rgb24", "-i", str(keep / "base.rgb"),
           *RAW, "-video_size", f"{W}x{bh}", "-pixel_format", "rgba", "-i", str(keep / "band.rgba"),
           "-i", str(B.BANNER_ANIM), "-i", str(AUDIO)]
    fc = [f"[0:v]format=yuv420p,loop=loop={NF - 1}:size=1:start=0,settb=1/{FPS},setpts=N[base]",
          f"[1:v]format=yuva420p,loop=loop={NF - 1}:size=1:start=0,settb=1/{FPS},setpts=N[ly]",
          f"[2:v]fps={FPS},format=yuva420p,setpts=PTS-STARTPTS+{KO.BANNER_T:.3f}/TB[bn]"]
    for j, p in enumerate(pl["pieces"]):
        m = A.meta[p["k"]]
        ins += G.gpu_input(PX / f"{p['k']}.mp4", crop=tuple(p["rect"]), resize=(W, bh),
                           ss=(p["f0"] - 0.5) / FPS if p["f0"] > 0 else None)
        fc.append(f"[{4 + j}:v]fps={FPS},trim=end_frame={p['n']},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
                  f"tpad=stop_mode=clone:stop=3,trim=end_frame={p['n']},setpts=PTS-STARTPTS[p{j}]")
        del m
    n = len(pl["pieces"])
    fc += ["".join(f"[p{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[g]",
           f"[base][g]overlay=0:{b0}:format=yuv420[bb]",
           f"[bb][ly]overlay=0:{b0}:format=yuv420[d]",
           f"[d][bn]overlay={pl['_pos']['bx']}:{pl['_pos']['by']}:eof_action=pass:format=yuv420,format=yuv420p,{SP}[v]",
           f"[3:a]asetrate=48000*{pl['pitch']},aresample=48000,atrim=0:{TOTAL},asetpts=PTS-STARTPTS,"
           f"afade=t=in:st=0:d=0.02,afade=t=out:st={TOTAL - 0.3}:d=0.3[a]"]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin", *ins, "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", "[a]", "-frames:v", str(NF), "-t", f"{TOTAL}", *G.NVENC,
           "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(part)]
    with gpu_slot():
        for attempt in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            if r.returncode == 0:
                break
            if attempt == 1:
                part.unlink(missing_ok=True)
                (WORK / f"fail_{dest.stem}.txt").write_text(subprocess.list2cmdline(cmd) + "\n\n" + r.stderr,
                                                           encoding="utf-8")
                raise RuntimeError(r.stderr[-800:])
            time.sleep(2)
    part.replace(dest)


# ───────────────────────── 4. проверка готового ─────────────────────────
def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка: серые 1/8 (сверка), RGB 54×96 (пустые/повторы), полоса 450–930 → 17×16 (отпечатки — как
    core.uniq_fast.real_hash / check_uniq_allframes)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]scale={W // 8}:{H // 8}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];"
                    f"[c]crop=iw:{STRIP[1] - STRIP[0]}:0:{STRIP[0]},scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // 8, W // 8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def frame_check(out: np.ndarray, ref: list[np.ndarray], pl: dict, margin: float = 1.0, junk: float = 30.0) -> tuple:
    """КАЖДЫЙ кадр = кадр плана: полоса (без баннера/логотипа) против кадров своего куска ±3; общий сдвиг куска на
    кадр безвреден, скачок от него (повтор = фриз, пропуск = рывок) и мусор — флаг."""
    if len(out) != NF:
        return [("кадров", len(out), NF)], []
    r0 = pl["b0"] // 8
    r1 = r0 + (pl["bh"] - 200) // 8
    flags, offs = [], []
    st = starts_of(pl)
    for j, p in enumerate(pl["pieces"]):
        a, n = st[j], p["n"]
        o = out[a:a + n, r0:r1]
        s = ref[j]
        ds = [{dk: float(np.abs(o[i] - s[i + dk]).mean()) for dk in range(-3, 4) if 0 <= i + dk < n} for i in range(n)]
        g = min((-1, 0, 1), key=lambda dk: sum(d.get(dk, 1e3) for d in ds[3:n - 3]))
        offs.append(g)
        for i, d in enumerate(ds):
            if g not in d:
                continue
            best = min(d, key=d.get)
            if d[best] > junk:
                flags.append((a + i, "мусор", round(d[best], 1)))
            elif best != g and d[g] - d[best] > margin:
                flags.append((a + i, best - g, round(d[g] - d[best], 2)))
    return flags, offs


def hash01(H_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


# ───────────────────────── партия ─────────────────────────
_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


def out_name(tag: str, i: int) -> tuple[Path, str]:
    part = 1 if i <= 200 else 2
    return ROOT / "output" / f"{ID}_{NAME}_{tag.upper()}_200_p{part}", f"{NAME}_{tag}_{i:03d}_{ID}.mp4"


class Ctx:
    def __init__(self, A: Assets, bank: Bank, test: bool):
        self.A, self.bank, self.test = A, bank, test
        self.done = 0
        self.stat = dict(pred_rej=0, real_rej=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0

    def sync(self, force: bool = True) -> None:
        """Ролики, принятые соседними процессами и другой машиной (acc/*.npy) → банк."""
        if self.test or not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
            return
        self.t_sync = time.time()
        for f in ACC.glob("*.npy"):
            if f.name not in self.bank.index:
                try:
                    u = np.unpackbits(np.load(f), axis=1)[:, :256]
                    self.bank.add(f.name, u[: len(u) // 2])
                except (OSError, ValueError):
                    pass


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def build_one(ctx: Ctx, tag: str, i: int, dest_dir: Path | None = None) -> str:
    A = ctx.A
    d, name = out_name(tag, i)
    if dest_dir is not None:
        d = dest_dir
    d.mkdir(parents=True, exist_ok=True)
    dest = d / name
    keep = JOBS_DIR / f"{tag}_{i:03d}"
    base = {"tt": 1, "yt": 2, "test": 3}[tag]
    for att in range(12):
        shutil.rmtree(keep, ignore_errors=True)
        keep.mkdir(parents=True, exist_ok=True)
        seed = (base * 100000 + i) * 100 + att + int(os.environ.get("K32_SEED", "0")) * 7919
        rr = random.Random(seed * 7 + 1)
        pl = plan(A, seed, "tt" if tag == "test" and i % 2 else ("yt" if tag == "test" else tag), i)
        if pl is None:
            continue
        with GPU_SEM, torch.no_grad():
            ok = converge(A, pl, ctx.bank, ctx, rr)
            if ok:
                pl["_pos"] = write_layers(pl, keep)
                ref = [pl["_r"][j].cpu().numpy() for j in range(len(pl["pieces"]))]
            for k_ in ("_c", "_r", "_v"):
                pl.pop(k_, None)
        HW.empty_cache()
        if not ok:
            print(f"  {name} попытка {att}: прогноз не сошёлся", flush=True)
            continue
        tmp = keep / "out.mp4"
        try:
            render(A, pl, keep, tmp)
        except Exception as e:                            # noqa: BLE001
            print(f"  {name} попытка {att}: ffmpeg {str(e)[-300:]}", flush=True)
            continue
        G_, R_, H_ = decode_checks(tmp, keep)
        bad = G.bad_frames_arr(R_)
        fr, offs = frame_check(G_, ref, pl)
        if bad or fr:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {name} попытка {att}: брак {bad[:4]} сверка {len(fr)} {fr[:4]} сдвиги {offs}", flush=True)
            continue
        hd, hm = hash01(H_)
        u, inv, cnt = np.unique(hd, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        first = np.zeros(len(u), np.int64)
        first[inv[::-1]] = np.arange(len(inv))[::-1]
        um = hm[first]
        qd = torch.from_numpy(u.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        qm = torch.from_numpy(um.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        part = Path(str(dest) + f".part_{NODE.HOST}")
        shutil.move(str(tmp), str(part))
        with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, NODE.shared_lock(ACC / ".bank.lock"):
            ctx.sync()
            worst, _rows = ctx.bank.pairs(qd, qm, cnt.astype(np.float32), THR)
            if worst > ACC_MAX:
                with ctx.lock:
                    ctx.stat["real_rej"] += 1
                print(f"  {name} попытка {att}: готовый похож (пара {worst} кадров)", flush=True)
                part.unlink(missing_ok=True)
                continue
            os.replace(part, dest)
            if not ctx.test:
                ACC.mkdir(parents=True, exist_ok=True)
                NODE.save_atomic(ACC / f"{name}.npy",
                                 lambda t: _save_npy(t, np.packbits(np.concatenate([hd, hm]).astype(bool), axis=1)))
                ctx.bank.add(f"{name}.npy", hd)
            else:
                ctx.bank.add(f"test:{name}", hd)
        pj = {k: v for k, v in pl.items() if not k.startswith("_")}
        pj.update(pos=pl["_pos"], host=NODE.HOST, worst=worst, offs=offs, att=att)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{tag}_{i:03d}.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
        if not ctx.test:
            shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        roles = "".join(p["role"][0] for p in pl["pieces"])
        return f"{name} (попытка {att}, пара ≤ {worst} кадров, куски {roles}, сдвиги {offs}, {NODE.HOST})"
    raise RuntimeError(f"{name}: попытки кончились без приёмки")


def qa_sheet(path: Path, pl: dict, dest: Path) -> None:
    """QA: кадры 0.2/1.5/3/5/8.8 с ролика + безопасная рамка, рамки текста (подпись, карточка), полоса отпечатков."""
    ims = []
    for t in (0.2, 1.5, 3.0, 5.0, 8.8):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        im = Image.frombuffer("RGB", (W, H), raw)
        im = draw_overlay(im)
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, STRIP[0], W - 1, STRIP[1]), outline=(0, 160, 255), width=3)
        dr.rectangle((0, pl["card_top"], W - 1, pl["card_top"] + pl["pos"]["card_h"]), outline=(255, 200, 0), width=4)
        dr.rectangle((0, 200, W - 1, pl["cap_bottom"]), outline=(255, 200, 0), width=4)
        ims.append(im.resize((324, 576)))
    sh = Image.new("RGB", (324 * 5, 576), "white")
    for k, q in enumerate(ims):
        sh.paste(q, (k * 324, 0))
    sh.save(dest, quality=86)


def check_safe() -> None:
    """Подписи и карточки (все 4 × 4) — в безопасной рамке 9:16 (x 140–940, y 200–1540)."""
    import tempfile
    B = _B()
    tmp = Path(tempfile.mkdtemp(prefix="k32s_"))
    av = avatars()[0]
    for c in range(len(KO.CAPTIONS_KO)):
        B.caption_png(c, tmp / "c.png")                   # сама проверяет check_overlay (иначе SystemExit)
    for k in range(len(KO.COMMENTS_KO)):
        h = B.card_png(k, tuple(KO.PEOPLE_KO[0]), av, tmp / "k.png")
        im = Image.open(tmp / "k.png")
        bb = im.getchannel("A").getbbox()
        y0 = TABLE["card_bottom"] - h
        bad = check_box(W, H, (bb[0], y0 + bb[1], bb[2], y0 + bb[3]))
        assert not bad, ("карточка", k, bad)
    shutil.rmtree(tmp, ignore_errors=True)


def capacity(A: Assets, bank: Bank, n: int) -> None:
    """Прогноз всей партии без рендера: n роликов подряд, каждый сошедшийся прогноз — в банк (как партия)."""
    t0, fails, st = time.time(), 0, {}

    class _C:
        lock = threading.Lock()
        stat = st

        def sync(self, force=True):
            pass
    c = _C()
    for i in range(1, n + 1):
        seed = (9 * 100000 + i) * 100
        pl = plan(A, seed, "tt" if i % 2 else "yt", (i - 1) // 2 + 1)
        with torch.no_grad():
            ok = converge(A, pl, bank, c, random.Random(seed * 7 + 1))
            if ok:
                bank.add(f"cap:{i}", pred_hash01(pl))
            else:
                fails += 1
        for k_ in ("_c", "_r", "_v"):
            pl.pop(k_, None)
        if i % 25 == 0:
            HW.empty_cache()
            print(f"  ёмкость: {i}/{n}, не сошлось {fails}, перебор {st}, {time.time() - t0:.0f} с", flush=True)
    print(f"ёмкость: {n} роликов, не сошлось {fails}, перебор {st}, {time.time() - t0:.0f} с", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--capacity", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--no-old", action="store_true")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}", flush=True)
    t0 = time.time()
    prog("подготовка: заготовки ×2", 0, None)
    meta = prep()
    make_audio()
    if a.prep:
        return 0
    B = _B()
    TABLE.update(KO._table())
    check_safe()
    A = Assets(meta)
    print(f"в видеокарте: {sum(t.numel() for t in A.fr.values()) / 1e6:.0f} МБ кадров; кусков в пулах "
          f"{ {k: len(v) for k, v in A.pool.items()} } ({time.time() - t0:.0f} с)", flush=True)
    bank = Bank(cap=1_100_000)
    if not a.no_old:
        prog("подготовка: банк прошлых партий", 0, None)
        print(f"банк прошлых: {load_old(bank)}, строк {bank.n} ({time.time() - t0:.0f} с)", flush=True)
    HW.empty_cache()
    if a.capacity:
        capacity(A, bank, a.capacity)
        return 0
    ctx = Ctx(A, bank, bool(a.test))
    if a.test:
        out = WORK / "test"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        jobs = [("test", k) for k in range(1, a.test + 1)]
    else:
        jobs = [("tt", k) for k in range(1, a.tt + 1)] + [("yt", k) for k in range(1, a.yt + 1)]
        jobs.sort(key=lambda j: (j[1], j[0]))
        ctx.sync()
        print(f"в банке с принятыми: {bank.n} строк, роликов {len(bank.names)}", flush=True)
    total = len(jobs)
    if a.test:
        shutil.rmtree(WORK / "claims" / "test", ignore_errors=True)
    claims = NODE.Claims(WORK / "claims" / ("test" if a.test else "batch"))
    errors: list = []
    t_build = time.time()
    last_ec = time.time()

    def claimed(tag: str, i: int):
        key = f"{tag}_{i:03d}"
        if not a.test:
            d, name = out_name(tag, i)
            if (d / name).exists() and (ACC / f"{name}.npy").exists():
                return None
        if not claims.take(key):
            return None
        try:
            msg = build_one(ctx, tag, i, WORK / "test" if a.test else None)
            claims.done(key)
            if a.test:
                pl = json.loads((WORK / "plans" / f"{tag}_{i:03d}.json").read_text(encoding="utf-8"))
                _d, name = out_name(tag, i)
                qa_sheet(WORK / "test" / name, pl, WORK / "test" / f"_qa_{i:03d}.jpg")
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
                    print(f"  [{ctx.done}/{total}] {msg}  {el / 60:.1f} мин, {ctx.done / max(el / 60, 0.01):.1f}/мин  "
                          f"{ctx.stat}", flush=True)
                except Exception as e:  # noqa: BLE001
                    tries[j] = tries.get(j, 0) + 1
                    if tries[j] >= 2:
                        errors.append((j, repr(e)))
                    print(f"  ОШИБКА {j}: {e}\n{traceback.format_exc()[-800:]}", flush=True)
                prog(f"сборка + проверка {ctx.stat}", ctx.done, total)
                if time.time() - last_ec > 10:
                    HW.empty_cache()
                    last_ec = time.time()
        left = [j for j in jobs if not claims.is_done(f"{j[0]}_{j[1]:03d}") and tries.get(j, 0) < 2]
        if left and all(claims.busy_elsewhere(f"{t}_{k:03d}") for t, k in left):
            prog(f"жду соседа: {len(left)} роликов собирает другая машина", ctx.done, total)
            time.sleep(15)
    prog("готово", ctx.done, total)
    print(f"ГОТОВО: {ctx.done} из {total}, ошибок {len(errors)}, {time.time() - t0:.0f} с, {ctx.stat}", flush=True)
    for e in errors:
        print("  ", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
