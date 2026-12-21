#!/usr/bin/env python3
"""
1629 Inspoy — реф https://youtu.be/ULTU_XF7A78 = наш 1390 «clothes i find extremely swaggy in fall», версия 8 с из партии
cover2 (build_1390_reels.py --short, PICK1390=output/1390_pick10): обложка → 8 видов джинсов коллажем 2×2 (A B / B A) с
плашкой, подпись Inspoy + карточка App Store с cargo. Склейки рефа кадр в кадр (0/42/73/98/122/141/171/196/221/240),
звук рефа (output/_work/1390_music_8s_bass1st.wav, корреляция 0,99 при сдвиге 0).

ТЗ: «На первый кадр добавить анимацию, чтобы какое-то движение происходило. Движение самого фото на секунду /
Пачку на ютуб и тт (оба видео) / 400/400 / по 200 в папке / схожесть 0-1 проц».
→ фото обложки движется все 1,4 с обложки (наезд / отъезд / панорама / наклон / поворот ≤ 3° / диагональ — у ролика свой
  вид, сила и кривая), текст стоит на месте; остальное — как в рефе.

Быстрый рецепт (build_inspoy_moveon_v2 / build_1626_jj):
- все кадры собираются в torch на видеокарте (фото загружены один раз, тексты/плашки/карточка — RGBA один раз),
  в ffmpeg идут сырые yuv420p через pipe (матрица BT.601 как у прежних 1390 — тот же цвет), NVENC;
- прогноз отпечатков ДО сборки (клетки 16×17 по Y) против банка: 1332 сданных 1390 + принятые этой партии;
  совпавшее (обложка / слайд) перебирается без рендера;
- после сборки одна распаковка: отпечатки каждого кадра, bad_frames, покадровая сверка с планом;
- уникальность ПО ПАРАМ (как итоговая check_uniq_allframes): для каждого ролика банка — кадры кандидата, узнанные в нём,
  + его кадры, узнанные в кандидате (≤ 40 бит, прямые и зеркальные), должно быть ≤ 2 (≤ 0,83 % из 240);
- банк — выделен один раз, заполняется кусками ≤ 64 МБ (half), одинаковые кадры ролика — одна строка с весом.

Две машины (docs/TWO_MACHINES.md): заявки core/farm_node.Claims, общий банк acc/*.npy под acc/.bank.lock, временное — local_dir.

  python build_1629_inspoy.py --test 6                 # → output/_work/1629/test (+ QA-листы с безопасной рамкой)
  python build_1629_inspoy.py --capacity 300           # прогноз ёмкости без рендера
  python build_1629_inspoy.py --tt 400 --yt 400 --jobs 4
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
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PICK1390", str(ROOT / "output" / "1390_pick10"))
import build_1390_reels as R90  # noqa: E402
import core.gpu_ffmpeg as G  # noqa: E402
from core import farm_node as NODE  # noqa: E402
from core import hw as HW  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402
from core.safe_zones import check_box, draw_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
ID = "1685"
PICK = Path(os.environ["PICK1390"])
WORK = ROOT / "output" / "_work" / "1685"
ACC = WORK / "acc"
OLD_BANK = ROOT / "output" / "_work" / "1629" / "old_bank.npz"     # 1332 старых 1390
OLD_ACC = ROOT / "output" / "_work" / "1629" / "acc"               # + 800 сданных 1629
JOBS_DIR = NODE.local_dir(WORK / "jobs")
MUSIC = ROOT / "output" / "_work" / "1390_music_8s_bass1st.wav"
AUDIO = WORK / "audio_8s.m4a"
MARKS = [round(t * FPS) for t in R90.SHORT_CUTS] + [round(R90.SHORT_END * FPS)]
NF = MARKS[-1]
NSL = [b - a for a, b in zip(MARKS, MARKS[1:])]          # 42 обложка + 8 слайдов
N_COVER = NSL[0]
assert NF == 240 and N_COVER == 42, MARKS
SLOTS = [s for s, _t in R90.SLIDES[1:]]
LABELS = [t for _s, t in R90.SLIDES[1:]]
COVER_TEXT = R90.SLIDES[0][1]
CAP_FROM = 7 - 1     # 20.11 (1685): рекомендация Inspoy только на двух последних слайдах (studded + raw denim)
NO_MIRROR = {"embroidered", "graphic"}                   # надписи на джинсах (ROBIN'S JEAN, LDN) — не зеркалим
THR, ACC_MAX, THR_PRED = 40, 2, 44
Q8 = 8
DEBUG = os.environ.get("D1629")

# лица/джинсы обложек (доли исходника) — текст не должен на них заезжать ни в одном кадре движения
from make_1390_cover_layout import BOXES as CBOX  # noqa: E402

# ---------------- torch ----------------
import torch  # noqa: E402
import torch.nn.functional as TF  # noqa: E402

GDEV = HW.device()
BDT = torch.half if HW.half_ok() else torch.float32
GPU_SEM = threading.BoundedSemaphore(int(os.environ.get("G1629_SEM", "1" if GDEV == "xpu" else "2")))
BANK_LOCK = threading.Lock()


def _aa_ok() -> bool:
    try:
        x = torch.rand(1, 3, 64, 64, device=GDEV)
        TF.interpolate(x, size=(32, 32), mode="bicubic", align_corners=False, antialias=True)
        g = TF.affine_grid(torch.eye(2, 3, device=GDEV)[None], (1, 3, 16, 16), align_corners=False)
        TF.grid_sample(x, g, mode="bilinear", padding_mode="border", align_corners=False)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[1629] antialias/grid_sample на {GDEV} нет: {e!r}"[:200], flush=True)
        return False


AA = _aa_ok()


def resize_t(x: torch.Tensor, size: tuple[int, int]) -> torch.Tensor:
    """(3,h,w) float → (3,*size): bicubic, при уменьшении со сглаживанием."""
    return TF.interpolate(x[None], size=size, mode="bicubic", align_corners=False, antialias=AA)[0].clamp(0, 255)


def _tt(im: Image.Image) -> torch.Tensor:
    return torch.from_numpy(np.asarray(im, np.uint8).copy()).permute(2, 0, 1).contiguous().to(GDEV)


def _over(base: torch.Tensor, rgba: torch.Tensor, x: int = 0, y: int = 0) -> None:
    """base (3,H,W) 0..1 ← rgba uint8 (4,h,w) в точке (x, y)."""
    h, w = rgba.shape[1:]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(base.shape[2], x + w), min(base.shape[1], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    src = rgba[:, y0 - y:y1 - y, x0 - x:x1 - x].float() / 255
    a = src[3:4]
    base[:, y0:y1, x0:x1] = base[:, y0:y1, x0:x1] * (1 - a) + src[:3] * a


# ---------------- материалы ----------------
def hq(src: Path, k: float) -> Image.Image:
    """Фото с подтяжкой качества (как R90.fit_hq): мягкий денойз JPEG-кубиков → Lanczos ×k → резкость."""
    import cv2
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    a = cv2.fastNlMeansDenoisingColored(np.asarray(im), None, 3, 3, 5, 15)
    im = Image.fromarray(a).resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(radius=1.6 * k, percent=60, threshold=2))


def cover_files() -> list[Path]:
    fs = sorted(f for f in (PICK / "cover").iterdir() if f.suffix.lower() in R90.EXT and not f.name.startswith("_"))
    extra = os.environ.get("C1629_EXTRA")                 # запасные обложки (pick9) — если не хватит ёмкости
    if extra:
        fs += sorted(f for f in Path(extra).iterdir() if f.suffix.lower() in R90.EXT and not f.name.startswith("_"))
    return fs


def close_box(src: Path, iw: int, ih: int):
    """Рамка крупного плана (как R90.close_up): от талии вниз, 9:16 — или None."""
    f = PICK / "_close.json"
    box = json.loads(f.read_text(encoding="utf-8")).get(f"{src.parent.name}/{src.stem}") if f.exists() else None
    if not box:
        return None
    cx, top, wf = box
    w = wf * iw
    h = min(w * H / W, ih * (1 - top))
    w = h * W / H
    x0 = min(max(0, cx * iw - w / 2), iw - w)
    return (x0, top * ih, w, h)


def cover_text_block(src: Path) -> tuple[Image.Image, dict]:
    """Столбик текста обложки (как R90.cover): Bebas по слову в строку, двойная тень."""
    lay = R90.cover_layout(src, "v")
    cap = round(R90.COVER_CAP * H * lay.get("s", 1.0))
    lines = [R90.bebas(ln, cap, R90.COVER_COLOR) for ln in COVER_TEXT.split(R90.NL)]
    step = round(cap * R90.COVER_STEP)
    blk = Image.new("RGBA", (max(l.width for l in lines), step * (len(lines) - 1) + lines[-1].height), (0, 0, 0, 0))
    for k, l in enumerate(lines):
        blk.alpha_composite(l, ((blk.width - l.width) // 2, k * step))
    blk = R90.add_shadow(R90.add_shadow(blk, blur=2.5, opacity=0.8, offset=(0, 2), grow=1),
                         blur=18, opacity=0.55, offset=(0, 0), grow=10)
    return blk, lay


class Assets:
    """Всё повторяющееся — в видеокарте один раз."""

    def __init__(self):
        t0 = time.time()
        R90.PICK = PICK
        ps = R90.pools()
        self.pairs = {slot: ps[k + 1] for k, slot in enumerate(SLOTS)}
        self.covers = cover_files()
        photos = sorted({p for v in self.pairs.values() for t in v for p in t})
        self.size: dict[str, tuple[int, int]] = {}
        self.k: dict[str, float] = {}
        self.photo: dict[str, torch.Tensor] = {}
        self.close: dict[str, tuple | None] = {}

        def load(job):
            p, k = job
            im = ImageOps.exif_transpose(Image.open(p))
            return p, k, im.size, hq(p, k)
        jobs = [(p, 1.25) for p in photos] + [(c, 2.0) for c in self.covers]
        with ThreadPoolExecutor(8) as ex:
            for p, k, size, im in ex.map(load, jobs):
                key = str(p)
                self.size[key], self.k[key] = size, k
                self.photo[key] = _tt(im)
                self.close[key] = close_box(p, *size)
        # плашки на пару (цвет — из палитры двух фото), подпись, карточка
        self.plate: dict = {}
        thumbs = {str(p): ImageOps.exif_transpose(Image.open(p)).convert("RGB").resize((270, 480)) for p in photos}
        for slot, lab in zip(SLOTS, LABELS):
            for a, b in self.pairs[slot]:
                key = (slot, frozenset((str(a), str(b))))
                if key not in self.plate:
                    self.plate[key] = _tt(R90.plate(lab, [thumbs[str(a)], thumbs[str(b)]]))
        cap = R90.B.text_block(R90.CAPTION, H, R90.CAPTION_PX)
        self.caption = _tt(cap)
        card = R90.store_card()
        self.card = _tt(card)
        self.card_pad = (card.width - R90.CARD_W) // 2
        self.ctext: dict = {}
        self.ctext4: dict = {}                             # текст обложки в 1/4 — для быстрого прогноза
        for c in self.covers:
            blk, lay = cover_text_block(c)
            self.ctext[str(c)] = (_tt(blk), blk.size, lay)
            b4 = blk.convert("RGBa").resize((round(blk.width / 4), round(blk.height / 4)), Image.Resampling.BOX)
            self.ctext4[str(c)] = _tt(b4.convert("RGBA"))
        print(f"материалы в видеокарте: {len(photos)} фото, {len(self.covers)} обложек, {len(self.plate)} плашек "
              f"({time.time() - t0:.0f} с)", flush=True)


# ---------------- план ----------------
CAP_CY, CARD_CY = (0.222, 0.25), (0.65, 0.68)
MOTIONS = ("push", "pull", "pan", "tilt", "rot", "diag")
EASES = ("lin", "out", "inout")


def ease(u: float, kind: str) -> float:
    if kind == "out":
        return 1 - (1 - u) ** 2
    if kind == "inout":
        return 0.5 - 0.5 * math.cos(math.pi * u)
    return u


def roll_motion(rng: random.Random) -> dict:
    """Движение обложки: своя «точка» ролика (зум, сдвиг, наклон — разбросаны по всему допустимому) и короткое
    видимое движение вокруг неё (наезд / отъезд / панорама / наклон / поворот / диагональ). 18–19.11 замер: если
    все движения идут через центр кадра, ролики одной обложки совпадают кадрами в 88–98 % пар."""
    kind = rng.choice(MOTIONS)
    mb = rng.uniform(1.10, 1.32)
    xb, yb = rng.uniform(-0.055, 0.055), rng.uniform(-0.05, 0.05)
    rb = rng.uniform(-2.2, 2.2) if rng.random() < 0.6 else 0.0
    dm = dx = dy = dr = 0.0
    sg = rng.choice((-1, 1))
    if kind == "push":
        dm = rng.uniform(0.09, 0.15)
    elif kind == "pull":
        dm = -rng.uniform(0.09, 0.15)
    elif kind == "pan":
        dx = sg * rng.uniform(0.04, 0.06)
    elif kind == "tilt":
        dy = sg * rng.uniform(0.035, 0.05)
    elif kind == "rot":
        dr = sg * rng.uniform(2.0, 3.0)
        dm = rng.uniform(0.03, 0.06)
    else:                                                    # diag: наезд + сдвиг по диагонали
        dm = rng.uniform(0.05, 0.09)
        dx, dy = sg * rng.uniform(0.02, 0.035), rng.choice((-1, 1)) * rng.uniform(0.015, 0.03)
    return dict(kind=kind, ease=rng.choice(EASES), m0=mb - dm / 2, m1=mb + dm / 2, dx0=xb - dx / 2, dx1=xb + dx / 2,
                dy0=yb - dy / 2, dy1=yb + dy / 2, r0=rb - dr / 2, r1=rb + dr / 2,
                tjx=rng.uniform(-0.012, 0.012), tjy=rng.uniform(-0.02, 0.02))


def cover_geom(A: Assets, cover: str, mv: dict):
    """Кадры движения: [(центр x, y, ширина, высота окна, угол)] в пикселях фото hq + позиция текста. None — окно
    выходит за фото или текст заезжает на лицо/джинсы сильнее, чем в раскладке."""
    t, (bw, bh), lay = A.ctext[cover]
    k = A.k[cover]
    iw0, ih0 = A.size[cover]
    iw, ih = iw0 * k, ih0 * k
    z, ox, oy = lay.get("z", 1.0), lay.get("ox", 0.5), lay.get("oy", 0.45)
    sc = max(W / iw, H / ih) * z
    cw0, ch0 = W / sc, H / sc
    c0x, c0y = ox * (iw - cw0) + cw0 / 2, oy * (ih - ch0) + ch0 / 2
    cx_t = lay.get("cx") or (R90.COVER_CX_R if Path(cover).stem.endswith("_R") else R90.COVER_CX)
    tx = min(max(140, round((cx_t + mv["tjx"]) * W - bw / 2)), 940 - bw)
    ty = round((lay.get("cy", R90.COVER_CY) + mv["tjy"]) * H - bh / 2)
    if check_box(W, H, (tx, ty, tx + bw, ty + bh)):
        return None
    sh = 26                                                # поля тени вокруг букв
    tbox = (tx + sh, ty + sh, tx + bw - sh, ty + bh - sh)
    boxes = CBOX.get(Path(cover).stem)
    # наезд — к центру фигуры (человек остаётся на своём месте в кадре, не уходит за край)
    if boxes:
        b = boxes["body"]
        ax, ay = (b[0] + b[1]) / 2 * iw, (b[2] * 0.6 + b[3] * 0.4) * ih
    else:
        ax, ay = c0x, c0y
    fr = []
    for f in range(N_COVER):
        u = ease(f / (N_COVER - 1), mv["ease"])
        m = mv["m0"] + (mv["m1"] - mv["m0"]) * u
        cw, ch = cw0 / m, ch0 / m
        cx = ax + (c0x - ax) / m + (mv["dx0"] + (mv["dx1"] - mv["dx0"]) * u) * cw0
        cy = ay + (c0y - ay) / m + (mv["dy0"] + (mv["dy1"] - mv["dy0"]) * u) * ch0
        th = math.radians(mv["r0"] + (mv["r1"] - mv["r0"]) * u)
        ex = (cw * abs(math.cos(th)) + ch * abs(math.sin(th))) / 2
        ey = (cw * abs(math.sin(th)) + ch * abs(math.cos(th))) / 2
        if cx - ex < 0 or cx + ex > iw or cy - ey < 0 or cy + ey > ih:
            return None
        fr.append((cx, cy, cw, ch, th))

    def inter(face, f) -> float:
        """Доля рамки (лицо/джинсы) под текстом в кадре f."""
        cx, cy, cw, ch, th = fr[f]
        pts = []
        for px in (face[0], face[1]):
            for py in (face[2], face[3]):
                dx, dy = px * iw - cx, py * ih - cy
                rx = dx * math.cos(-th) - dy * math.sin(-th)
                ry = dx * math.sin(-th) + dy * math.cos(-th)
                pts.append((rx * W / cw + W / 2, ry * H / ch + H / 2))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        b = (min(xs), max(xs), min(ys), max(ys))
        iw_ = max(0.0, min(b[1], tbox[2]) - max(b[0], tbox[0]))
        ih_ = max(0.0, min(b[3], tbox[3]) - max(b[2], tbox[1]))
        return iw_ * ih_ / max(1.0, (b[1] - b[0]) * (b[3] - b[2]))
    if boxes:
        for part, tol in (("face", 0.02), ("jeans", 0.06)):
            if max(inter(boxes[part], f) for f in (0, N_COVER // 2, N_COVER - 1)) > tol:
                return None
    return fr, (tx, ty), (iw, ih)


def roll_cover(A: Assets, rng: random.Random, cover: str) -> dict:
    for _ in range(400):
        mv = roll_motion(rng)
        if cover_geom(A, cover, mv) is not None:
            return dict(cover=cover, **mv)
    raise RuntimeError(f"{Path(cover).name}: движение не подобрано")


def roll_tile(A: Assets, rng: random.Random, slot: str, photo: str) -> dict:
    mir = slot not in NO_MIRROR and rng.random() < 0.5
    close = A.close[photo] is not None and rng.random() < 0.5
    z = rng.uniform(1.0, 1.42) if mir else rng.uniform(1.10, 1.45)   # прежние партии: без зеркала, зум 1–1,07
    return dict(photo=photo, mirror=mir, close=close, z=z, ox=rng.uniform(0, 1), oy=rng.uniform(0.05, 0.95))


def roll_slide(A: Assets, rng: random.Random, k: int, new_pair: bool = True, pair=None) -> dict:
    slot = SLOTS[k]
    if pair is None:
        pair = rng.choice(A.pairs[slot])
    a, b = (str(pair[0]), str(pair[1])) if rng.random() < 0.5 else (str(pair[1]), str(pair[0]))
    return dict(slot=slot, a=roll_tile(A, rng, slot, a), b=roll_tile(A, rng, slot, b),
                cap_cy=rng.uniform(*CAP_CY), card_cy=rng.uniform(*CARD_CY))


def plan(A: Assets, seed: int, cover_idx: int) -> dict:
    rng = random.Random(seed)
    cover = str(A.covers[cover_idx % len(A.covers)])
    return dict(seed=seed, cover=roll_cover(A, rng, cover), slides=[roll_slide(A, rng, k) for k in range(8)],
                fseed=rng.randrange(10 ** 9))


# ---------------- «поле света» (как moveon v2): лёгкое затемнение волнами + клетками сетки отпечатка ----------------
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


ADD_AMP = float(os.environ.get("F1629_ADD", "0.024"))   # ± к яркости (доля 255): тёмные ровные места ночных фото


def field_t(fseed: int) -> torch.Tensor:
    """(2,H,W): [0] — множитель (лёгкое затемнение волнами и клетками), [1] — добавка ±ADD_AMP по клеткам сетки
    отпечатка. Множитель почти не трогает тёмные ровные места ночных фото (там и решаются биты отпечатка), добавка —
    трогает: ±4 из 255 глазом не видно, а биты таких клеток у каждого ролика свои."""
    rng = random.Random(fseed)
    a = 0.03 * (0.5 + 0.5 * wave_field(rng)) + 0.035 * cell_field(rng)
    r2 = random.Random(fseed + 17)
    b = ADD_AMP * (0.75 * (cell_field(r2) * 2 - 1) + 0.25 * wave_field(r2))
    t = torch.from_numpy(np.ascontiguousarray(np.stack([1 - a, b]), np.float32)).to(GDEV)[None]
    return TF.interpolate(t, size=(H, W), mode="bilinear", align_corners=False)[0]


def apply_field(can: torch.Tensor, fld: torch.Tensor) -> torch.Tensor:
    return can * fld[0:1] + fld[1:2]


# ---------------- кадры на видеокарте ----------------
def to_yuv(can: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """(3,H,W) 0..1 → (байты yuv420p uint8, Y float) — матрица BT.601, ограниченный диапазон (как swscale у прежних 1390)."""
    r, g, b = can[0] * 255, can[1] * 255, can[2] * 255
    y = 16 + 0.256788 * r + 0.504129 * g + 0.097906 * b
    u = 128 - 0.148223 * r - 0.290993 * g + 0.439216 * b
    v = 128 + 0.439216 * r - 0.367788 * g - 0.071427 * b
    u2 = TF.avg_pool2d(u[None, None], 2)[0, 0]
    v2 = TF.avg_pool2d(v[None, None], 2)[0, 0]
    q = lambda t: t.round().clamp(0, 255).to(torch.uint8).flatten()  # noqa: E731
    return torch.cat([q(y), q(u2), q(v2)]), y


def tile_t(A: Assets, t: dict) -> torch.Tensor:
    ph = A.photo[t["photo"]]
    k = A.k[t["photo"]]
    iw, ih = A.size[t["photo"]]
    rx, ry, rw, rh = A.close[t["photo"]] if t["close"] else (0, 0, iw, ih)
    s = max((W // 2) / rw, (H // 2) / rh) * t["z"]
    cw, ch = (W // 2) / s, (H // 2) / s
    x0, y0 = rx + (rw - cw) * t["ox"], ry + (rh - ch) * t["oy"]
    xa, ya = int(round(x0 * k)), int(round(y0 * k))
    xb, yb = min(ph.shape[2], int(round((x0 + cw) * k))), min(ph.shape[1], int(round((y0 + ch) * k)))
    crop = ph[:, ya:yb, xa:xb].float()
    out = resize_t(crop, (H // 2, W // 2))
    return out.flip(-1) if t["mirror"] else out


def slide_t(A: Assets, pl: dict, k: int, fld: torch.Tensor) -> torch.Tensor:
    s = pl["slides"][k]
    ta, tb = tile_t(A, s["a"]) / 255, tile_t(A, s["b"]) / 255
    can = torch.empty((3, H, W), device=GDEV)
    h2, w2 = H // 2, W // 2
    can[:, :h2, :w2], can[:, :h2, w2:], can[:, h2:, :w2], can[:, h2:, w2:] = ta, tb, tb, ta
    can = apply_field(can, fld)
    p = A.plate[(s["slot"], frozenset((s["a"]["photo"], s["b"]["photo"])))]
    _over(can, p, (W - p.shape[2]) // 2, (H - p.shape[1]) // 2)
    if k >= CAP_FROM:
        c = A.caption
        _over(can, c, (W - c.shape[2]) // 2, round(s["cap_cy"] * H - c.shape[1] / 2))
        c = A.card
        _over(can, c, (W - c.shape[2]) // 2, round(s["card_cy"] * H - c.shape[1] / 2))
    return can.clamp(0, 1)


def slide_boxes(A: Assets, pl: dict, k: int) -> list:
    s = pl["slides"][k]
    p = A.plate[(s["slot"], frozenset((s["a"]["photo"], s["b"]["photo"])))]
    x, y = (W - p.shape[2]) // 2, (H - p.shape[1]) // 2
    out = [(x, y, x + p.shape[2], y + p.shape[1])]
    if k >= CAP_FROM:
        c = A.caption
        x, y = (W - c.shape[2]) // 2, round(s["cap_cy"] * H - c.shape[1] / 2)
        out.append((x, y, x + c.shape[2], y + c.shape[1]))
        c, pd = A.card, A.card_pad
        x, y = (W - c.shape[2]) // 2, round(s["card_cy"] * H - c.shape[1] / 2)
        out.append((x + pd, y + pd, x + c.shape[2] - pd, y + c.shape[1] - pd))
    return out


def cover_frames(A: Assets, pl: dict, fld: torch.Tensor, keep_yuv: bool):
    """42 кадра обложки: окно фото движется (affine_grid/grid_sample), текст на месте → (yuv|None, Y клетки, эталон 1/8)."""
    cv = pl["cover"]
    geo = cover_geom(A, cv["cover"], cv)
    fr, (tx, ty), (iw, ih) = geo
    ph = A.photo[cv["cover"]].float()[None] / 255
    if keep_yuv:
        t, oh, ow, f_ = A.ctext[cv["cover"]][0], H, W, fld
    else:                                                  # прогноз: кадры в 1/4 (клетки 16×17 — те же средние)
        t, oh, ow = A.ctext4[cv["cover"]], H // 4, W // 4
        f_ = TF.avg_pool2d(fld[None], 4)[0]
        tx, ty = round(tx / 4), round(ty / 4)
    yuv, cells, ref = [], [], []
    for cx, cy, cw, ch, th in fr:
        c, s = math.cos(th), math.sin(th)
        theta = torch.tensor([[[cw / iw * c, -ch / iw * s, 2 * cx / iw - 1],
                               [cw / ih * s, ch / ih * c, 2 * cy / ih - 1]]], dtype=torch.float32, device=GDEV)
        grid = TF.affine_grid(theta, (1, 3, oh, ow), align_corners=False)
        can = TF.grid_sample(ph, grid, mode="bilinear", padding_mode="border", align_corners=False)[0]
        can = apply_field(can, f_)
        _over(can, t, tx, ty)
        if keep_yuv:
            q, y = to_yuv(can.clamp(0, 1))
            yuv.append(q)
        else:
            cc = can.clamp(0, 1) * 255
            y = 16 + 0.256788 * cc[0] + 0.504129 * cc[1] + 0.097906 * cc[2]
        cells.append(TF.adaptive_avg_pool2d(y[None, None], (16, 17))[0, 0])
        ref.append(TF.adaptive_avg_pool2d(y[None, None], (H // Q8, W // Q8))[0, 0])
    return (yuv if keep_yuv else None), torch.stack(cells), torch.stack(ref)


def slide_frames(A: Assets, pl: dict, ks, fld: torch.Tensor, keep_yuv: bool, out: dict) -> None:
    for k in ks:
        can = slide_t(A, pl, k, fld)
        q, y = to_yuv(can)
        out[k] = ((q if keep_yuv else None), TF.adaptive_avg_pool2d(y[None, None], (16, 17))[0, 0],
                  TF.adaptive_avg_pool2d(y[None, None], (H // Q8, W // Q8))[0, 0])


def rgb_of(A: Assets, pl: dict, k: int) -> Image.Image:
    """Кадр для QA-листа: k = −1 — первый кадр обложки, −2 — последний, 0..7 — слайды."""
    fld = field_t(pl["fseed"])
    if k < 0:
        cv = pl["cover"]
        fr, (tx, ty), (iw, ih) = cover_geom(A, cv["cover"], cv)
        cx, cy, cw, ch, th = fr[0 if k == -1 else -1]
        c, s = math.cos(th), math.sin(th)
        theta = torch.tensor([[[cw / iw * c, -ch / iw * s, 2 * cx / iw - 1],
                               [cw / ih * s, ch / ih * c, 2 * cy / ih - 1]]], dtype=torch.float32, device=GDEV)
        grid = TF.affine_grid(theta, (1, 3, H, W), align_corners=False)
        can = TF.grid_sample(A.photo[cv["cover"]].float()[None] / 255, grid, mode="bilinear", padding_mode="border",
                             align_corners=False)[0]
        can = apply_field(can, fld)
        _over(can, A.ctext[cv["cover"]][0], tx, ty)
    else:
        can = slide_t(A, pl, k, fld)
    return Image.fromarray((can.clamp(0, 1) * 255).round().to(torch.uint8).permute(1, 2, 0).cpu().numpy())


# ---------------- банк (выделен один раз, куски ≤ 64 МБ, half) ----------------
class Bank:
    """Прямые отпечатки ±1 уникальных кадров каждого ролика (+ номер ролика и вес = сколько кадров ролика такие)."""
    CH = 131072

    def __init__(self, cap: int = 0):
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=BDT, device=GDEV)
        self.n = 0
        self.vid = np.zeros(0, np.int32)
        self.w = np.zeros(0, np.float32)
        self.names: list[str] = []
        self.index: dict[str, int] = {}

    def add(self, name: str, h01: np.ndarray) -> None:
        """h01 (кадры, 256) 0/1 — прямые отпечатки всех кадров ролика."""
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
        self.w = np.concatenate([self.w, cnt.astype(np.float32)])

    def pairs(self, qd: torch.Tensor, qm: torch.Tensor, wq: np.ndarray, thr: int) -> tuple[int, set]:
        """Кандидат (строки: прямые qd, зеркальные qm ±1, веса wq) → (худшая пара: кадров кандидата, узнанных в ролике
        банка, + кадров ролика, узнанных в кандидате; строки кандидата, из-за которых пары > ACC_MAX)."""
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
            worst = max(worst, int(round(c)))
            if c > ACC_MAX:
                rows |= set(ci.tolist())
        return worst, rows


def bits(cells: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Клетки (N,16,17) → прямые и зеркальные ±1 (N,256)."""
    h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
    fl = cells.flip(2)
    m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
    return h.to(BDT) * 2 - 1, m.to(BDT) * 2 - 1


def hash01(H_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    H_ = np.asarray(H_, np.int16)
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return h.astype(np.uint8), m.astype(np.uint8)


def load_old(bank: Bank) -> int:
    d = np.load(OLD_BANK, allow_pickle=True)["d"].item()
    for k, (a, _mt) in d.items():
        bank.add("old:" + k, a[:, 0])
    n = len(d)
    for f in sorted(OLD_ACC.glob("*.npy")):
        try:
            a = np.unpackbits(np.load(f), axis=1)[:, :256]
        except (OSError, ValueError):
            continue
        bank.add("old1629:" + f.name, a)
        n += 1
    return n


# ---------------- сборка ----------------
def make_audio() -> None:
    if AUDIO.exists():
        return
    AUDIO.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(MUSIC), "-t", f"{NF / FPS:.3f}", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "44100", str(AUDIO)], check=True)


def render(frames: list[bytes], dest: Path) -> None:
    """Сырые yuv420p (каждый кадр по порядку) → pipe → NVENC + звук рефа."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", f"{W}x{H}",
           "-framerate", str(FPS), "-i", "pipe:0", "-i", str(AUDIO), "-map", "0:v", "-map", "1:a",
           "-frames:v", str(NF), *G.NVENC, "-c:a", "copy", "-t", f"{NF / FPS:.3f}", *G.CLEAN, str(dest)]
    with gpu_slot():
        for attempt in range(2):
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                for fr in frames:
                    p.stdin.write(fr)
                p.stdin.close()
                err = p.stderr.read()
                p.wait(timeout=300)
            except (OSError, subprocess.TimeoutExpired) as e:
                p.kill()
                err = repr(e).encode()
            if p.returncode == 0 and dest.exists():
                return
            if attempt == 1:
                raise RuntimeError(f"ffmpeg: {err[-500:]!r}")


def decode_checks(path: Path, keep: Path) -> tuple:
    """ОДНА распаковка готового ролика: серые 1/8 (сверка), RGB 54×96 (пустые/повторы), 17×16 (отпечатки)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-i", str(path), "-filter_complex",
                    f"[0:v]split=3[a][b][c];[a]scale={W // Q8}:{H // Q8}:flags=area,format=gray[g];"
                    f"[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                    "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                    "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True)
    return (np.fromfile(g, np.uint8).reshape(-1, H // Q8, W // Q8).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


def frame_check(out: np.ndarray, cref: np.ndarray, sref: np.ndarray, margin: float = 0.8, junk: float = 14.0) -> list:
    """КАЖДЫЙ кадр против плана: обложка — ближайший из ±3 кадров плана должен быть «свой»; слайд — ближе всего свой
    слайд (не соседний) и не мусор."""
    if len(out) != NF:
        return [("кадров", len(out), NF)]
    flags = []
    for j in range(N_COVER):
        d = {dk: float(np.abs(out[j] - cref[j + dk]).mean()) for dk in range(-3, 4) if 0 <= j + dk < N_COVER}
        best = min(d, key=d.get)
        if d[best] > junk:
            flags.append((j, "обложка", "мусор", round(d[best], 1)))
        elif best != 0 and d[0] - d[best] > margin:
            flags.append((j, "обложка", best, round(d[0] - d[best], 2)))
    j = N_COVER
    for k in range(8):
        for _t in range(NSL[k + 1]):
            d = {kk: float(np.abs(out[j] - sref[kk]).mean()) for kk in (k - 1, k, k + 1) if 0 <= kk < 8}
            if j - 1 < N_COVER and k == 0:
                d[-1] = float(np.abs(out[j] - cref[-1]).mean())
            best = min(d, key=d.get)
            if best != k or d[k] > junk:
                flags.append((j, f"слайд{k}", best, round(d[k], 1)))
            j += 1
    return flags


_PROG: list = []


def prog(stage: str, done: int = 0, total: int | None = None) -> None:
    if not _PROG:
        _PROG.append(NODE.Progress(Path(__file__).name))
    _PROG[0](stage, done, total)


class Ctx:
    def __init__(self, A: Assets, bank: Bank, test: bool):
        self.A, self.bank, self.test = A, bank, test
        self.done = 0
        self.stat = dict(pred_rej=0, cover=0, slide=0, real_rej=0, bad=0, fr=0)
        self.lock = threading.Lock()
        self.t_sync = 0.0

    def sync(self, force: bool = True) -> None:
        """Подтянуть ролики, принятые соседними процессами и другой машиной (acc/*.npy)."""
        if not ACC.exists() or (not force and time.time() - self.t_sync < 2.0):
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


def predict_and_fit(ctx: Ctx, pl: dict, rr: random.Random, keep_yuv: bool, rounds: int = 60):
    """Прогноз отпечатков → перебор совпавших частей (обложка / слайд). → (ok, план кадров)"""
    A = ctx.A
    fld = field_t(pl["fseed"])
    cyuv, ccells, cref = cover_frames(A, pl, fld, False)
    sl: dict = {}
    slide_frames(A, pl, range(8), fld, False, sl)
    fails_c, fails_s = 0, [0] * 8
    wq = np.array([1.0] * N_COVER + NSL[1:], np.float32)
    for _rnd in range(rounds):
        cells = torch.cat([ccells, torch.stack([sl[k][1] for k in range(8)])])
        qd, qm = bits(cells)
        with BANK_LOCK:
            ctx.sync(force=False)
            worst, rows = ctx.bank.pairs(qd, qm, wq, THR_PRED)
        if worst <= ACC_MAX:
            break
        bad_c = any(r < N_COVER for r in rows)
        bad_s = sorted({r - N_COVER for r in rows if r >= N_COVER})
        with ctx.lock:
            ctx.stat["pred_rej"] += 1
            ctx.stat["cover"] += int(bad_c)
            ctx.stat["slide"] += len(bad_s)
        if bad_c:
            fails_c += 1
            cov = pl["cover"]["cover"]
            if fails_c >= 4:                                # обложка не проходит — другая обложка
                others = [str(c) for c in A.covers if str(c) != cov]
                cov = rr.choice(others)
                fails_c = 0
            pl["cover"] = roll_cover(A, rr, cov)
            _y, ccells, cref = cover_frames(A, pl, fld, False)
        for k in bad_s:
            fails_s[k] += 1
            if fails_s[k] >= 3:
                pl["slides"][k] = roll_slide(A, rr, k)
                fails_s[k] = 0
            else:
                s = pl["slides"][k]
                pair = (s["a"]["photo"], s["b"]["photo"])
                pl["slides"][k] = roll_slide(A, rr, k, pair=pair)
        if bad_s:
            slide_frames(A, pl, bad_s, fld, False, sl)
    else:
        return False, None
    if not keep_yuv:
        return True, None
    cyuv, ccells, cref = cover_frames(A, pl, fld, True)
    slide_frames(A, pl, range(8), fld, True, sl)
    frames = [q.cpu().numpy().tobytes() for q in cyuv]
    sbytes = [sl[k][0].cpu().numpy().tobytes() for k in range(8)]
    for k in range(8):
        frames += [sbytes[k]] * NSL[k + 1]
    return True, (frames, cref.cpu().numpy(), torch.stack([sl[k][2] for k in range(8)]).cpu().numpy())


def out_name(tag: str, i: int) -> tuple[Path, str]:
    part = 1 if i <= 250 else 2
    d = ROOT / "output" / f"{ID}_inspoy_{tag.upper()}_250_p{part}"
    return d, f"inspoy_{tag}_{i:03d}_{ID}.mp4"


def build_one(ctx: Ctx, tag: str, i: int, dest_dir: Path | None = None) -> str:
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
        seed = (base * 100000 + i) * 100 + att + int(os.environ.get("S1629", "0")) * 7919
        rr = random.Random(seed * 7 + 1)
        pl = plan(ctx.A, seed, (i * 7 + base * 3 + att) % len(ctx.A.covers))
        with GPU_SEM, torch.no_grad():
            ok, fr = predict_and_fit(ctx, pl, rr, True)
        HW.empty_cache()
        if not ok:
            print(f"  {name} попытка {att}: прогноз не сошёлся", flush=True)
            continue
        frames, cref, sref = fr
        tmp = keep / "out.mp4"
        render(frames, tmp)
        del frames
        G_, R_, H_ = decode_checks(tmp, keep)
        bad = G.bad_frames_arr(R_)
        fc = frame_check(G_, cref, sref)
        if bad or fc:
            with ctx.lock:
                ctx.stat["bad" if bad else "fr"] += 1
            print(f"  {name} попытка {att}: bad {bad[:4]} кадры {fc[:4]}", flush=True)
            continue
        hd, hm = hash01(H_)
        u, inv, cnt = np.unique(hd, axis=0, return_inverse=True, return_counts=True)
        um = hm[np.array([np.nonzero(inv.ravel() == k)[0][0] for k in range(len(u))])]
        qd = torch.from_numpy(u.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        qm = torch.from_numpy(um.astype(np.float16) * 2 - 1).to(GDEV).to(BDT)
        part = Path(str(dest) + f".part_{NODE.HOST}")
        shutil.move(str(tmp), str(part))
        with (GPU_SEM if GDEV == "xpu" else contextlib.nullcontext()), BANK_LOCK, NODE.shared_lock(ACC / ".bank.lock"):
            ctx.sync()
            worst, _rows = ctx.bank.pairs(qd, qm, cnt.astype(np.float32), THR)
            if worst > ACC_MAX and not ctx.test:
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
        pj = json.dumps(dict(pl, host=NODE.HOST, worst=worst), ensure_ascii=False, default=str)
        (WORK / "plans").mkdir(parents=True, exist_ok=True)
        (WORK / "plans" / f"{tag}_{i:03d}.json").write_text(pj, encoding="utf-8")
        shutil.rmtree(keep, ignore_errors=True)
        with ctx.lock:
            ctx.done += 1
        return f"{name} (попытка {att}, худшая пара {worst} кадров, {pl['cover']['kind']}/{pl['cover']['ease']}, {NODE.HOST})"
    raise RuntimeError(f"{name}: попытки кончились без приёмки")


def qa_sheet(A: Assets, pl: dict, dest: Path) -> None:
    """QA: 1-й и последний кадр обложки + 8 слайдов с безопасной рамкой и рамками текста."""
    ims = []
    for k in [-1, -2] + list(range(8)):
        im = draw_overlay(rgb_of(A, pl, k))
        if k < 0:
            cv = pl["cover"]
            _fr, (tx, ty), _s = cover_geom(A, cv["cover"], cv)
            bw, bh = A.ctext[cv["cover"]][1]
            ImageDraw.Draw(im).rectangle((tx, ty, tx + bw, ty + bh), outline=(255, 200, 0), width=4)
        else:
            for b in slide_boxes(A, pl, k):
                ImageDraw.Draw(im).rectangle(b, outline=(255, 200, 0), width=4)
        ims.append(im.resize((270, 480)))
    sh = Image.new("RGB", (270 * 5, 480 * 2), "white")
    for k, q in enumerate(ims):
        sh.paste(q, ((k % 5) * 270, (k // 5) * 480))
    sh.save(dest, quality=86)


def check_safe(A: Assets) -> None:
    """Все тексты в безопасной рамке 9:16 при крайних сдвигах (иначе — ошибка до партии)."""
    for cy in CAP_CY:
        c = A.caption
        y = round(cy * H - c.shape[1] / 2)
        x = (W - c.shape[2]) // 2
        bad = check_box(W, H, (x, y, x + c.shape[2], y + c.shape[1]))
        assert not bad, ("подпись", cy, bad)
    for cy in CARD_CY:
        c, pd = A.card, A.card_pad
        y = round(cy * H - c.shape[1] / 2)
        x = (W - c.shape[2]) // 2
        bad = check_box(W, H, (x + pd, y + pd, x + c.shape[2] - pd, y + c.shape[1] - pd))
        assert not bad, ("карточка", cy, bad)
    for key, p in A.plate.items():
        x, y = (W - p.shape[2]) // 2, (H - p.shape[1]) // 2
        bad = check_box(W, H, (x, y, x + p.shape[2], y + p.shape[1]))
        assert not bad, ("плашка", key, bad)


def capacity(A: Assets, bank: Bank, n: int) -> None:
    """Прогноз всей партии без рендера: n роликов подряд, каждый принятый прогноз — в банк (как партия)."""
    ctx = Ctx(A, bank, False)
    ctx.sync = lambda force=True: None
    t0 = time.time()
    fails = 0
    for i in range(1, n + 1):
        seed = (9 * 100000 + i) * 100
        rr = random.Random(seed * 7 + 1)
        pl = plan(A, seed, i % len(A.covers))
        with torch.no_grad():
            ok, _ = predict_and_fit(ctx, pl, rr, False)
            if not ok:
                fails += 1
                continue
            fld = field_t(pl["fseed"])
            _y, cc, _r = cover_frames(A, pl, fld, False)
            sl: dict = {}
            slide_frames(A, pl, range(8), fld, False, sl)
            cells = torch.cat([cc, torch.stack([sl[k][1] for k in range(8)])])
            h = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1).cpu().numpy().astype(np.uint8)
            h = np.concatenate([h[:N_COVER]] + [np.repeat(h[N_COVER + k:N_COVER + k + 1], NSL[k + 1], 0) for k in range(8)])
            bank.add(f"cap:{i}", h)
        if i % 25 == 0:
            print(f"  ёмкость: {i}/{n}, не сошлось {fails}, {ctx.stat}, {time.time() - t0:.0f} с", flush=True)
    print(f"ёмкость: {n} роликов, не сошлось {fails}, перебор {ctx.stat}, {time.time() - t0:.0f} с", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--capacity", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-old", action="store_true", help="без банка сданных (только для быстрых проб)")
    a = ap.parse_args()
    NODE.tee_remote_log(__file__)
    print(f"машина {NODE.HOST}: видео — {HW.mode()}, torch — {GDEV}, промежуточные — {JOBS_DIR}", flush=True)
    t0 = time.time()
    prog("подготовка: материалы", 0, None)
    make_audio()
    A = Assets()
    check_safe(A)
    bank = Bank(cap=600000)
    if not a.no_old:
        prog("подготовка: банк 1332 сданных 1390", 0, None)
        print(f"сданных 1390: {load_old(bank)}, строк банка {bank.n} ({time.time() - t0:.0f} с)", flush=True)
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
        jobs.sort(key=lambda j: (j[1], j[0]))                # TT и YT вперемешку — обе папки растут вместе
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
                qa_sheet(A, pl, WORK / "test" / f"_qa_{i:03d}.jpg")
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
