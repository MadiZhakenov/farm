#!/usr/bin/env python3
"""1781 Drops — UGC-текстволлы: 9 историй «сделал игру из своей песни на Drops», 500 TT + 500 YT + 40 Instagram, 9.5 с.

Шаблон — build_1760_gains.py (план уникальности на видеокарте заранее, приёмка каждого файла по общему банку).
Фон: Instagram — только «наши от Влада» (пул 1760: хуки + девушки GW + Face reactions);
TT/YT — Влад + UGC ребят (Kristie / Arwen, кадры с лицом, окна 9.6 с). Тексты 3 и 8 («my boyfriend», «my ex … he») —
только девушки, остальные — все лица. Текст — белый + мягкая тень по центру, лицо закрывать можно (UGC-текстволлы).
Звук — треки самой игры Drops (SP/MP из игрового Dropbox), loudnorm −14.

  python build_1781_drops_walls.py --test          → 9 тестов (по одному на текст) в output/_work/1781/test
  python build_1781_drops_walls.py --plan          → план всех 1040 + ёмкость
  python build_1781_drops_walls.py --batch --jobs 8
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
SRC = ROOT / "downloads" / "1781" / "pool"
META = json.loads((SRC / "meta.json").read_text(encoding="utf-8")) if (SRC / "meta.json").exists() else {}
WORK = ROOT / "output" / "_work" / "1781"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
GAME = ROOT / "downloads" / "1831" / "game"
TRACKS = sorted(str(p) for p in list(GAME.glob("SinglePlayer/*.mp4")) + list(GAME.glob("MultiPlayer/*.mp4")))
FEMALE = {3, 8}
COUNTS = {"TT": 500, "YT": 500, "IG": 40}
FOLDER = {"TT": "1781_drops_TT_500", "YT": "1781_drops_YT_500", "IG": "1781_drops_INSTA_40"}
THR, LIM = 40, 2
ZMAX = 1.35

_T = {
    1: """my roommate knocked on my door
and asked if i could stop playing the same song.
i wasn’t playing anything.
turns out his girlfriend was in the living room
trying to beat the game i made out of my track on drops.
he went out there to ask her to turn it down.
five minutes later i heard him go
“give it here, you’re doing it wrong.”""",
    2: """i sent the group chat a game i made
out of my demo on drops
and asked if the chorus was too long.
four people opened it.
one asked if anyone had made it past the chorus.
another said we should be posting screen recordings
because people were clearly lying.
i sent the link for feedback on the song.
they sent back rules for a tournament.""",
    3: """my boyfriend asked me to take down a song about my ex.
he said it was weird to keep giving him attention.
a week later i turned a different song into a game on drops.
he played it, sent it to his ex,
then came home and told me she couldn’t beat it.
i asked why he sent it to her.
he said he wanted to see if she could beat his score.
apparently it’s only weird if your ex is in the lyrics.""",
    4: """my best friend texted me “stop sending your demos. nobody cares.”
then he deleted it and sent “wrong chat.”
i didn’t even ask which chat.
a month later i turned the same demo into a game on drops. he played it for an hour and texted me “when’s the next one?”
i wanted to be petty so bad.
i sent him the next one.""",
    5: """the worst part was that he thought he was texting someone else.
my best friend sent me “stop sending your demos. nobody cares.” then he deleted it and said “wrong chat.”
i spent a week wondering who the right chat was.
a month later i turned the same song into a game on drops. he played it until he beat my score and asked when i was making another one.
i had three more songs. i’d stopped sending them.""",
    6: """my mom remembers the birthday of a dog we had in 2009.
so when she forgot the day my first song came out, i took it a little personally. she texted me that morning to ask if i could pick up milk.
a week later my sister sent her the game i’d made out of the song on drops. my mom stayed up trying to beat her score.
i went home on sunday and she was humming it while she put the groceries away.""",
    7: """i said sorry so many times that someone asked what i’d done.
i’d released a song.
every post was “sorry to be annoying” or “last time i’ll post this i swear.” then a friend used it in a breakup edit and a stranger asked what song it was.
i started typing “sorry that’s mine.”
i deleted the reply, turned the song into a game on drops and posted the link with “beat my score.”
first time i’d shared it without apologizing.""",
    8: """the first time my ex said he was proud of me was on a day i cried in my car.
i’d just posted a video of myself dancing to the song i wrote about him. he sent it back to me and said “glad you’re finally having fun with it.”
i nearly deleted the song that afternoon. instead i made it into a game on drops and sent it to a friend.
she messaged me after midnight. “beat your score. also i’m still mad he did that to you.”""",
    9: """my coworker found my music account and played my promo video out loud at lunch. everyone laughed at the dance. then he asked what the song was called.
i realized i’d spent so long making the video look right that you could barely hear it.
i sent him the game i’d made with the track on drops.
the next day he asked why i hadn’t posted that song.
i had. he’d played it at lunch.""",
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
    return sorted(c for c, m in META.items() if (SRC / c).exists() and m["src"] != "crew" and (src is None or m["src"] == src))   # UGC ребят = June's Journey на экране → не для Drops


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


def plan(margin: int, order=None, verbose: bool = True, seed: int = 1781, preload: bool = False) -> list[dict]:
    import torch
    import torch.nn.functional as F
    from core.farm_node import Progress
    dev = "cuda"
    rng = random.Random(seed)
    t0 = time.time()
    CL = load_clips(torch, dev)
    bank = Bank(torch, dev)
    if preload:                                              # уже принятые ролики (реальные отпечатки) — в банк
        bank_sync(bank, WORK / "acc", torch)
    if verbose:
        print(f"клипов в видеокарте: {len(CL)} ({time.time() - t0:.0f} с)", flush=True)
    use = {c: 0 for c in CL}
    order = order_rows() if order is None else order
    lays = {k: layouts(k) for k in T}
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda a: layer(*a), [(k, *L) for k in T for L in lays[k]]))
    npz, rows, tries, fails = {}, [], 0, 0
    prog = Progress("build_1781_drops_walls.py --plan")
    for j, (plat, n) in enumerate(order):
        k = j % 9 + 1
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
        prog("1781 Drops: план на видеокарте", j + 1, len(order))
        if verbose and (j + 1) % 50 == 0:
            print(f"  план {j + 1}/{len(order)} попыток {tries} не нашлось {fails} ({time.time() - t0:.0f} с)", flush=True)
    prog.close()
    if verbose:
        print(f"план: {len(rows)} из {len(order)}, не нашлось {fails}, попыток {tries}, {time.time() - t0:.0f} с", flush=True)
    torch.cuda.empty_cache()
    return rows


# ---------------- сборка ----------------
def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / FOLDER[plat] / f"1781_drops_{plat.lower()}_{n + 1:03d}_1.mp4"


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
    """9 тестов: по одному на текст, платформы вперемешку (IG — только Влад), + расхождение прогноз↔файл."""
    import torch
    import torch.nn.functional as F
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    plats = ["TT", "YT", "IG", "TT", "YT", "IG", "TT", "YT", "IG"]
    rows = plan(8, order=[(p, i) for i, p in enumerate(plats)], verbose=False, seed=int(time.time()))
    CL = load_clips(torch, "cuda")

    def one(v):
        dest = out / f"1781_drops_t{v['k']}_{v['plat'].lower()}.mp4"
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
    prog = Progress("build_1781_drops_walls.py")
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
        prog("1781 Drops текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    if a.plan_missing:                                        # только недостающие строки, с учётом уже принятых
        old = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
        have = {(r["plat"], r["n"]) for r in old}
        miss = [(p, n) for p, n in order_rows() if (p, n) not in have]
        print("недостающих строк:", len(miss), flush=True)
        new = plan(a.margin, order=miss, seed=int(time.time()) % 100000, preload=True)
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
