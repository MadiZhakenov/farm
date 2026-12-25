#!/usr/bin/env python3
"""POST-2616 «колибри» (25.12) — Idle Bank Tycoon текстволлы, повтор 2589 с упором на уникальность.

ТЗ (Google Doc «инст 20» — те же 7 историй, что 2589) + ClickUp: «стараться уникалить ролики, у нас большинство нулей;
текста слова можно видоизменять немного; 500 + 500 + 10» → 500 TT + 500 YT + 10 IG × 6 с.
Лица Влада (downloads/1781/pool) + b-roll с игрой из банка Колибри (downloads/2143/px R*).

Отличия от 2589 (там: лицо 3 с → игра 3 с, вырез человека в углу, один текст на историю):
  * текст у КАЖДОГО ролика свой: в истории случайно меняются мелочи (tacos ↔ burritos, ten ↔ five seconds,
    «so anyway», эмодзи в конце…) — смысл и Idle Bank Tycoon те же;
  * новые схемы склейки (по кругу):  D лицо 2 с → игра 2 с → то же лицо другим клипом 2 с
                                       E игра 2,5 с → лицо 3,5 с      F лицо 3,5 с → игра 2,5 с
                                       J игра 2 с → лицо 2 с → другая игра 2 с;
  * кегль текста ±, блок по центру со сдвигом по высоте, свои старты музыки.
Музыка — свежие noCID 2026 (downloads/2589/music_fresh), −14 LUFS.

  python build_2616_ibt_walls.py --test
  python build_2616_ibt_walls.py --batch --jobs 6 [--reverse]      (ПК + ноутбук: заявки output/_work/2616/claims)
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2589_ibt_walls as P  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

B = P.B
ID = "2616"
W, H, FPS, DUR = 1080, 1920, 30, 6.0
NF = 180
WORK = ROOT / "output" / "_work" / ID
B.ID, B.WORK, B.LAY = ID, WORK, WORK / "layers"
PARTS = [("TT", 500), ("YT", 500), ("IG", 10)]
SHARE = bool(shutil.which("nvidia-smi")) and os.environ.get("NOSHARE") != "1"   # одно устройство cuda на рендер (2615: 7,9 → 4,3 ГБ)
SCHEMES = {"D": [("face", 45), ("broll", 105), ("face2", 30)], "E": [("broll", 120), ("face", 60)],
           "F": [("face", 60), ("broll", 120)], "J": [("broll", 75), ("face", 45), ("broll2", 60)]}

# мелкие замены (юзер/клиент: «текста слова можно видоизменять немного»); заменяются ВСЕ вхождения — история связная
SWAPS = [
    ("burrito", ["sandwich"]),                                  # раньше «tacos → burritos» (иначе «sandwichs»)
    ("so i asked my coworker", ["i asked my coworker", "so i asked my work bestie"]),
    ("tacos", ["burritos"]),
    ("i actually got up", ["i literally got up", "i actually stood up"]),
    ("|| nobody. ||", ["|| no one. ||", "|| nobody there. ||"]),
    ("anyway |", ["so anyway |", "anyways |"]),
    ("ten seconds later", ["five seconds later", "like ten seconds later"]),
    ("a bag of chips", ["a bag of pretzels", "a bag of popcorn"]),
    ("for the 2 p.m.,", ["for the 3 p.m.,", "for the 4 p.m.,"]),
    ("the worst part", ["the funniest part", "the best part"]),
    ("his aunt", ["his grandma", "his sister"]),
    ("five minutes later", ["like five minutes later", "ten minutes later"]),
    ("send flowers.", ["send a cake.", "send balloons."]),
    ("twenty minutes later", ["half an hour later", "fifteen minutes later"]),
    ("at lunch today 😊", ["at lunch today 😭", "at lunch today 😂", "at lunch today"]),
    ("my boss followed me yesterday", ["my boss followed me last week", "my manager followed me yesterday"]),
    ("i panicked and said", ["i panicked and told him"]),
    ("five minutes after", ["like five minutes after", "ten minutes after"]),
    ("while she got coffee.", ["while she grabbed coffee.", "while she went for coffee."]),
    ("a bagel too.", ["a muffin too.", "a croissant too."]),
    ("the weekly update,", ["the monthly update,", "the weekly newsletter,"]),
    ("zero messages.", ["zero new messages.", "no messages."]),
    ("i opened our work chat.", ["i checked our work chat."]),
    ("my coworker", ["my co-worker"]),
]
EMO = ["", "", " 😭", " 💀", " 😂", " 🥲"]


def vary(k: int, rng: random.Random) -> str:
    """Свой вариант текста истории k → ключ в B.PH/B.T (функции базового сборщика читают их по ключу)."""
    ph = P.PH[k]
    for old, alts in SWAPS:
        if old in ph and rng.random() < 0.55:
            ph = ph.replace(old, rng.choice(alts))
    e = rng.choice(EMO)
    if e and not ph.rstrip().endswith(("😊", "😭", "😂")):
        ph = ph.rstrip() + e
    key = f"{k}_{hashlib.md5(ph.encode()).hexdigest()[:6]}"
    if key not in B.PH:
        B.PH[key] = ph
        B.T[key] = " ".join(B.words(p) for s in B.sentences(key) for p in s)
    return key


@functools.lru_cache(maxsize=None)
def pack(key: str, px: int, maxw: int) -> tuple[str, ...] | None:
    """Как B.pack, но ширина строки своя у ролика (форма блока текста — главное, по чему кадры похожи)."""
    lines = []
    for sen in B.sentences(key):
        units = []
        for ph in sen:
            units += [B.words(ph)] if B.line_w(B.words(ph), px) <= maxw else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if B.line_w(u, px) > maxw:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and B.line_w(cand, px) > maxw:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
    return tuple(lines)


def block_h(key: str, px: int, maxw: int) -> int:
    return len(pack(key, px, maxw)) * B.adv(px)


def fit(rng: random.Random, key: str) -> tuple[int, int, int]:
    """Кегль, ширина и середина блока по высоте — свои у каждого ролика; блок целиком в y 230–1500."""
    for _ in range(80):
        px = B.PX + rng.choice([-5, -4, -3, -2, -1, 0, 1, 2])
        maxw = rng.choice([600, 650, 700, 750, 790])
        if not pack(key, px, maxw):
            continue
        bh = block_h(key, px, maxw)
        lo, hi = 230 + bh / 2, 1500 - bh / 2
        if lo > hi:
            continue
        if lo <= P.YC <= hi:                                       # юзер 25.12: «чисто по центру» — середина блока = центр кадра
            return px, maxw, P.YC
    raise RuntimeError(f"не влезает: {key}")


def layer(key: str, px: int, maxw: int, yc: int, align: str) -> tuple[Path, int, int]:
    """Текст блоком: по центру строк или по левому краю (x 150); середина блока — yc; белый, тонкая обводка, тень."""
    B.LAY.mkdir(parents=True, exist_ok=True)
    lines = pack(key, px, maxw)
    hid = hashlib.md5("\n".join(lines).encode()).hexdigest()[:8]
    png = B.LAY / f"C_{px}_{maxw}_{yc}_{align}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, a = B.R._load_font(px), B.adv(px)

    def draw(y0: int) -> Image.Image:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        y = y0
        for ln in lines:
            lw = B.A._line_width_mixed(ln, font, px, B.STROKE)
            x = 150 if align == "left" else int((W - lw) / 2)
            B.A._draw_line_mixed(img, d, x, y, ln, font, px, B.STROKE)
            y += a
        return img
    y0 = yc - block_h(key, px, maxw) // 2
    img = draw(y0)
    bb = img.getbbox()
    shift = round(yc - (bb[1] + bb[3]) / 2)
    if abs(shift) > 1:
        img = draw(y0 + shift)
    if bad := B.check_overlay(img):
        raise RuntimeError(f"текст вне безопасной зоны: {bad}")
    img = B.add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    tmp.replace(png)
    xy.write_text(f"{x0} {y0}")
    return png, x0, y0


# ---------------- кадры: без повторов между роликами ----------------
# Замер 25.12 (48 роликов): один и тот же кадр исходника в двух роликах при разнице зума < 0,05 — 7–17 % кадров «похожи»
# (≤ 40 бит из 256), при разнице ≥ 0,10 — 0 %. Поэтому каждый кадр исходника отдаётся ролику в одном «слоте»
# (уровень зума × сторона), а слоты не пересекаются. Лица 2589 — зум 1,0–1,12 по центру → у нас 1,18 / 1,27 / 1,35 у краёв.
# Замер кропов (25.12, dHash всего кадра): лица — разные стороны (L/R/C) расходятся всегда, одна сторона — при Δзум ≥ 0,08
# (кроме двух центров рядом); игра — расходятся все уровни 1,06–1,35 × стороны.
FACE_SLOTS = [(1.18, "L"), (1.18, "R"), (1.27, "L"), (1.27, "R"), (1.35, "L"), (1.35, "R"), (1.35, "C")]
SCR = ROOT / "downloads" / "calibri" / "src"
SCR_SLOTS = [(1.06, "C")] + [(z, side) for z in (1.16, 1.26, 1.35) for side in ("L", "C", "R")]
# только сцена банка: без заставок/загрузки/обучения и без тёмной панели улучшений посередине (текст поверх неё не читается)
# — output/_work/2616/scan_panel.py → screen_spans.json (52 куска, 744 с)
SCREEN = [tuple(x) for x in json.loads((WORK / "screen_spans.json").read_text())] if (WORK / "screen_spans.json").exists() else []


def crop_box(rng: random.Random, z: float, side: str, ytop: float, ymax: float) -> dict:
    w, h = int(W / z) // 2 * 2, min(H, -int(-(H / z) // 2) * 2)
    jit = rng.randint(0, 24)
    x0 = {"L": jit, "R": W - w - jit, "C": (W - w) // 2 + rng.randint(-20, 20)}[side]
    x0 = int(min(max(x0, 0), W - w)) // 2 * 2
    y0 = int(min(max(ytop + rng.uniform(0, ymax), 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(H / h, 4))


class Occ:
    """Занятость кадров исходников по слотам на весь план (один план на все процессы и обе машины — сид один)."""

    def __init__(self):
        self.face: dict = {}
        self.scr: dict = {}
        self.use: dict = {}
        self.ss: dict = {}          # (сцена/участок, слот, история) → сколько раз
        self.sc: dict = {}          # (сцена/участок, слот) → сколько раз

    def take(self, table: dict, key: str, n: int, nslot: int, f0: int, nf: int, slot: int) -> bool:
        a = table.setdefault(key, np.zeros((n, nslot), bool))
        if a[f0:f0 + nf, slot].any():
            return False
        a[f0:f0 + nf, slot] = True
        return True


def scene(c: str) -> str:
    """Окна _w0…_w9 одной записи (и gw/gwB с тем же IMG) — одна и та же сцена: соседние окна почти одинаковы по отпечатку."""
    import re
    m = re.search(r"IMG_(\d+)", c)
    return m.group(1) if m else c


def seg_face(rng: random.Random, nf: int, occ: Occ, story: int, like: dict | None = None) -> dict:
    """Лицо Влада на весь экран: свободные кадры в слоте; одна и та же сцена + слот + история — по возможности один раз
    (25.12: «похожие» пары в партии — соседние окна одной записи в одном кропе у одной и той же истории)."""
    cs = B.faces()
    if like:
        same = [c for c in cs if B.person(c) == like["who"] and scene(c) != scene(Path(like["path"]).name)]
        cs = same or cs
    best = None
    for c in cs:
        n = B.META[c]["n"]
        if n - 2 < nf:
            continue
        a = occ.face.setdefault(c, np.zeros((n, len(FACE_SLOTS)), bool))
        sc = scene(c)
        for si in range(len(FACE_SLOTS)):
            busy = np.concatenate([[0], np.cumsum(a[:n - 2, si])])
            free = np.nonzero(busy[nf:] - busy[:-nf] == 0)[0]
            if not len(free):
                continue
            cost = 10 * occ.ss.get((sc, si, story), 0) + occ.sc.get((sc, si), 0) + rng.random() * 0.8
            if best is None or cost < best[0]:
                edge = [f for f in free if f == 0 or f + nf == n - 2 or a[f - 1, si] or (f + nf < n and a[f + nf, si])]
                best = (cost, c, int(rng.choice(edge or list(free))), si)
    if best is None:                                               # всё занято — случайное окно (приёмка проверит)
        c = rng.choice(cs)
        n = B.META[c]["n"]
        best = (0, c, rng.randint(0, max(0, n - nf - 2)), rng.randrange(len(FACE_SLOTS)))
    _, c, f0, si = best
    occ.face.setdefault(c, np.zeros((B.META[c]["n"], len(FACE_SLOTS)), bool))[f0:f0 + nf, si] = True
    sc = scene(c)
    occ.ss[(sc, si, story)] = occ.ss.get((sc, si, story), 0) + 1
    occ.sc[(sc, si)] = occ.sc.get((sc, si), 0) + 1
    z, side = FACE_SLOTS[si]
    return dict(kind="face", path=str(B.POOL / c), f0=f0, nf=nf, who=B.person(c), slot=si,
                **crop_box(rng, z, side, 0, 0.03 * H))


def seg_screen(rng: random.Random, nf: int, occ: Occ, story: int, avoid: str = "") -> dict:
    """Запись экрана с игрой (1080×1920 60 к/с → 30): свободные кадры в слоте; участок 20 с + слот + история — по
    возможности один раз (сцена банка часто стоит на месте секундами). Зум ≥ 1,06 срезает строку состояния."""
    tot = sum(b - a for _, a, b in SCREEN)
    best = None
    for _ in range(120):
        r = rng.uniform(0, tot)
        for f, a, b in SCREEN:
            if r <= b - a:
                break
            r -= b - a
        if f == avoid or b - a < nf / FPS + 0.1:
            continue
        t0 = a + min(r, b - a - nf / FPS - 0.1)
        si = rng.randrange(len(SCR_SLOTS))
        k0 = int(t0 * FPS)
        arr = occ.scr.setdefault(f, np.zeros((int(900 * FPS), len(SCR_SLOTS)), bool))
        if arr[k0:k0 + nf, si].any():
            continue
        reg = (f, int(t0 // 20))
        cost = 10 * occ.ss.get((reg, si, story), 0) + occ.sc.get((reg, si), 0) + rng.random() * 0.8
        if best is None or cost < best[0]:
            best = (cost, f, t0, si, reg)
    if best is None:
        f, a, b = rng.choice([x for x in SCREEN if x[0] != avoid and x[2] - x[1] >= nf / FPS + 0.1])
        t0 = rng.uniform(a, b - nf / FPS - 0.1)
        best = (0, f, t0, rng.randrange(len(SCR_SLOTS)), (f, int(t0 // 20)))
    _, f, t0, si, reg = best
    occ.scr.setdefault(f, np.zeros((int(900 * FPS), len(SCR_SLOTS)), bool))[int(t0 * FPS):int(t0 * FPS) + nf, si] = True
    occ.ss[(reg, si, story)] = occ.ss.get((reg, si, story), 0) + 1
    occ.sc[(reg, si)] = occ.sc.get((reg, si), 0) + 1
    z, side = SCR_SLOTS[si]
    return dict(kind="screen", path=str(SCR / f), clip=f, t0=round(t0, 3), f0=0, nf=nf, slot=si,
                **crop_box(rng, z, side, 0.035 * H, 0.03 * H))


def variant(rng: random.Random, plat: str, n: int, k: int, scheme: str, occ: Occ) -> dict:
    key = vary(k, rng)
    px, maxw, yc = fit(rng, key)
    segs, face, br = [], None, None
    for kind, nf in SCHEMES[scheme]:
        if kind == "face":
            face = seg_face(rng, nf, occ, k)
            segs.append(face)
        elif kind == "face2":
            segs.append(seg_face(rng, nf, occ, k, like=face))
        elif kind == "broll":
            br = seg_screen(rng, nf, occ, k)
            segs.append(br)
        else:
            segs.append(seg_screen(rng, nf, occ, k, avoid=br["clip"]))
    assert all(s["z"] <= B.ZMAX + 1e-6 for s in segs), [s["z"] for s in segs]
    tr = P.TRACKS[rng.randrange(len(P.TRACKS))]
    return dict(plat=plat, n=n, k=k, key=key, text=B.PH[key], px=px, maxw=maxw, yc=yc,
                align="center", scheme=scheme, segs=segs, mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.12, -0.06), 3), track=tr,
                ss=round(rng.choice(P.good_starts(tr)) + rng.uniform(-0.3, 0.3), 2))


_PLAN: list = []


def plan_rows() -> tuple[list[dict], Occ]:
    if _PLAN:
        return _PLAN[0]
    occ, rows = Occ(), []
    for plat, cnt in PARTS:
        for i in range(cnt):
            rng = random.Random(f"{ID}-{plat}-{i}")
            k = (i + {"TT": 0, "YT": 3, "IG": 5}[plat]) % 7 + 1
            rows.append(variant(rng, plat, i, k, "DEFJ"[(i // 7 + len(plat)) % 4], occ))
    _PLAN.append((rows, occ))
    return rows, occ


def out_path(plat: str, i: int) -> Path:
    cnt = dict(PARTS)[plat]
    return ROOT / "output" / f"{ID}_idlebank_{plat}_{cnt}" / f"{ID}_idlebank_{plat.lower()}_{i + 1:04d}.mp4"


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    if v["key"] not in B.PH:                                       # вариант текста из плана (другой процесс/машина)
        B.PH[v["key"]] = v["text"]
        B.T[v["key"]] = " ".join(B.words(p) for s in B.sentences(v["key"]) for p in s)
    png, tx, ty = layer(v["key"], v["px"], v["maxw"], v["yc"], v["align"])
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        gi = G.gpu_input(Path(s["path"]), crop=crop, resize=(W, H) if crop else None, ss=s.get("t0"))
        ins += (["-hwaccel", "cuda", "-hwaccel_device", "gpu", *gi[:2], "-surfaces", "6", *gi[2:]] if SHARE else gi)
        mir = ",hflip" if v["mirror"] and s["kind"] == "face" else ""
        fc.append(f"[{i}:v]fps={FPS},trim=start_frame={s['f0']}:end_frame={s['f0'] + s['nf']},setpts=PTS-STARTPTS"
                  f"{mir},eq=brightness={v['bri'] - (0.10 if s['kind'] == 'screen' else 0):.3f},format=yuv420p,setsar=1[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    ins += ["-i", str(png)]
    fc.append(f"[bg][{n}:v]overlay={tx}:{ty}[v]")
    B.DUR = DUR
    fc.append(f"[{n + 1}:a]{B.afx()},{B.loud(v['track'], v['ss'])},aresample=44100[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *(["-init_hw_device", "cuda=gpu:0"] if SHARE else []), *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=300)
    got = B.nframes(str(tmp))
    if got != NF:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {NF}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


# ---------------- приёмка: ≤ 1 % схожести с каждым принятым роликом и со сданными 2589 ----------------
THR, MAXHIT = 40, 1             # кадр «похож» — ≤ 40 бит из 256 (как check_uniq_allframes); пара > 1 % = 2 кадра из 180


class Acc:
    """Банк отпечатков КАЖДОГО кадра: сданные 2589 + принятые ролики 2616 (acc/*.npy, общий для ПК и ноутбука, под замком).
    Таблица в видеопамяти заведена сразу на весь объём и дописывается на месте — под замком только сверка (миллисекунды)."""

    def __init__(self, acc: Path):
        import torch
        from core.uniq_fast import DEV
        self.torch, self.dev = torch, DEV
        self.dt = torch.half if DEV == "cuda" else torch.float32
        self.acc, self.seen, self.names, self.n = acc, set(), [], 0
        d = np.load(WORK / "bank_2589.npz", allow_pickle=True)["d"].item()
        cap = sum(len(h) for h, _ in d.values()) + 1300 * 190
        self.BH = torch.zeros((cap, 256), dtype=self.dt, device=DEV)
        self.BM = torch.zeros((cap, 256), dtype=self.dt, device=DEV)
        self.sh = torch.zeros(cap, dtype=self.dt, device=DEV)
        self.sm = torch.zeros(cap, dtype=self.dt, device=DEV)
        self.V = torch.full((cap,), -1, dtype=torch.long, device=DEV)
        for name, (h, m) in d.items():
            self._add(name, np.unpackbits(h, axis=1)[:, :256], np.unpackbits(m, axis=1)[:, :256])

    def _add(self, name, h, m):
        t, k = self.torch, len(h)
        a, b = self.n, self.n + k
        self.BH[a:b] = t.tensor(h, dtype=self.dt, device=self.dev)
        self.BM[a:b] = t.tensor(m, dtype=self.dt, device=self.dev)
        self.sh[a:b], self.sm[a:b] = self.BH[a:b].sum(1), self.BM[a:b].sum(1)
        self.V[a:b] = len(self.names)
        self.names.append(name)
        self.n = b

    def sync(self):
        for f in sorted(self.acc.glob("*.npy")):
            if f.name in self.seen:
                continue
            try:
                a = np.load(f)
            except Exception:  # noqa: BLE001 — пишется прямо сейчас
                continue
            self.seen.add(f.name)
            if f.stem in self.names:
                continue
            u = np.unpackbits(a, axis=1)
            self._add(f.stem, u[:, :256], u[:, 256:512])

    def worst(self, h: np.ndarray, m: np.ndarray, skip: str = "", start: int = 0) -> tuple[int, str]:
        """Наихудшая пара (кадры банка с позиции start): «похожие» кадры в обе стороны — кадры нового, у которых есть
        близкий кадр ролика v, плюс кадры v, близкие к новому. Совпадений мало → считаем по ненулевым парам."""
        t = self.torch
        q = t.tensor(h, dtype=self.dt, device=self.dev)
        qs = q.sum(1)
        rows, cols = [], []
        n = self.n
        for X, sx in ((self.BH, self.sh), (self.BM, self.sm)):
            for c in range(start, n, 131072):
                e = min(n, c + 131072)
                nz = t.nonzero(t.addmm(qs[:, None] + sx[None, c:e], q, X[c:e].T, alpha=-2) <= THR)
                if len(nz):
                    rows.append(nz[:, 0].cpu().numpy())
                    cols.append(nz[:, 1].cpu().numpy() + c)
        if not rows:
            return 0, ""
        r, c = np.concatenate(rows), np.concatenate(cols)
        v = self.V[t.tensor(c, device=self.dev)].cpu().numpy()
        cnt: dict = {}
        for vv, rr in set(zip(v.tolist(), r.tolist())):            # кадры нового у ролика v
            cnt[vv] = cnt.get(vv, 0) + 1
        for vv, cc in set(zip(v.tolist(), c.tolist())):            # кадры ролика v у нового
            cnt[vv] = cnt.get(vv, 0) + 1
        if skip in self.names:
            cnt.pop(self.names.index(skip), None)
        if not cnt:
            return 0, ""
        k = max(cnt, key=cnt.get)
        return cnt[k], self.names[k]

    def add(self, name: str, h: np.ndarray, m: np.ndarray):
        np.save(self.acc / f"{name}.npy", np.packbits(np.concatenate([h, m], 1).astype(np.uint8), axis=1))
        self.seen.add(f"{name}.npy")
        self._add(name, h, m)


@contextlib.contextmanager
def acc_lock(acc: Path, timeout: float = 120.0):
    """Замок общего банка (acc/.bank.lock, O_EXCL работает и по SMB) — как build_1739_fast._acc_lock."""
    lk = acc / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time():.0f}".encode())
            os.close(fd)
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lk.stat().st_mtime > 30:
                    lk.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.time() - t0 > timeout:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        lk.unlink(missing_ok=True)


def fhash(f: Path) -> tuple[np.ndarray, np.ndarray]:
    from core.uniq_fast import real_hash
    h, m = real_hash(f, (0, H))
    return np.asarray(h, np.uint8), np.asarray(m, np.uint8)


def build_one(v: dict, dest: Path, acc: Acc, occ: Occ, lock, tries: int = 3) -> tuple[int, str, int]:
    """Собрать, проверить (кадры + схожесть) и принять; похож → новый вариант на свободных кадрах; после tries — лучший."""
    from core.farm_node import local_dir
    best, rng = None, random.Random(time.time_ns())
    tdir = local_dir(WORK / "cand")
    tdir.mkdir(parents=True, exist_ok=True)
    for att in range(tries):
        cand = tdir / f"{dest.stem}.{att}.mp4"
        try:
            render(v, cand)
        except Exception as e:  # noqa: BLE001
            print("ошибка", dest.name, str(e)[-160:], flush=True)
            with lock:
                v = variant(rng, v["plat"], v["n"], v["k"], v["scheme"], occ)
            continue
        h, m = fhash(cand)
        with lock:
            acc.sync()
        hit, who = acc.worst(h, m, skip=dest.stem)                 # весь банк — вне замка
        with lock, acc_lock(acc.acc):
            n0 = acc.n
            acc.sync()                                             # принятые другими за это время — под замком
            if acc.n > n0:
                h2, w2 = acc.worst(h, m, skip=dest.stem, start=n0)
                if h2 > hit:
                    hit, who = h2, w2
            if hit <= MAXHIT or att == tries - 1 and (best is None or hit <= best[0]):
                acc.add(dest.stem, h, m)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(cand), str(dest))
                if best:
                    Path(best[2]).unlink(missing_ok=True)
                return hit, who, att
        if best is None or hit < best[0]:
            if best:
                Path(best[2]).unlink(missing_ok=True)
            best = (hit, who, str(cand), h, m)
        else:
            cand.unlink(missing_ok=True)
        with lock:
            v = variant(rng, v["plat"], v["n"], v["k"], v["scheme"], occ)
    if best is None:
        raise RuntimeError(f"{dest.name}: не собрался")
    with lock, acc_lock(acc.acc):                                   # все попытки «похожи» — берём наименее похожую
        acc.sync()
        acc.add(dest.stem, best[3], best[4])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(best[2], str(dest))
    return best[0], best[1], tries


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    old = list(out.glob("*.mp4"))
    if old:
        arch = out / "_old" / time.strftime("%m%d_%H%M")
        arch.mkdir(parents=True, exist_ok=True)
        for f in old + list(out.glob("plans.json")):
            f.replace(arch / f.name)
    accd = WORK / "acc_test"
    shutil.rmtree(accd, ignore_errors=True)
    accd.mkdir(parents=True)
    acc, (rows, occ), lock = Acc(accd), plan_rows(), threading.Lock()
    pick = [r for sc in "DEFJ" for r in [r for r in rows if r["plat"] == "TT" and r["scheme"] == sc][:2]]
    t0 = time.time()

    def one(v):
        dest = out / f"{ID}_t{v['n'] + 1}_{v['scheme']}_k{v['k']}.mp4"
        return dest, v, build_one(v, dest, acc, occ, lock)
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, pick))
    for d, v, (hit, who, att) in res:
        print(d.name, v["scheme"], [Path(s["path"]).stem[:16] for s in v["segs"]], f"похожих кадров {hit} ({who}), попыток {att + 1}",
              "|", B.T[v["key"]][:70], flush=True)
    (out / "plans.json").write_text(json.dumps([v for _, v, _ in res], ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows, occ = plan_rows()
    cl = Claims(WORK / "claims")
    accd = WORK / "acc"
    accd.mkdir(parents=True, exist_ok=True)
    acc, lock = Acc(accd), threading.Lock()
    prog = Progress(f"build_{ID}_ibt_walls.py")
    made, forced, t0 = [0], [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        try:
            hit, who, att = build_one(v, dest, acc, occ, lock)
        except Exception as e:  # noqa: BLE001
            print("брак", key, str(e)[-200:], flush=True)
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if hit > MAXHIT:
            forced[0] += 1
            print(f"  {dest.name}: лучший из {att} вариантов — {hit} похожих кадра с {who}", flush=True)
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин, вынужденно похожих {forced[0]}", flush=True)
        prog(f"POST-{ID} IBT текстволлы: сборка + проверка схожести", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, вынужденно похожих {forced[0]}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    B.PX = B.px_all(P.YLIM)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    rows, occ = plan_rows()
    fu = sum(a.sum() for a in occ.face.values())
    fc = sum(a.size for a in occ.face.values())
    print("лица: занято слотов-кадров", fu, "из", sum(B.META[c]["n"] for c in B.faces()) * len(FACE_SLOTS),
          "· игра: окон", sum(1 for r in rows for x in r["segs"] if x["kind"] == "screen"))
    print("вариантов текста:", len({r["key"] for r in rows}), "из", len(rows), "· схемы",
          {s: sum(r["scheme"] == s for r in rows) for s in SCHEMES})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
