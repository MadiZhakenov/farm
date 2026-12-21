#!/usr/bin/env python3
"""1815 June's Journey — чеклист вечера: 3 сек лицо (broll) + 4 сек игра (gameplay), 350 TT + 350 YT + 20 IG, 7 с.

  python build_1815_jj_checklist.py --test      → 4 теста
  python build_1815_jj_checklist.py --plan
  python build_1815_jj_checklist.py --batch --jobs 8
"""
from __future__ import annotations

import argparse
import json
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
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 7.0
NF = 210          # 7 сек
NF_B = 90         # 3 сек broll (лицо)
NF_G = 120        # 4 сек gameplay (игра)
SRC = ROOT / "downloads" / "1815" / "pool"
META_PATH = SRC / "meta.json"
WORK = ROOT / "output" / "_work" / "1815c"
LAY = WORK / "layers"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = sorted(str(p) for p in NOCID.glob("*.mp3"))
COUNTS = {"TT": 350, "YT": 350, "IG": 20}
FOLDER = {
    "TT": "1815_jj_checklist_TT_350",
    "YT": "1815_jj_checklist_YT_350",
    "IG": "1815_jj_checklist_INSTA_20",
}
THR, LIM = 40, 2
ID = "1815c"
EMOJI_CHECK = ROOT / "assets" / "emoji_apple_64" / "2705.png"

# 4 варианта чеклиста (последний пункт — игра)
CHECKLISTS = {
    1: ["made tea", "found the blanket", "turned off notifications", "june's journey ♥"],
    2: ["cozy spot on the couch", "tea is steeping", "no calls, no texts", "june's journey ♥"],
    3: ["blanket", "chamomile tea", "phone on silent", "june's journey ♥"],
    4: ["window seat", "warm tea", "absolutely nothing to do", "june's journey ♥"],
}


# ---------------- PIL слой ----------------
def _make_layer(checklist_id: int, cx: int, cy: int) -> Path:
    LAY.mkdir(parents=True, exist_ok=True)
    key = f"cl{checklist_id}_cx{cx}_cy{cy}"
    p = LAY / f"{key}.png"
    if p.exists():
        return p

    items = CHECKLISTS[checklist_id]
    emoji = Image.open(EMOJI_CHECK).convert("RGBA").resize((60, 60), Image.LANCZOS)
    from PIL import ImageFont
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", cx)
        font_last = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", cx + 4)
    except Exception:
        font = ImageFont.load_default()
        font_last = font

    line_h = cx + 20
    pad = 24
    total_h = len(items) * line_h + pad * 2
    total_w = 860

    # фон
    bg = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle([0, 0, total_w - 1, total_h - 1], radius=20, fill=(0, 0, 0, 120))

    for i, item in enumerate(items):
        y = pad + i * line_h
        is_last = (i == len(items) - 1)
        f = font_last if is_last else font
        col = (255, 215, 0, 255) if is_last else (255, 255, 255, 255)
        # ✅ emoji
        bg.paste(emoji, (pad, y + (line_h - 60) // 2), emoji)
        # тень текста
        draw.text((pad + 70 + 2, y + 2), item, font=f, fill=(0, 0, 0, 180))
        draw.text((pad + 70, y), item, font=f, fill=col)

    # позиция на кадре
    x = (W - total_w) // 2 + cx
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    paste_y = max(210, min(cy - total_h // 2, 1530 - total_h))
    out.paste(bg, (max(140, x - total_w // 2), paste_y))
    out.save(str(p))
    return p


# ---------------- метаданные пула ----------------
def _meta() -> dict:
    return json.loads(META_PATH.read_text(encoding="utf-8"))


def _broll_clips() -> list[str]:
    m = _meta()
    return [k for k in m if k.startswith("broll")]


def _game_clips() -> list[str]:
    m = _meta()
    return [k for k in m if k.startswith("gameplay")]


# ---------------- вариант ----------------
def variant(rng: random.Random, plat: str, n: int, checklist_id: int) -> dict:
    m = _meta()
    bc = rng.choice(_broll_clips())
    gc = rng.choice(_game_clips())
    # стартовые кадры
    nfr_b = m[bc]["n"]
    f0_b = rng.randint(0, max(0, nfr_b - NF_B - 5))
    nfr_g = m[gc]["n"]
    f0_g = rng.randint(0, max(0, nfr_g - NF_G - 5))
    # зум ≤ 1.35
    z = round(rng.uniform(1.0, 1.35), 3)
    cx = rng.choice([46, 50, 54])
    cy = rng.randint(650, 900)
    track = rng.choice(TRACKS)
    return dict(plat=plat, n=n, cid=checklist_id,
                bc=bc, f0b=f0_b, gc=gc, f0g=f0_g,
                z=z, cx=cx, cy=cy, track=track,
                mirror=rng.random() < 0.5, bri=round(rng.uniform(-0.05, 0.1), 3))


# ---------------- рендер ----------------
def render(v: dict, dest: Path) -> None:
    from core.gpu_slots import gpu_slot
    png = _make_layer(v["cid"], v["cx"], v["cy"])
    m = _meta()
    bc, gc = v["bc"], v["gc"]
    f0b, f0g = v["f0b"], v["f0g"]
    nfr_b = m[bc]["n"]
    nfr_g = m[gc]["n"]
    ss_mus = round(random.uniform(2.0, max(2.0, _tlen(v["track"]) - DUR - 1.0)), 2)
    tmp = dest.with_name(dest.stem + ".part.mp4")

    # зум → crop параметры
    if v["z"] > 1.001:
        cw = int(W / v["z"]) & ~1
        ch = int(H / v["z"]) & ~1
        cx_ = (W - cw) // 2 & ~1
        cy_ = (H - ch) // 2 & ~1
        crop_b = (cx_, cy_, cw, ch)
        crop_g = (cx_, cy_, cw, ch)
    else:
        crop_b = crop_g = None

    def seg_filter(inp: int, f0: int, nfr: int, nf: int, label: str, mirror: bool, bri: float) -> str:
        hf = ",hflip" if mirror else ""
        eq = f",eq=brightness={bri:.3f}" if abs(bri) > 0.001 else ""
        head = f"[{inp}:v]fps={FPS},setpts=PTS-STARTPTS{hf}{eq}"
        if nfr - f0 >= nf:
            return head + f",trim=start_frame={f0}:end_frame={f0 + nf},setpts=PTS-STARTPTS[{label}]"
        else:
            return (head + f",trim=start_frame={f0},setpts=PTS-STARTPTS,split=3[fa][fb][fc];"
                    f"[fb]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[rv];"
                    f"[fc]trim=start_frame=1,setpts=PTS-STARTPTS[f2];"
                    f"[fa][rv][f2]concat=n=3:v=1:a=0,tpad=stop_mode=clone:stop={nf},"
                    f"trim=end_frame={nf},setpts=PTS-STARTPTS[{label}]")

    fc_parts = [
        seg_filter(0, f0b, nfr_b, NF_B, "sb", v["mirror"], v["bri"]),
        seg_filter(1, f0g, nfr_g, NF_G, "sg", False, 0.0),
        f"[sb][sg]concat=n=2:v=1:a=0[bg]",
        f"[2:v]format=rgba[plt];[bg][plt]overlay={(W - 860) // 2}:{max(210, v['cy'] - 200)}"
        f",format=yuv420p[v]",
    ]
    fc = ";".join(fc_parts)

    ins = [*G.gpu_input(SRC / bc, crop=crop_b, resize=(W, H) if crop_b else None),
           *G.gpu_input(SRC / gc, crop=crop_g, resize=(W, H) if crop_g else None),
           "-i", str(png),
           "-ss", str(ss_mus), "-i", v["track"]]

    cmd = ["ffmpeg", "-v", "error", "-y",
           *ins,
           "-filter_complex", fc,
           "-map", "[v]",
           "-an", "-t", f"{NF_B / FPS:.3f}",  # заглушим аудио — добавим отдельно
           ]
    # Аудио делаем через простое trim музыки
    fc_a = (f"[3:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:d=0.1,afade=t=out:st={DUR - 0.5:.3f}:d=0.5,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    fc_full = fc + ";" + fc_a
    cmd2 = ["ffmpeg", "-v", "error", "-y",
            *ins,
            "-filter_complex", fc_full,
            "-map", "[v]", "-map", "[a]",
            "-t", f"{DUR:.3f}", "-r", str(FPS),
            *G.NVENC,
            "-c:a", "aac", "-b:a", "160k",
            *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd2, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-400:])
    tmp.replace(dest)


def _tlen(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 60.0


# ---------------- fingerprint ----------------
def real_cells(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path),
                          "-vf", "scale=17:16:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (17 * 16)
    return np.frombuffer(raw[:n * 17 * 16], np.uint8).reshape(n, 16, 17) if n else np.empty((0, 16, 17), np.uint8)


# ---------------- claim / bank ----------------
@contextmanager
def acc_lock(acc: Path, timeout: float = 60.0):
    lk = acc / ".bank.lock"
    t0 = time.time()
    while True:
        try:
            fd = open(lk, "x")
            fd.close()
            break
        except FileExistsError:
            if time.time() - t0 > timeout:
                lk.unlink(missing_ok=True)
            time.sleep(0.05)
    try:
        yield
    finally:
        lk.unlink(missing_ok=True)


class Bank:
    def __init__(self, torch, dev):
        self.t = torch; self.dev = dev
        self.hashes: list = []; self.owners: list = []

    def add(self, b01, owner):
        self.hashes.append(self.t.from_numpy(b01).to(self.dev))
        self.owners.append(owner)

    def worst_pair(self, b01, m01, thr: int) -> int:
        if not self.hashes:
            return thr + 1
        bank = self.t.cat(self.hashes)
        d = (bank ^ b01).sum(1)
        dm = (bank ^ m01).sum(1)
        return int(self.t.minimum(d, dm).min().item())


def bank_sync(bank: Bank, acc: Path, torch) -> None:
    for f in acc.glob("*.npy"):
        owner = f.stem
        if owner not in bank.owners:
            try:
                bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], owner)
            except Exception:
                pass


# ---------------- план ----------------
def order_rows() -> list[tuple[str, int]]:
    total = sum(COUNTS.values())
    cnt = {p: 0 for p in COUNTS}
    rows = []
    for i in range(total):
        p = "TT" if i % 2 == 0 and cnt["TT"] < COUNTS["TT"] else \
            ("YT" if cnt["YT"] < COUNTS["YT"] else ("TT" if cnt["TT"] < COUNTS["TT"] else "IG"))
        cnt[p] += 1
        rows.append((p, cnt[p]))
    return rows


def plan(seed: int = 1815, verbose: bool = True) -> list[dict]:
    rng = random.Random(seed)
    rows = []
    checklists = list(CHECKLISTS.keys())
    for plat, n in order_rows():
        cid = checklists[(n - 1) % len(checklists)]
        v = variant(rng, plat, n, cid)
        rows.append(v)
    if verbose:
        print(f"план: {len(rows)} из {sum(COUNTS.values())}", flush=True)
    return rows


def out_path(plat: str, n: int) -> Path:
    folder = ROOT / "output" / FOLDER[plat]
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"1815_jj_cl_{plat.lower()}_{n:03d}_{ID}.mp4"


# ---------------- тест ----------------
def test() -> int:
    rng = random.Random(42)
    tdir = WORK / "test_cl"
    tdir.mkdir(parents=True, exist_ok=True)
    for cid in CHECKLISTS:
        plat = "TT" if cid % 2 == 1 else "YT"
        v = variant(rng, plat, cid, cid)
        dest = tdir / f"1815_cl_t{cid}_{plat.lower()}.mp4"
        try:
            render(v, dest)
            rc = real_cells(dest)
            print(f"t{cid} {plat}: {v['bc']} + {v['gc']}, кадров {len(rc)}, bad={sum(1 for f in rc if f.mean() < 5 or f.mean() > 250)}", flush=True)
        except Exception as e:
            print(f"t{cid} ОШИБКА: {e}", flush=True)
    return 0


# ---------------- батч ----------------
def batch(jobs: int, reverse: bool = False) -> int:
    import threading
    import torch
    from core.farm_node import Claims, Progress
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    rows = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))
    cl = Claims(WORK / "claims_cl")
    acc = WORK / "acc_cl"
    acc.mkdir(parents=True, exist_ok=True)
    bank = Bank(torch, dev)
    lock = threading.Lock()
    prog = Progress("build_1815_jj_checklist.py")
    made, rej = [0], [0]
    t0 = time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v["plat"], v["n"])
        if dest.exists() or not cl.take(key):
            if dest.exists() and not (WORK / "claims_cl" / f"{key}.done").exists():
                (WORK / "claims_cl" / f"{key}.done").write_text("")
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng2 = random.Random(time.time_ns())
        cur = dict(v)
        for att in range(8):
            try:
                render(cur, dest)
                rc = real_cells(dest)
                if len(rc) != NF:
                    raise RuntimeError(f"кадров {len(rc)}")
            except Exception as e:
                print(f"ошибка {key}: {str(e)[-80:]}", flush=True)
                dest.unlink(missing_ok=True)
                cur = variant(rng2, v["plat"], v["n"], v["cid"])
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
            cur = variant(rng2, v["plat"], v["n"], v["cid"])
        else:
            cl.drop(key)
            print(f"не принят {key}", flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            el = (time.time() - t0) / 60
            print(f"  {made[0]} готово, {made[0] / max(el, 0.01):.1f}/мин, отказов {rej[0]}", flush=True)
        prog("1815 JJ Checklist: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин, отказов {rej[0]}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.plan:
        rows = plan()
        (WORK / "plan.json").write_text(json.dumps(rows), encoding="utf-8")
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
