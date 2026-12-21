#!/usr/bin/env python3
"""1831 June's Journey — UGC-текстволлы: 6 историй (мама/парень/бабушка/девочки), 500 TT + 500 YT + 20 Instagram, 9.5 с. Без геймплея, только UGC (ТЗ 24.11).

Шаблон — build_1760_gains.py (план уникальности на видеокарте заранее, приёмка каждого файла по общему банку).
Фон: Instagram — только «наши от Влада» (пул 1760: хуки + девушки GW + Face reactions);
TT/YT — Влад + UGC ребят (Kristie / Arwen, кадры с лицом, окна 9.6 с). Тексты 3 и 8 («my boyfriend», «my ex … he») —
только девушки, остальные — все лица. Текст — белый + мягкая тень по центру, лицо закрывать можно (UGC-текстволлы).
Звук — треки самой игры Drops (SP/MP из игрового Dropbox), loudnorm −14.

  python build_1831_jj_walls.py --test          → 9 тестов (по одному на текст) в output/_work/1781/test
  python build_1831_jj_walls.py --plan          → план всех 1040 + ёмкость
  python build_1831_jj_walls.py --batch --jobs 8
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
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 9.5
NF = int(round(DUR * FPS))                                # 285
SRC = ROOT / "downloads" / "1781" / "pool"                 # тот же пул: Влад + UGC ребят (без экрана игры им не нужен геймплей)
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8")) if (SRC / "meta.json").exists() else {}
WORK = ROOT / "output" / "_work" / "1831"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = sorted(str(p) for p in NOCID.glob("*.mp3"))      # спокойные треки без Content ID (звук не задан ТЗ — уточнить)
FEMALE = {1, 2, 3, 4, 5, 6}                                   # все рассказчицы — девушки
COUNTS = {"TT": 500, "YT": 500, "IG": 20}
FOLDER = {"TT": "1831_junes_journey_TT_500", "YT": "1831_junes_journey_YT_500", "IG": "1831_junes_journey_INSTA_20"}
THR, LIM = 40, 2
ZMAX = 1.35

_T = {
    1: 'my mom texted me “please don’t call after 9, i have plans.” she’s been single for six years so obviously i called my sister. we spent two days trying to figure out who she was seeing. i went over on thursday and caught her in pajamas with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”',
    2: 'my boyfriend saw me zooming in on a screenshot and asked whose instagram i was on. i said “can you just tell me if that’s a key.” he took my phone, opened june’s journey and found it in about four seconds. then he handed it back and said “you always miss the stuff on the left.” sorry, how many nights have you been watching me play this?',
    3: 'my grandma came over to drop off a casserole and said she could only stay five minutes. an hour later we’re both leaning over my phone looking for a pair of scissors in june’s journey. i finally spot them and she goes “i saw those ages ago. you were having such a nice time looking.” anyway she left without her casserole dish so i think we’re doing this again next week.',
    4: 'i told the girls in the group chat i couldn’t come out friday because i had plans. one of them asked for his name. i said june. now they’re asking questions and i don’t know how to explain that june is my phone game and my plans are to find a missing umbrella and figure out where to put another flower bed on my island. i did buy snacks for the occasion though.',
    5: 'when i was little my mom played hidden object games on the family computer and i had to sit on the arm of her chair because there was only one good chair. last weekend i opened june’s journey on my phone while we were on the couch. within a minute she was leaning over going “bottom left, honey.” apparently i still can’t find anything with this woman in the room.',
    6: 'i let my mom play june’s journey on my phone while i packed up leftovers. when i asked for it back she said “one second, i’m in the middle of something.” twenty minutes later she walks into the kitchen, puts my phone in the bag with my lunch and goes “i found everything except the scissors. don’t look for them till i get back.” she was coming back on sunday.',
}
T = {k: " ".join(v.split()) for k, v in _T.items()}          # текст ТЗ дословно, переносы — по ширине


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
    """(кегль, центр блока по y, ширина переноса): 5 ширин × 3 кегля × 3 высоты."""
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


# ---------------- клипы на видеокарте ----------------
LW, LH = 108, 192                                        # 1/10 — только для прогноза клеток 16×17


def clips(src: str | None = None) -> list[str]:
    return sorted(c for c, m in META.items() if (SRC / c).exists() and (src is None or m["src"] == src))      # Instagram — только Влад (clips("vlad")), TT/YT — Влад + ребята


def load_clips(torch, dev):
    out = {}

    def one(c):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(SRC / c), "-vf",
                              f"scale={LW}:{LH}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return c, np.frombuffer(raw, np.uint8).reshape(-1, LH, LW)
    with ThreadPoolExecutor(8) as ex:
        for c, a in ex.map(one, clips()):
            out[c] = torch.from_numpy(a.copy()).to(dev).half()
    return out


def frame_idx(f0: int, n: int) -> list[int]:
    """Как в рендере: вперёд с f0; если клипа не хватает — назад и снова вперёд (без повторов на стыках)."""
    fw = list(range(f0, n))
    if len(fw) >= NF:
        return fw[:NF]
    seq = fw + fw[-2::-1] + fw[1:]
    return seq[:NF]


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


def pool_for(k: int, plat: str) -> list[str]:
    cs = clips("vlad") if plat == "IG" else clips()
    return [c for c in cs if META[c]["g"] == "f"] if k in FEMALE else cs


def variant(rng, plat, n, k, c, lays) -> dict:
    px, cy, wrap = rng.choice(lays[k])
    nfr = META[c]["n"]
    f0 = rng.randint(0, 3) if nfr - 3 >= NF else rng.randint(0, 12)
    v = dict(plat=plat, n=n, k=k, clip=c, px=px, cy=cy, wrap=wrap, f0=f0, mirror=rng.random() < 0.5,
             bri=round(rng.uniform(-0.09, -0.03), 3), track=rng.randrange(len(TRACKS)), **rand_box(rng))
    assert v["z"] <= ZMAX + 1e-6
    return v


def order_rows(limit: int | None = None) -> list[tuple[str, int]]:
    order, cnt = [], {"TT": 0, "YT": 0, "IG": 0}
    total = sum(COUNTS.values())
    for i in range(total):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else ("YT" if cnt["YT"] < COUNTS["YT"] else
                                                               ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        order.append((p, cnt[p]))
        cnt[p] += 1
    return order[:limit] if limit else order


def plan(margin: int, order=None, verbose: bool = True, seed: int = 1831, preload: bool = False) -> list[dict]:
    import torch
    import torch.nn.functional as F
    from core.farm_node import Progress
    dev = "cuda"
    rng = random.Random(seed)
    t0 = time.time()
    CL = load_clips(torch, dev)
    bank = Bank(torch, dev)
    if preload:
        bank_sync(bank, WORK / "acc", torch)
    if verbose:
        print(f"клипов в видеокарте: {len(CL)} ({time.time() - t0:.0f} с)", flush=True)
    use = {c: 0 for c in CL}
    order = order_rows() if order is None else order
    lays = {k: layouts(k) for k in T}
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda a: layer(*a), [(k, *L) for k in T for L in lays[k]]))
    npz, rows, tries, fails = {}, [], 0, 0
    prog = Progress("build_1831_jj_walls.py --plan")
    for j, (plat, n) in enumerate(order):
        k = j % 6 + 1
        pool = pool_for(k, plat)
        ok = False
        for att in range(400):
            c = min(pool, key=lambda x: use[x] + rng.random() * 3)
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
        prog("1831 JJ: план на видеокарте", j + 1, len(order))
        if verbose and (j + 1) % 50 == 0:
            print(f"  план {j + 1}/{len(order)} попыток {tries} не нашлось {fails} ({time.time() - t0:.0f} с)", flush=True)
    prog.close()
    if verbose:
        print(f"план: {len(rows)} из {len(order)}, не нашлось {fails}, попыток {tries}, {time.time() - t0:.0f} с", flush=True)
    torch.cuda.empty_cache()
    return rows


# ---------------- сборка ----------------
def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"1831_jj_{plat.lower()}_{n + 1:03d}_1.mp4"


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def render(v: dict, dest: Path) -> None:
    png, tx, ty = layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(hash((v["plat"], v["n"], v["clip"])) & 0xFFFFFFFF)
    mus = TRACKS[v["track"]]
    ss = round(rng.uniform(2.0, max(2.0, tlen(mus) - DUR - 1.0)), 2)
    nfr, f0 = META[v["clip"]]["n"], v["f0"]
    head = f"[0:v]fps={FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f}"
    if nfr - f0 >= NF:
        vf = head + f",trim=start_frame={f0}:end_frame={f0 + NF},setpts=PTS-STARTPTS[bg];"
    else:                                                 # короткий хук: вперёд → назад → вперёд
        vf = (head + f",trim=start_frame={f0},setpts=PTS-STARTPTS,split=3[f][r][g];[r]reverse,trim=start_frame=1,"
              f"setpts=PTS-STARTPTS[rv];[g]trim=start_frame=1,setpts=PTS-STARTPTS[f2];[f][rv][f2]concat=n=3:v=1:a=0,"
              f"trim=end_frame={NF},setpts=PTS-STARTPTS[bg];")
    fc = (vf + f"[bg][1:v]overlay={tx}:{ty}[v];[2:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,"
          f"afade=t=out:st={DUR - 0.4:.3f}:d=0.4,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    crop = (v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(SRC / v["clip"], crop=crop, resize=(W, H) if crop else None),
                    "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-filter_complex", fc,
                    "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC,
                    "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


def real_cells(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf",
                          "scale=17:16:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 16, 17).astype(np.int16)


def test() -> int:
    """6 тестов: по одному на текст, платформы вперемешку (IG — только Влад), + расхождение прогноз↔файл."""
    import torch
    import torch.nn.functional as F
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    plats = ["TT", "YT", "IG", "TT", "YT", "IG"]
    rows = plan(8, order=[(p, i) for i, p in enumerate(plats)], verbose=False, seed=int(time.time()))
    CL = load_clips(torch, "cuda")

    def one(v):
        dest = out / f"1831_jj_t{v['k']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return v, dest
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, rows))
    for v, dest in res:
        rc = real_cells(dest)
        png, _, _ = layer(v["k"], v["px"], v["cy"], v["wrap"])
        pc = pred_cells(torch, F, CL[v["clip"]], v, dict(np.load(png.with_suffix(".npz")))).cpu().numpy()
        m = min(len(rc), len(pc))
        d = ((rc[:m, :, 1:] > rc[:m, :, :-1]) != (pc[:m, :, 1:] > pc[:m, :, :-1])).reshape(m, -1).sum(1)
        print(f"{dest.name}: {v['clip']} z{v['z']} кадров {len(rc)} прогноз±{d.mean():.1f} бит "
              f"bad={len(G.bad_frames(dest))}", flush=True)
    return 0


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
    lock = threading.Lock()
    prog = Progress("build_1831_jj_walls.py")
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
        for att in range(8):
            try:
                render(v, dest)
                rc = real_cells(dest)
                if len(rc) != NF:
                    raise RuntimeError(f"кадров {len(rc)}")
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, v["clip"], str(e)[-120:], flush=True)
                dest.unlink(missing_ok=True)
                v = variant(rng, v["plat"], v["n"], v["k"], rng.choice(pool_for(v["k"], v["plat"])), lays)   # другой клип: плохой не повторяем
                continue
            b = torch.from_numpy((rc[:, :, 1:] > rc[:, :, :-1]).reshape(len(rc), -1)).to(dev)
            fl = rc[:, :, ::-1]
            m = torch.from_numpy((fl[:, :, 1:] > fl[:, :, :-1]).reshape(len(rc), -1).copy()).to(dev)
            with lock, acc_lock(acc):
                bank_sync(bank, acc, torch)
                if bank.worst_pair(b, m, THR) <= LIM:
                    np.save(acc / f"{dest.name}.npy", np.packbits(b.cpu().numpy().astype(np.uint8), axis=1))
                    bank_sync(bank, acc, torch)
                    break
            rej[0] += 1
            dest.unlink(missing_ok=True)
            v = variant(rng, v["plat"], v["n"], v["k"], rng.choice(pool_for(v["k"], v["plat"])), lays)
        else:
            cl.drop(key)
            print("не принят за 8 вариантов", key, flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин, отказов {rej[0]}", flush=True)
        prog("1831 JJ текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин, отказов {rej[0]}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--plan-missing", action="store_true")
    ap.add_argument("--margin", type=int, default=4)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.plan_missing:
        old = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
        have = {(r["plat"], r["n"]) for r in old}
        miss = [(p, n) for p, n in order_rows() if (p, n) not in have]
        print("недостающих строк:", len(miss), flush=True)
        new = plan(a.margin, order=miss, seed=int(time.time()) % 100000, preload=True) if miss else []
        (WORK / "plan.json").write_text(json.dumps(old + new), encoding="utf-8")
        print(f"добавлено {len(new)} из {len(miss)}; в плане {len(old) + len(new)}", flush=True)
        return 0
    if a.plan:
        rows = plan(a.margin)
        (WORK / "plan.json").write_text(json.dumps(rows), encoding="utf-8")
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
