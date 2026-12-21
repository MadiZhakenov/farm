#!/usr/bin/env python3
"""1760 GAINS — текстволлы (FinanceTok, girl money, soft flex, POV): 500 TT + 500 YT + 20 Instagram, 7 с.

Исходники — «наши видео от Влада» = те же 40 селфи-хуков, что в 1645 (4 креатора × 10, 4 с) → 7 с «туда-обратно».
Текст — крупная «история» по центру кадра (как реф @financewith.nadine), белый + мягкая тень, лицо закрывать можно
(юзер 23.11). Тексты про парня/бывшего/«girl» — только на девушках, нейтральные — на всех.
Звук: TT/Instagram — звук рефа @sbarrier_ («original sound — ary»), YT — Pixabay без Content ID (спокойные).

Уникальность — ЗАРАНЕЕ, на видеокарте (без проверок после):
  кадры каждого клипа в памяти видеокарты → прогноз отпечатков каждого кадра ролика (окно кадрирования × зум ×
  текст × кегль × высота блока) → вариант принимается, только если почти нет общих кадров со всеми принятыми И
  со всеми 1200 роликами 1645 (банк output/_work/1760/bank_1645.npz). Запас порога — по замеру прогноз↔файл.

  python build_1760_gains.py --calib 24      → 24 ролика + расхождение прогноз/файл (бит)
  python build_1760_gains.py --plan          → план всех 1020 + ёмкость
  python build_1760_gains.py --batch --jobs 8
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR, NF = 1080, 1920, 30, 7.0, 210
SRC = ROOT / "downloads" / "gains_1760" / "pool"         # 40 хуков + отрезки 4 с из UGC Влада (make_pool.py)
GENDER = json.loads((SRC / "gender.json").read_text(encoding="utf-8")) if (SRC / "gender.json").exists() else {}
WORK = ROOT / "output" / "_work" / "1760"
LAY = WORK / "layers"
X0, X1, Y0, Y1 = 140, 940, 210, 1530
TT_SOUND = ROOT / "downloads" / "gains_1760" / "music" / "ary_original.mp3"      # звук рефа @sbarrier_, 45 с
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = ["lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "house_538759.mp3", "house_614889.mp3",
             "warm_acoustic_232912.mp3"]
GIRLS = ("Taryn Hall", "ilianniaangel")
FEMALE = {3, 4, 7, 8, 9}                                 # бойфренд / бывший «he» / «she» / «girls» — только девушки
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "1760_gains_TT_500", "YT": "1760_gains_YT_500", "IG": "1760_gains_INSTA_20"}
THR, LIM = 40, 2                                         # «общий кадр» ≤ 40 бит; на пару ≤ 2 кадра (≈1 %)

T = {
    1: "if you're making $22 an hour working full time, that's $3,520 a month before taxes. $1,400 rent, $800 bills, "
       "$500 groceries and gas. and somehow you're supposed to save money, have a social life AND build a future??? 😭 "
       "it's 2026. no wonder everyone's trying to learn new skills and find ways to make their money work harder. "
       "i've been learning about trading on Gains because relying on one paycheck forever just doesn't sound like the "
       "dream anymore.",
    2: "im 22, i pay my bills on time, i have money in savings, no credit card debt, and i've been learning how to "
       "trade on Gains. meanwhile people my age are telling me i should be going out every weekend and enjoying my "
       "youth. babe i AM enjoying my youth 😭 i just also want my future self to have options.",
    3: "POV: she doesn't realize it yet... but she's about to enter her finance girl era, start tracking every dollar, "
       "finally understand what those trading charts mean, discover Gains Trade and become the girl who actually has "
       "a plan for her money instead of wondering where her entire paycheck went every month 😭📈",
    4: "my ex used to tell me i was terrible with money because i loved buying flowers and getting iced coffee. now i "
       "have a budget, a savings goal, a whole spreadsheet for my expenses and i've started learning about trading on "
       "Gains. he saw my laptop setup and asked who was teaching me finance. SIR???? you couldn't even remember when "
       "rent was due 😭",
    5: "nobody talks about how weird your early 20s are. one friend is getting married, another is traveling every "
       "month, someone just bought a car and you're sitting in your room at 11pm watching trading tutorials because "
       "you randomly decided you want to understand money. anyway that's how i ended up trading on Gains and now "
       "candlestick charts are somehow part of my personality 😭",
    6: "POV: you used to spend your entire paycheck within 3 days because \"money comes back\" and now you check your "
       "savings before buying anything, actually understand what an emergency fund is, have a little investing "
       "routine and spend your evenings learning to trade on Gains. character development nobody warned me about 😭🤍",
    7: "pov: you're 22 and somehow your favorite part of the morning is making iced coffee, opening Gains Trade and "
       "checking the charts before anyone even texts you back. you used to spend 2 hours scrolling through TikTok and "
       "now you're spending that time learning about trading, planning your setups and actually understanding what "
       "happens in the market. nobody warned me that my finance girl era would become my entire personality 😭",
    8: "my bf asked why i keep opening Gains Trade every morning like it's instagram. BABE 😭 i'm literally checking "
       "the markets, reviewing my trades and trying to stick to my trading plan. he said \"so you're basically a "
       "finance girl now?\" meanwhile this is the same man who asked me if the stock market closes when it rains. "
       "PLEASE.",
    9: "if you're making $22 an hour full time, that's $3,520 a month BEFORE taxes. now subtract rent, groceries, bills "
       "and everything else. and people still ask why girls in their 20s are looking for ways to become more "
       "financially independent??? i started learning about trading on Gains because i wanted to understand the "
       "markets instead of just watching finance guys talk about them on TikTok. i'm not saying trading is easy money. "
       "i'm saying learning a new skill feels better than doing absolutely nothing about my future.",
}


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def lines_of(text: str, px: int, wrap: int = 800) -> tuple:
    font = R._load_font(px)
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and A._line_width_mixed(c, font, px, 0) > wrap - 8:
            out.append(cur)
            cur = w
        else:
            cur = c
    if cur:
        out.append(cur)
    return tuple(out)


def block_h(text: str, px: int, wrap: int = 800) -> int:
    return len(lines_of(text, px, wrap)) * round(px * 1.2)


@functools.lru_cache(maxsize=None)
def px_max(text: str, wrap: int = 800) -> int:
    for px in range(64, 33, -1):
        if block_h(text, px, wrap) <= (Y1 - Y0) - 40:
            return px
    return 34


WRAPS = (800, 740, 680, 620, 560)


@functools.lru_cache(maxsize=None)
def layouts(k: int) -> tuple:
    """(кегль, центр блока по y, ширина переноса): 5 ширин × 3 кегля × 3 высоты — разные формы блока текста."""
    out = []
    for wrap in WRAPS:
        p0 = px_max(T[k], wrap)
        for px in (p0, p0 - 3, p0 - 6):
            if px < 34:
                continue
            h = block_h(T[k], px, wrap)
            lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
            for f in (0.15, 0.5, 0.85):
                out.append((px, int(lo + (hi - lo) * f) if hi > lo else int((Y0 + Y1) / 2), wrap))
    return tuple(sorted(set(out)))


def layer(k: int, px: int, cy: int, wrap: int = 800) -> tuple[Path, int, int]:
    """Белый текст + мягкая тень (как 1645); → (png, x, y) обрезанного слоя. Кэш на диске."""
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / (f"t{k}_{px}_{cy}.png" if wrap == 800 else f"t{k}_{px}_{cy}_w{wrap}.png")
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    font, adv = R._load_font(px), round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = lines_of(T[k], px, wrap)
    y = int(cy - len(lines) * adv / 2)
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, 0)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, 0)
        y += adv
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=6, opacity=0.6, offset=(0, 3), grow=2, pad=0)
    full = img
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    a = np.asarray(full, np.float32)
    al = a[..., 3] / 255.0
    lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2])
    # клетки 16×17 по всему кадру: средняя непрозрачность и средний вклад яркости слоя
    cell_a = al.reshape(16, H // 16, 17, -1).mean((1, 3)) if W % 17 == 0 else _cells(al)
    cell_l = _cells(lum * al)
    np.savez(png.with_suffix(".npz"), a=_cells(al), l=cell_l)
    return png, x0, y0


def _cells(x: np.ndarray) -> np.ndarray:
    """Площадное среднее по сетке 16 строк × 17 столбцов (как scale=17:16:flags=area)."""
    ys = np.linspace(0, x.shape[0], 17).astype(int)
    xs = np.linspace(0, x.shape[1], 18).astype(int)
    return np.array([[x[ys[i]:ys[i + 1], xs[j]:xs[j + 1]].mean() for j in range(17)] for i in range(16)], np.float32)


# ---------------- клипы на видеокарте ----------------
LW, LH = 216, 384                                        # кадры клипов в памяти видеокарты (1/5)


def clips() -> list[str]:
    return sorted(c for c in GENDER if (SRC / c).exists())


def load_clips(torch, dev):
    """Каждый клип — 120 серых кадров 216×384 в half на видеокарте (~0.8 ГБ на все 40)."""
    out = {}

    def one(c):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC / c), "-vf", f"fps={FPS},scale={LW}:{LH}:flags=area,format=gray",
                              "-frames:v", "120", "-f", "rawvideo", "-"], capture_output=True).stdout
        return c, np.frombuffer(raw, np.uint8).reshape(-1, LH, LW)
    with ThreadPoolExecutor(8) as ex:
        for c, a in ex.map(one, clips()):
            out[c] = torch.from_numpy(a.copy()).to(dev).half()
    return out


def frame_idx(s0: float, n: int = 120) -> list[int]:
    """Как в рендере: вперёд с s0 до конца, затем назад без повторного последнего кадра; первые 210."""
    f0 = int(round(s0 * FPS))
    fw = list(range(f0, n))
    return (fw + fw[-2::-1])[:NF]


def pred_cells(torch, F, clip_t, v: dict, lay_npz: dict):
    """Прогноз клеток 16×17 всех 210 кадров ролика: кадрирование → площадное среднее → яркость → слой текста."""
    x0, y0, w, h = (int(round(q / 5)) for q in (v["x0"], v["y0"], v["w"], v["h"]))
    fr = clip_t[frame_idx(v["s0"])][:, y0:y0 + h, x0:x0 + w].float()
    if v["mirror"]:
        fr = fr.flip(2)
    c = F.adaptive_avg_pool2d(fr[:, None], (16, 17))[:, 0]
    c = (c + 255 * v["bri"]).clamp(0, 255)
    a = torch.from_numpy(lay_npz["a"]).to(c.device)
    lum = torch.from_numpy(lay_npz["l"]).to(c.device)
    return c * (1 - a) + lum


def bits(c):
    return torch_flat(c[:, :, 1:] > c[:, :, :-1])


def torch_flat(b):
    return b.reshape(b.shape[0], -1)


class Bank:
    """Принятые кадры (±1, half, на видеокарте). near() = кадров кандидата рядом с банком + кадров банка рядом с
    кандидатом (как пара в check_uniq_allframes), с зеркалом."""

    def __init__(self, torch, dev, cap=900000):
        self.torch, self.dev = torch, dev
        self.dt = torch.half if dev == "cuda" else torch.float32
        self.buf = torch.empty((cap, 256), dtype=self.dt, device=dev)
        self.loaded: set[str] = set()
        self.owner = torch.empty((cap,), dtype=torch.int32, device=dev)
        self.n = 0

    def add(self, b01, owner):
        """owner — номер ролика (int) или по номеру на каждый кадр (тензор): пары считаются по роликам."""
        k = len(b01)
        self.buf[self.n:self.n + k] = b01.to(self.dt) * 2 - 1
        self.owner[self.n:self.n + k] = owner
        self.n += k

    def worst_pair(self, b01, m01, thr: int) -> int:
        """Максимум по принятым роликам: общих кадров с кандидатом (обе стороны, с зеркалом)."""
        torch = self.torch
        if self.n == 0:
            return 0
        q = torch.cat([b01, m01]).to(self.dt) * 2 - 1
        n = len(b01)
        best = torch.zeros(0, device=self.dev)
        hits_c, hits_b, own_b = [], [], []
        for i in range(0, self.n, 131072):
            bb = self.buf[i:min(i + 131072, self.n)]
            mt = (q @ bb.T) >= 256 - 2 * thr                  # [2n, chunk]
            mm = mt[:n] | mt[n:]
            if not bool(mm.any()):
                continue
            ow = self.owner[i:min(i + 131072, self.n)]
            rows, cols = mm.nonzero(as_tuple=True)
            hits_c.append(torch.stack([rows, ow[cols]], 1))
            colhit = mm.any(0).nonzero(as_tuple=True)[0]
            hits_b.append(ow[colhit])
        if not hits_c:
            return 0
        hc = torch.unique(torch.cat(hits_c), dim=0)          # (кадр кандидата, ролик) — уникальные пары
        cnt_c = torch.bincount(hc[:, 1].long())
        cnt_b = torch.bincount(torch.cat(hits_b).long(), minlength=len(cnt_c))
        m = max(len(cnt_c), len(cnt_b))
        tot = torch.nn.functional.pad(cnt_c, (0, m - len(cnt_c))) + torch.nn.functional.pad(cnt_b, (0, m - len(cnt_b)))
        return int(tot.max())


def old_owner(n: int, torch, dev):
    """Ролики 1645 — по 210 кадров подряд (1200 × 7 с) → номера 2 000 000 + i."""
    return (torch.arange(n, device=dev) // NF + 2_000_000).int()


# ---------------- план ----------------
def rand_box(rng: random.Random) -> dict:
    """Окно кадрирования: зум 1.0–1.55 от центра, сдвиг ≤ 12 % по x и ≤ 8 % по y (лицо остаётся в кадре)."""
    z = rng.uniform(1.0, 1.55)
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.12, 0.12) * W
    cy = H / 2 + rng.uniform(-0.08, 0.08) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def plan(margin: int, limit_rows: int | None = None, verbose: bool = True) -> list[dict]:
    import torch
    import torch.nn.functional as F
    dev = "cuda"
    rng = random.Random(1760)
    t0 = time.time()
    CL = load_clips(torch, dev)
    bank = Bank(torch, dev)
    old = np.load(WORK / "bank_1645.npz")
    oh = np.unpackbits(old["h"], axis=1)[:, :256]
    bank.add(torch.from_numpy(oh).to(dev), owner=old_owner(len(oh), torch, dev))   # пара — с каждым роликом 1645
    del oh
    if verbose:
        print(f"клипы в видеокарте + банк 1645 ({bank.n} кадров): {time.time() - t0:.0f} с", flush=True)
    girls = [c for c in CL if GENDER.get(c) == "f"]
    allc = list(CL)
    use = {c: 0 for c in allc}
    rows: list[dict] = []
    plats = (["TT"] * COUNTS["TT"] + ["YT"] * COUNTS["YT"] + ["IG"] * COUNTS["IG"])
    order = []
    cnt = {"TT": 0, "YT": 0, "IG": 0}
    for i in range(len(plats)):                               # TT/YT по очереди, Instagram — последними
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                                   ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    if limit_rows:
        order = order[:limit_rows]
    lays = {k: layouts(k) for k in T}
    with ThreadPoolExecutor(8) as ex:                       # все слои текста заранее (параллельно)
        list(ex.map(lambda a: layer(*a), [(k, *L) for k in T for L in lays[k]]))
    if verbose:
        print(f"слоёв текста: {sum(len(v) for v in lays.values())} ({time.time() - t0:.0f} с)", flush=True)
    npz = {}
    from core.farm_node import Progress
    prog = Progress("build_1760_gains.py --plan")
    tries_tot, fails = 0, 0
    for j, (plat, n) in enumerate(order):
        k = j % 9 + 1
        pool = girls if k in FEMALE else allc
        ok = False
        for att in range(400):
            c = min(pool, key=lambda x: (use[x] + rng.random() * 3))
            px, cy, wrap = rng.choice(lays[k])
            v = dict(plat=plat, n=n, k=k, clip=c, px=px, cy=cy, wrap=wrap, s0=round(rng.uniform(0.0, 0.4), 3),
                     mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.09, -0.03), 3), **rand_box(rng))
            key = (k, px, cy, wrap)
            if key not in npz:
                png, _, _ = layer(k, px, cy, wrap)
                npz[key] = dict(np.load(png.with_suffix(".npz")))
            cells = pred_cells(torch, F, CL[c], v, npz[key])
            b = cells[:, :, 1:] > cells[:, :, :-1]
            fl = cells.flip(2)
            m = fl[:, :, 1:] > fl[:, :, :-1]
            b, m = b.reshape(NF, -1), m.reshape(NF, -1)
            tries_tot += 1
            if bank.worst_pair(b, m, THR + margin) <= LIM:
                bank.add(b, owner=j + 1)
                use[c] += 1
                rows.append(v)
                ok = True
                break
        if not ok:
            fails += 1
            if verbose:
                print(f"  {plat}_{n}: текст {k} — не нашёл вариант за 400 попыток", flush=True)
        prog("1760 GAINS: план на видеокарте (уникальность заранее)", j + 1, len(order))
        if verbose and (j + 1) % 20 == 0:
            print(f"  план {j + 1}/{len(order)}  попыток {tries_tot}  ({time.time() - t0:.0f} с)", flush=True)
    if verbose:
        print(f"план: {len(rows)} из {len(order)}, не нашлось {fails}, попыток {tries_tot}, {time.time() - t0:.0f} с",
              flush=True)
    prog.close()
    torch.cuda.empty_cache()
    return rows


# ---------------- сборка ----------------
def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"1760_gains_{plat.lower()}_{n + 1:03d}_1.mp4"


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def render(v: dict, dest: Path) -> None:
    png, tx, ty = layer(v["k"], v["px"], v["cy"], v.get("wrap", 800))
    rng = random.Random(hash((v["plat"], v["n"])) & 0xFFFFFFFF)
    if v["plat"] == "YT":
        mus = NOCID / YT_TRACKS[v["n"] % len(YT_TRACKS)]
    else:
        mus = TT_SOUND
    ss = round(rng.uniform(0.0, max(0.0, tlen(str(mus)) - DUR - 0.5)), 2)
    f0 = v["s0"]
    vf = f"[0:v]fps={FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    vf += (f",trim=start={f0:.3f}:end=4.0,setpts=PTS-STARTPTS,split[f][r];[r]reverse,trim=start_frame=1,"
           f"setpts=PTS-STARTPTS[rv];[f][rv]concat=n=2:v=1:a=0[bg];[bg][1:v]overlay={tx}:{ty}[v]")
    fc = (vf + f";[2:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.35:.3f}:d=0.35,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(SRC / v["clip"], crop=crop, resize=(W, H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.3f}", "-i", str(mus), "-filter_complex", fc,
                    "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC,
                    "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


def real_cells(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=17:16:flags=area,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 16, 17).astype(np.int16)


def calib(n: int, margin: int) -> int:
    """n роликов по плану → расхождение прогноза и готового файла (бит на кадр)."""
    import torch
    import torch.nn.functional as F
    rows = plan(margin, limit_rows=n, verbose=False)
    out = WORK / "calib"
    out.mkdir(parents=True, exist_ok=True)
    CL = load_clips(torch, "cuda")
    diffs = []
    for v in rows:
        dest = out / f"c_{v['plat']}_{v['n']:03d}_t{v['k']}.mp4"
        render(v, dest)
        rc = real_cells(dest)
        png, _, _ = layer(v["k"], v["px"], v["cy"], v.get("wrap", 800))
        pc = pred_cells(torch, F, CL[v["clip"]], v, dict(np.load(png.with_suffix(".npz")))).cpu().numpy()
        m = min(len(rc), len(pc))
        rb = (rc[:m, :, 1:] > rc[:m, :, :-1]).reshape(m, -1)
        pb = (pc[:m, :, 1:] > pc[:m, :, :-1]).reshape(m, -1)
        d = (rb != pb).sum(1)
        diffs.append(d)
        print(f"  {dest.name}: кадров {len(rc)}, расхождение бит: сред {d.mean():.1f}, p95 {np.percentile(d, 95):.0f}, "
              f"макс {d.max()}  bad={len(G.bad_frames(dest))}", flush=True)
    a = np.concatenate(diffs)
    print(f"ИТОГО расхождение прогноз↔файл: сред {a.mean():.1f}, p95 {np.percentile(a, 95):.0f}, p99 "
          f"{np.percentile(a, 99):.0f} бит", flush=True)
    return 0



# ---------------- партия: приёмка каждого ролика сразу по готовому файлу ----------------
from contextlib import contextmanager  # noqa: E402


@contextmanager
def acc_lock(acc: Path, timeout: float = 60.0):
    lk = acc / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}".encode()); os.close(fd)
            break
        except (FileExistsError, PermissionError):     # Windows: замок удаляется другим процессом
            try:
                if time.time() - lk.stat().st_mtime > 30:
                    lk.unlink(missing_ok=True); continue
            except OSError:
                pass
            if time.time() - t0 > timeout:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        lk.unlink(missing_ok=True)


def bank_sync(bank, acc: Path, torch) -> None:
    for f in sorted(acc.glob("*.npy")):
        key = f"{f.name}@{f.stat().st_mtime_ns}"
        if key in bank.loaded:
            continue
        try:
            arr = np.unpackbits(np.load(f), axis=1)[:, :256]
        except (OSError, ValueError):
            continue
        bank.add(torch.from_numpy(arr).to(bank.dev), owner=1 + len(bank.loaded))
        bank.loaded.add(key)


def batch(jobs: int, reverse: bool) -> int:
    import threading
    import torch
    from core.farm_node import Claims, Progress
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    rows = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    cl = Claims(WORK / "claims")
    acc = WORK / "acc"
    acc.mkdir(parents=True, exist_ok=True)
    bank = Bank(torch, dev)
    old = np.load(WORK / "bank_1645.npz")
    oh = np.unpackbits(old["h"], axis=1)[:, :256]
    bank.add(torch.from_numpy(oh).to(dev), owner=old_owner(len(oh), torch, dev))
    lock = threading.Lock()
    prog = Progress("build_1760_gains.py")
    made, rej = [0], [0]
    t0 = time.time()
    girls = [c for c in clips() if GENDER.get(c) == "f"]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for att in range(8):
            try:
                render(v, dest)
                rc = real_cells(dest)
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                dest.unlink(missing_ok=True)
                continue
            b = torch.from_numpy((rc[:, :, 1:] > rc[:, :, :-1]).reshape(len(rc), -1)).to(dev)
            fl = rc[:, :, ::-1]
            m = torch.from_numpy((fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(rc), -1).copy()).to(dev)
            with lock, acc_lock(acc):
                bank_sync(bank, acc, torch)
                w = bank.worst_pair(b, m, THR)
                if w <= LIM:
                    bank.add(b, owner=10 ** 6 + made[0])
                    np.save(acc / f"{dest.name}.npy", np.packbits(b.cpu().numpy().astype(np.uint8), axis=1))
                    bank.loaded.add(f"{dest.name}.npy@{(acc / f'{dest.name}.npy').stat().st_mtime_ns}")
                    break
            rej[0] += 1
            dest.unlink(missing_ok=True)
            pool = girls if v["k"] in FEMALE else clips()        # новый вариант той же строки (тот же текст)
            px, cy, wrap = rng.choice(layouts(v["k"]))
            v = dict(v, clip=rng.choice(pool), px=px, cy=cy, wrap=wrap, s0=round(rng.uniform(0, 0.4), 3),
                     mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.09, -0.03), 3), **rand_box(rng))
        else:
            cl.drop(key)
            print("не принят за 8 вариантов", key, flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин, отказов {rej[0]}", flush=True)
        prog("1760 GAINS: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, отказов {rej[0]}", flush=True)
    return 0

def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib", type=int, default=0)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--margin", type=int, default=8)
    ap.add_argument("--plan-out", default="plan.json")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.calib:
        return calib(a.calib, a.margin)
    if a.plan:
        rows = plan(a.margin)
        (WORK / a.plan_out).write_text(json.dumps(rows), encoding="utf-8")
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
