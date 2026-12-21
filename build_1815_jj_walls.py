#!/usr/bin/env python3
"""1815 June's Journey Detective — текстволлы бабушки-детектива: 4 текста, 350 TT + 350 YT + 20 Instagram, 7 с.
Фон: B-roll (диван/чай/стол детектива) + геймплей из downloads/1815/pool.

  python build_1815_jj_walls.py --proxy     → создать прокси из broll/ + gameplay/
  python build_1815_jj_walls.py --test      → 4 теста (по одному на текст)
  python build_1815_jj_walls.py --batch --jobs 8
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
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 7.0
NF = int(round(DUR * FPS))                                # 210
NF_B = 90                                                 # 3 сек broll (лицо)
NF_G = 120                                                # 4 сек gameplay
SRC = ROOT / "downloads" / "1815" / "pool"
META_PATH = SRC / "meta.json"
WORK = ROOT / "output" / "_work" / "1815f"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = sorted(str(p) for p in NOCID.glob("*.mp3"))
COUNTS = {"TT": 350, "YT": 350, "IG": 20}
FOLDER = {"TT": "1815_jj_face2_TT_350", "YT": "1815_jj_face2_YT_350", "IG": "1815_jj_face2_INSTA_20"}
THR, LIM = 40, 2
ZMAX = 1.35
ID = "1815f"

_T = {
    1: (
        "i was filming my grandma because she looked so cute sitting on the couch with her tea."
        " she had a blanket, her reading glasses, and this really intense look on her face."
        " i was about thirty seconds in when she suddenly put up her hand and said stop."
        " i'm in the middle of an investigation. i said grandma it's june's journey, there's no investigation."
        " she said that's what you think. i have a list. she showed me a notebook. there were seventeen names."
    ),
    2: (
        "my grandma accidentally sent a message to our family group chat saying she finally figured out"
        " who was behind everything. my mom replied with five question marks. my uncle called immediately."
        " my grandma responded twenty minutes later saying sorry wrong chat, it was for her game."
        " then she sent a screenshot of the suspect wall she built in june's journey."
        " she has a whiteboard with photos and string. she is seventy-four years old."
    ),
    3: (
        "i found a notebook on my grandma's kitchen table with a bunch of names crossed out"
        " and the words DO NOT TRUST written in red pen across the top."
        " there were dates. there were circled words. there was a small drawing of a candlestick."
        " i called her in a panic and she answered very calmly and said oh that's just for june's journey."
        " i said grandma this looks like evidence. she said i know. i've been collecting it for three weeks."
    ),
    4: (
        "i told my grandma i couldn't visit because i had so much homework."
        " five minutes later she called me and asked why my location said i was at the mall."
        " i said grandma we don't share locations. she said we do now. i set it up yesterday."
        " she said she learned how from a detective in june's journey. i asked which detective."
        " she sent me a screenshot of june. i drove to her house and helped her find the missing document"
        " she'd been looking for since tuesday."
    ),
}
T = {k: " ".join(v.split()) for k, v in _T.items()}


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
    for px in range(60, 31, -1):
        if block_h(text, px, wrap) <= (Y1 - Y0) - 40:
            return px
    return 32


WRAPS = (800, 760, 720, 680, 640)


@functools.lru_cache(maxsize=None)
def layouts(k: int) -> tuple:
    out = []
    for wrap in WRAPS:
        p0 = px_max(T[k], wrap)
        for px in (p0, p0 - 2, p0 - 4):
            if px < 32:
                continue
            h = block_h(T[k], px, wrap)
            lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
            for f in (0.15, 0.5, 0.85):
                out.append((px, int(lo + (hi - lo) * f) if hi > lo else int((Y0 + Y1) / 2), wrap))
    return tuple(sorted(set(out)))


def _cells(x: np.ndarray) -> np.ndarray:
    ys = np.linspace(0, x.shape[0], 17).astype(int)
    xs = np.linspace(0, x.shape[1], 18).astype(int)
    return np.array([[x[ys[i]:ys[i + 1], xs[j]:xs[j + 1]].mean() for j in range(17)] for i in range(16)], np.float32)


def layer(k: int, px: int, cy: int, wrap: int = 800) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"t{k}_{px}_{cy}_w{wrap}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists() and png.with_suffix(".npz").exists():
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
    a = np.asarray(img, np.float32)
    al = a[..., 3] / 255.0
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(png, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    np.savez(png.with_suffix(".npz"), a=_cells(al), l=_cells(lum * al))
    return png, x0, y0


# ---------------- клипы ----------------
LW, LH = 108, 192


def _load_meta() -> dict:
    return json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}


_FACE_CLOSE_UP = {
    "broll_Video_Nov_17_2026,_4_33_39_PM.mp4",
    "broll_Video_Nov_17_2026,_4_34_02_PM.mp4",
    "broll_Video_Nov_17_2026,_4_34_34_PM.mp4",
    "broll_Video_Nov_17_2026,_4_34_44_PM.mp4",
    "broll_Video_Nov_17_2026,_5_29_01_PM.mp4",
}


def face_clips() -> list[str]:
    # Dropbox: A. Creator Shots / Face Close Up — крупный план лица (5 клипов)
    return sorted(c for c in _FACE_CLOSE_UP if (SRC / c).exists())


_A = lambda *t: [f"broll_Video_Nov_17_2026,_{x.replace(' ', '_')}_PM.mp4" for x in t]
_K = lambda *n: [f"broll_IMG_{x}_Kristie_Prince_Hale.mp4" for x in n]
# Dropbox A. Creator Shots (Arwen) + те же сцены у Kristie: человек в кадре со стороны, без «только телефон с игрой»
_SIDE = set(
    _A("4 39 33", "4 40 11", "4 48 35", "4 50 36", "4 51 20", "4 51 42", "5 21 22", "5 26 26", "5 28 03", "5 28 18",
       "5 46 05", "4 25 41", "4 26 00", "4 26 43", "5 51 35", "6 07 43", "6 08 17", "6 08 42", "4 21 25", "4 22 28")
    + ["broll_Video_Nov_17_2026,_4_26_00_PM_(1).mp4"]
    + _K(8329, 8331, 8332, 8334, 8337, 8338, 8342, 8343, 8344, 8345, 8350, 8169, 8171, 8352, 8355, 8356, 8357, 8358,
         *range(8157, 8169), 8192, 8193, 8194, 8195))


def side_clips() -> list[str]:
    return sorted(c for c in _SIDE if (SRC / c).exists())


def broll_clips() -> list[str]:
    return face_clips()  # для plan/fingerprint — только face close-up


def game_clips() -> list[str]:
    META = _load_meta()
    return sorted(c for c in META if c.startswith("gameplay") and (SRC / c).exists())


def clips() -> list[str]:
    return face_clips()


def load_clips(torch, dev):
    META = _load_meta()
    out = {}

    def one(c):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(SRC / c), "-vf",
                              f"scale={LW}:{LH}:flags=area,format=gray", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        return c, np.frombuffer(raw, np.uint8).reshape(-1, LH, LW)
    cs = broll_clips()
    with ThreadPoolExecutor(8) as ex:
        for c, a in ex.map(one, cs):
            out[c] = torch.from_numpy(a.copy()).to(dev).half()
    print(f"broll клипов: {len(out)}", flush=True)
    return out


def frame_idx(f0: int, n: int) -> list[int]:
    fw = list(range(f0, n))
    if len(fw) >= NF_B:
        return fw[:NF_B]
    seq = fw + fw[-2::-1] + fw[1:]
    return seq[:NF_B]


def pred_cells(torch, F, clip_t, v: dict, lay_npz: dict):
    s = W / LW
    x0, y0, w, h = (int(round(q / s)) for q in (v["x0"], v["y0"], v["w"], v["h"]))
    fr = clip_t[frame_idx(v["f0"], len(clip_t))][:, y0:y0 + h, x0:x0 + w].float()
    if v["mirror"]:
        fr = fr.flip(2)
    c = F.adaptive_avg_pool2d(fr[:, None], (16, 17))[:, 0]
    c = (c + 255 * v["bri"]).clamp(0, 255)
    a = torch.from_numpy(lay_npz["a"]).to(c.device)
    lum = torch.from_numpy(lay_npz["l"]).to(c.device)
    return c * (1 - a) + lum


class Bank:
    def __init__(self, torch, dev, cap=400000):
        self.torch, self.dev = torch, dev
        self.dt = torch.half if dev == "cuda" else torch.float32
        self.buf = torch.empty((cap, 256), dtype=self.dt, device=dev)
        self.owner = torch.empty((cap,), dtype=torch.int32, device=dev)
        self.loaded: set[str] = set()
        self.n = 0

    def add(self, b01, owner):
        k = len(b01)
        self.buf[self.n:self.n + k] = b01.to(self.dt) * 2 - 1
        self.owner[self.n:self.n + k] = owner
        self.n += k

    def worst_pair(self, b01, m01, thr: int) -> int:
        torch = self.torch
        if self.n == 0:
            return 0
        q = torch.cat([b01, m01]).to(self.dt) * 2 - 1
        n = len(b01)
        hits_c, hits_b = [], []
        for i in range(0, self.n, 65536):
            bb = self.buf[i:min(i + 65536, self.n)]
            mt = (q @ bb.T) >= 256 - 2 * thr
            mm = mt[:n] | mt[n:]
            if not bool(mm.any()):
                continue
            ow = self.owner[i:min(i + 65536, self.n)]
            rows, cols = mm.nonzero(as_tuple=True)
            hits_c.append(torch.stack([rows, ow[cols]], 1))
            hits_b.append(ow[mm.any(0).nonzero(as_tuple=True)[0]])
        if not hits_c:
            return 0
        hc = torch.unique(torch.cat(hits_c), dim=0)
        cnt_c = torch.bincount(hc[:, 1].long())
        cnt_b = torch.bincount(torch.cat(hits_b).long(), minlength=len(cnt_c))
        m = max(len(cnt_c), len(cnt_b))
        F = torch.nn.functional
        return int((F.pad(cnt_c, (0, m - len(cnt_c))) + F.pad(cnt_b, (0, m - len(cnt_b)))).max())


# ---------------- план ----------------
def rand_box(rng: random.Random) -> dict:
    z = rng.uniform(1.0, ZMAX)
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.10, 0.10) * W
    cy = H / 2 + rng.uniform(-0.07, 0.07) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def variant(rng, plat, n, k, c, lays) -> dict:
    px, cy, wrap = rng.choice(lays[k])
    META = _load_meta()
    nfr = META[c]["n"]
    f0 = rng.randint(0, max(0, min(12, nfr - NF_B - 1)))
    # второй клип — фото сбоку (IMG_)
    sc = side_clips()
    gc = rng.choice(sc)
    nfr_g = META[gc]["n"]
    f0g = rng.randint(0, max(0, nfr_g - NF_G - 5))
    v = dict(plat=plat, n=n, k=k, clip=c, px=px, cy=cy, wrap=wrap, f0=f0,
             gc=gc, f0g=f0g,
             mirror=rng.random() < 0.5,
             bri=round(rng.uniform(-0.15, -0.08), 3), track=rng.randrange(len(TRACKS)), **rand_box(rng))
    assert v["z"] <= ZMAX + 1e-6
    return v


def order_rows() -> list[tuple[str, int]]:
    order, cnt = [], {"TT": 0, "YT": 0, "IG": 0}
    total = sum(COUNTS.values())
    for i in range(total):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                               ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order


def plan_simple(seed: int = 1815, verbose: bool = True) -> list[dict]:
    """Простой план без uniqueness — равномерно раскидывает face_clips по слотам."""
    rng = random.Random(seed)
    lays = {k: layouts(k) for k in T}
    fc = face_clips()
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % 4 + 1
        c = fc[j % len(fc)]
        rows.append(variant(rng, plat, n, k, c, lays))
    if verbose:
        print(f"план: {len(rows)} роликов, face clips: {len(fc)}", flush=True)
    return rows


def plan(margin: int = 4, order=None, verbose: bool = True, seed: int = 1815, preload: bool = False) -> list[dict]:
    import torch
    import torch.nn.functional as F
    from core.farm_node import Progress
    dev = "cuda"
    rng = random.Random(seed)
    t0 = time.time()
    CL = load_clips(torch, dev)
    cs = list(CL.keys())
    bank = Bank(torch, dev)
    if preload:
        bank_sync(bank, WORK / "acc", torch)
    lays = {k: layouts(k) for k in T}
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda a: layer(*a), [(k, *L) for k in T for L in lays[k]]))
    if verbose:
        print(f"клипов: {len(CL)}, слоёв: {sum(len(v) for v in lays.values())}, {time.time() - t0:.0f} с", flush=True)
    use = {c: 0 for c in cs}
    order = order_rows() if order is None else order
    npz, rows, tries, fails = {}, [], 0, 0
    prog = Progress("build_1815_jj_walls.py --plan")
    for j, (plat, n) in enumerate(order):
        k = j % 4 + 1
        ok = False
        for att in range(400):
            c = min(cs, key=lambda x: use[x] + rng.random() * 3)
            v = variant(rng, plat, n, k, c, lays)
            key = (k, v["px"], v["cy"], v["wrap"])
            if key not in npz:
                png, _, _ = layer(*key)
                npz[key] = dict(np.load(png.with_suffix(".npz")))
            cells = pred_cells(torch, F, CL[c], v, npz[key])
            b = (cells[:, :, 1:] > cells[:, :, :-1]).reshape(len(cells), -1)
            fl = cells.flip(2)
            m = (fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(cells), -1)
            tries += 1
            if bank.worst_pair(b, m, THR + margin) <= LIM:
                bank.add(b, owner=j + 1)
                use[c] += 1
                rows.append(v)
                ok = True
                break
        fails += not ok
        prog("1815 JJ Detective: план", j + 1, len(order))
        if verbose and (j + 1) % 50 == 0:
            print(f"  план {j + 1}/{len(order)} попыток {tries} не нашлось {fails}", flush=True)
    prog.close()
    if verbose:
        print(f"план: {len(rows)} из {len(order)}, не нашлось {fails}, {time.time() - t0:.0f} с", flush=True)
    torch.cuda.empty_cache()
    return rows


# ---------------- сборка ----------------
def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"{ID}_jj_{plat.lower()}_{n + 1:03d}.mp4"


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout.strip() or "0")


@functools.lru_cache(maxsize=None)
def _grades() -> dict:
    return json.loads((WORK / "grade" / "grade.json").read_text(encoding="utf-8"))


def grade_vf(clip: str) -> str:
    # убрать серую дымку в тёнях, гамма к исходной яркости −3 %, насыщенность ≤1.3 (замер по клипу)
    p = _grades()[clip]
    return (f"colorlevels=rimin={p['lo']}:gimin={p['lo']}:bimin={p['lo']},"
            f"eq=gamma={p['g']}:saturation={p['sat']}")


def _lufs(x: np.ndarray, sr: int = 48000) -> float:
    """Интегральная громкость BS.1770-4 (K-фильтр 48 кГц, блоки 400 мс, пороги −70 LUFS и −10 LU)."""
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def _gain_db(mus: str, ss: float) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{DUR:.3f}", "-i", str(mus), "-ac", "2",
                          "-ar", "48000", "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2)
    return float(np.clip(-13.6 - _lufs(a), -30, 20))


def render(v: dict, dest: Path) -> None:
    png, tx, ty = layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(hash((v["plat"], v["n"], v["clip"])) & 0xFFFFFFFF)
    mus = TRACKS[v["track"]]
    ss = round(rng.uniform(2.0, max(2.0, tlen(mus) - DUR - 1.0)), 2)
    META = _load_meta()
    nfr_b, f0 = META[v["clip"]]["n"], v["f0"]
    nfr_g, f0g = META[v["gc"]]["n"], v["f0g"]
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None

    # broll сегмент (NF_B кадров = 3 сек)
    # 27.11: цвет/зеркало — ПОСЛЕ trim (раньше считались и на выброшенных кадрах — лишний процессор)
    head_b = f"[0:v]fps={FPS},setpts=PTS-STARTPTS"
    post_b = f"{',hflip' if v['mirror'] else ''},{grade_vf(v['clip'])}"
    if nfr_b - f0 >= NF_B:
        vf_b = head_b + f",trim=start_frame={f0}:end_frame={f0 + NF_B},setpts=PTS-STARTPTS{post_b}[sb];"
    else:
        vf_b = (head_b + f",trim=start_frame={f0},setpts=PTS-STARTPTS{post_b},split=3[fa][fb][fc_];"
                f"[fb]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[rv];"
                f"[fc_]trim=start_frame=1,setpts=PTS-STARTPTS[f2];"
                f"[fa][rv][f2]concat=n=3:v=1:a=0,tpad=stop_mode=clone:stop={NF_B},"
                f"trim=end_frame={NF_B},setpts=PTS-STARTPTS[sb];")

    # второй сегмент (NF_G кадров = 4 сек) — фото сбоку, тот же bri
    head_g = f"[1:v]fps={FPS},setpts=PTS-STARTPTS"
    post_g = f",{grade_vf(v['gc'])}"
    if nfr_g - f0g >= NF_G:
        vf_g = head_g + f",trim=start_frame={f0g}:end_frame={f0g + NF_G},setpts=PTS-STARTPTS{post_g}[sg];"
    else:
        vf_g = (head_g + f",trim=start_frame={f0g},setpts=PTS-STARTPTS{post_g},split=3[ga][gb][gc_];"
                f"[gb]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[grv];"
                f"[gc_]trim=start_frame=1,setpts=PTS-STARTPTS[gf2];"
                f"[ga][grv][gf2]concat=n=3:v=1:a=0,tpad=stop_mode=clone:stop={NF_G},"
                f"trim=end_frame={NF_G},setpts=PTS-STARTPTS[sg];")

    fc = (vf_b + vf_g +
          f"[sb][sg]concat=n=2:v=1:a=0[bg];"
          f"[bg][2:v]overlay={tx}:{ty}[v];"
          f"[3:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,"
          f"afade=t=out:st={DUR - 0.4:.3f}:d=0.4,volume={_gain_db(mus, ss):.2f}dB,alimiter=limit=0.84:level=0,"
          f"aresample=44100[a]")   # 27.11: громкость считаем заранее (loudnorm гонял 192 кГц — треть процессора)

    from core.gpu_slots import gpu_slot
    tmp = dest.with_name(dest.stem + ".part.mp4")
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        *G.gpu_input(SRC / v["clip"], crop=crop, resize=(W, H) if crop else None),
                        *G.gpu_input(SRC / v["gc"]),
                        "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus,
                        "-filter_complex", fc,
                        "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC,
                        "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


def real_cells(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf",
                          "scale=17:16:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    arr = np.frombuffer(raw, np.uint8).reshape(-1, 16, 17).astype(np.int16)
    return arr[:NF_B]  # uniqueness только по broll части


@contextmanager
def acc_lock(acc: Path, timeout: float = 60.0):
    lk = acc / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}".encode()); os.close(fd)
            break
        except (FileExistsError, PermissionError):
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


def test() -> int:
    import torch
    import torch.nn.functional as F
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    plats = ["TT", "YT", "TT", "YT"]
    rows = plan_simple(seed=int(time.time()), verbose=True)
    if not rows:
        print("нет плана — проверь pool", flush=True); return 1
    torch.cuda.empty_cache()
    time.sleep(2)
    CL = load_clips(torch, "cuda")

    def one(v):
        dest = out / f"1815_jj_t{v['k']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return v, dest
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, rows))
    for v, dest in res:
        rc = real_cells(dest)
        png, _, _ = layer(v["k"], v["px"], v["cy"], v["wrap"])
        pc = pred_cells(torch, F, CL[v["clip"]], v, dict(np.load(png.with_suffix(".npz")))).cpu().numpy()
        m = min(len(rc), len(pc))
        d = ((rc[:m, :, 1:] > rc[:m, :, :-1]) != (pc[:m, :, 1:] > pc[:m, :, :-1])).reshape(m, -1).sum(1)
        print(f"{dest.name}: {v['clip']} z{v['z']} кадров {len(rc)} прогноз±{d.mean():.1f} bad={len(G.bad_frames(dest))}", flush=True)
    return 0


def batch(jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    cl = Claims(WORK / "claims_g")
    prog = Progress("build_1815_jj_walls.py")
    made, rej = [0], [0]
    t0 = time.time()
    lays = {k: layouts(k) for k in T}

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        bc = broll_clips()
        for att in range(8):
            try:
                render(v, dest)
                nf = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                                     "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(dest)],
                                    capture_output=True, text=True).stdout.strip().strip(",")
                if nf != str(NF):
                    raise RuntimeError(f"кадров {nf}")
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-120:], flush=True)
                dest.unlink(missing_ok=True)
                v = variant(rng, v["plat"], v["n"], v["k"], rng.choice(bc), lays)
                continue
            break
        else:
            cl.drop(key)
            print("не принят за 8 вариантов", key, flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            el = (time.time() - t0) / 60
            print(f"  {made[0]} готово, {made[0] / max(el, 0.01):.1f}/мин, отказов {rej[0]}", flush=True)
        prog("1815 JJ Face: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин, отказов {rej[0]}", flush=True)
    return 0


# ---------------- прокси ----------------
def make_proxies() -> None:
    """Создать прокси 1080×1920 30fps h264 из broll/ и gameplay/ в pool/."""
    from core.gpu_ffmpeg import NVENC, CLEAN
    pool = SRC
    pool.mkdir(parents=True, exist_ok=True)
    meta: dict = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    total = 0
    for src_root, tag in [
        (ROOT / "downloads" / "1815" / "broll", "broll"),
        (ROOT / "downloads" / "1815" / "gameplay", "gameplay"),
    ]:
        seen = set()
        vids = []
        for p in sorted(src_root.rglob("*")):
            if p.suffix.lower() in (".mp4", ".mov") and p.resolve() not in seen:
                seen.add(p.resolve()); vids.append(p)
        for src in vids:
            name = f"{tag}_{src.stem[:40].replace(' ', '_')}.mp4"
            dst = pool / name
            if dst.exists() and name in meta:
                continue
            print(f"прокси: {src.name} → {name}", flush=True)
            r = subprocess.run([
                "ffmpeg", "-v", "error", "-y",
                "-i", str(src),
                "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p",
                "-r", str(FPS), *NVENC, "-b:a", "128k", *CLEAN, str(dst),
            ], capture_output=True, text=True)
            if r.returncode:
                print(f"  ОШИБКА: {r.stderr[-200:]}", flush=True)
                dst.unlink(missing_ok=True)
                continue
            # Count frames
            raw = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                  "-count_frames", "-show_entries", "stream=nb_read_frames",
                                  "-of", "csv=p=0", str(dst)], capture_output=True, text=True).stdout.strip()
            n = int(raw) if raw.isdigit() else NF
            meta[name] = {"n": n, "src": tag}
            META_PATH.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            total += 1
            print(f"  → {n} кадров", flush=True)
    print(f"готово прокси: {total} новых, всего в pool {len(meta)}", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", action="store_true", help="создать прокси из broll/ + gameplay/")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--margin", type=int, default=4)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.proxy:
        make_proxies()
        return 0
    if not META_PATH.exists():
        print("pool пуст — сначала --proxy", flush=True); return 1
    if a.test:
        return test()
    if a.plan:
        rows = plan(a.margin)
        (WORK / "plan.json").write_text(json.dumps(rows), encoding="utf-8")
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
