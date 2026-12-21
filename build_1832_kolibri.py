#!/usr/bin/env python3
"""1832 Kolibri (Idle Bank Tycoon) — развитие 1691 «what the ad promised vs what i got», НОВЫЕ концепции (26.11).

1691 повторять нельзя (неоригинальность) → другая формула, тот же смысл «эпик vs игра»:
  A «how it felt»: наоборот — сначала игра ×4 с плашкой «me buying my 3rd bank», удар → эпичный сток «how it felt:».
  B «сплит-экран»: сверху сток (реклама), снизу игра одновременно, подписи «the ad:» / «the game:».
  C «три раунда»: сток «the ad:» 1 с → игра «the game:» 1,2 с ×3, сверху общая подпись, финал LEVEL UP.
Сток — без людей (деньги, монеты, взрывы, снос, салют, суперкары, сейфы; downloads/night_1122/1691_stock →
копии 30 к/с downloads/1832/px, повторы кадров в stock.json). Игра — заготовки ×4 из 1807 (как 1834).

  python build_1832_kolibri.py --test
  python build_1832_kolibri.py --batch --tt 500 --yt 500 --jobs 14
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402
import build_1807_ibt_rich as R  # noqa: E402
import build_1834_kolibri as K  # noqa: E402  (плашки, чистые куски игры, звон монет)
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1832"
WORK = ROOT / "output" / "_work" / "1832"
FOLDER = {"TT": "1832_kolibri_TT_500", "YT": "1832_kolibri_YT_500"}
STOCK = json.loads((D / "stock.json").read_text())
BAD_STOCK = {"fireworks_pexels_31882346.mp4"}                 # половина кадров — повторы
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
EPIC = [NOCID / f for f in ("trailer_524357.mp3", "trailer_576568.mp3", "trailer_627555.mp3", "drama_491632.mp3")]
BEAT = [NOCID / f for f in ("phonk_633169.mp3", "trap_512482.mp3", "trap_591318.mp3", "trap_623043.mp3", "drill_438398.mp3")]
LOFI = [NOCID / f for f in ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3")]
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
BOOMS = sorted((SFX / "boom").glob("*.mp3"))
WHOOSH = sorted((SFX / "whoosh").glob("*.mp3"))

A_TXT = [(["me buying my 3rd bank", "in this game"], ["how it felt:"]),
         (["me upgrading my vault", "at 3am"], ["how it felt:"]),
         (["my bank making", "$1M per second"], ["in my head:"]),
         (["me finally unlocking", "a new bank"], ["the vibe:"]),
         (["me after one more upgrade"], ["how it felt:"])]
B_TXT = [("the ad:", "the game:"), ("what they showed me", "what i got 😭"), ("expectation", "reality"),
         ("the ad 🔥", "me playing it 💀"), ("the trailer", "the actual gameplay")]
C_TXT = [["every mobile game ad", "be like 💀"], ["ads vs the actual game"], ["how they get you", "every single time"],
         ["i fell for this", "3 times 😭"], ["be honest", "would you download?"]]


# ---------------- куски ----------------
def stock_piece(rng: random.Random, n: int, used: set, land_only: bool = False) -> dict:
    names = [k for k, v in STOCK.items() if k not in BAD_STOCK and k not in used and v["nf"] > n + 10
             and (v["land"] or not land_only)]
    for _ in range(60):
        k = rng.choice(names)
        v = STOCK[k]
        s = rng.randint(0, v["nf"] - n - 5)
        if not any(s - 1 <= d <= s + n + 1 for d in v["dups"]):
            used.add(k)
            return dict(kind="stock", f=k, s=s, n=n, land=v["land"], z=round(rng.uniform(1.0, 1.15), 3),
                        px=rng.uniform(0.2, 0.8), dx=rng.choice([-1, 1]) * rng.uniform(0.03, 0.08))
    raise RuntimeError("нет чистого окна стока")


def game_cuts(rng: random.Random, nf: int, hook: bool = True) -> list[dict]:
    """Куски игры ×4 без повторов исходника (как 1834): всплеск денег первым, дальше моменты по времени игры."""
    out, left = [], nf
    if hook:
        f = rng.choice(["B03", "B06", "NEW", "NEW"])
        hn = min(left, rng.randint(26, 34))
        ms = [m for m in R.moments(f) if m[1] == "money" and K.clean(f, m[0] - 0.6, hn)] or \
            [m for m in R.moments(f) if m[1] == "money"]
        h = rng.choice(ms)
        out.append(dict(kind="game", f=f, t=h[0] - 0.6, n=hn, z=round(rng.uniform(1.15, 1.3), 3), cx=h[2], cy=h[3],
                        sh=rng.random() < .5))
        left -= hn
    order = rng.choice([["B03", "B06"], ["B06", "B11"], ["NEW", "B03"], ["B03", "B11"], ["NEW"], ["NEW", "B06"]])
    pool = []
    for f in order:
        ms = R.moments(f)
        k = rng.randint(0, max(0, len(ms) - 30))
        pool += [(f,) + m for m in ms[k:k + 30]]
    j = 0
    while left > 0 and j < len(pool):
        f, t, kind, cx, cy = pool[j]
        n = min(left, rng.randint(15, 23))
        if left - n < 12:
            n = left
        if not K.clean(f, t - 0.4, n):
            j += 1
            continue
        out.append(dict(kind="game", f=f, t=t - 0.4, n=n, cx=cx, cy=cy, sh=kind == "money" and rng.random() < .4,
                        z=round(rng.uniform(1.18, 1.35), 3) if kind == "money" else round(rng.uniform(1.05, 1.2), 3)))
        left -= n
        j += rng.randint(2, 4)
    while left > 0:
        p = out[-1]
        n = min(22, left)
        out.append(dict(kind="game", f=p["f"], t=p["t"] + p["n"] * R.STEP / R.SFPS, n=n, z=1.0, cx=.5, cy=.5, sh=False))
        left -= n
    return out


def finale(rng: random.Random) -> list[dict]:
    for _ in range(30):
        key = rng.choice(K.LVL)
        f0 = R.FINALS[key][0]
        if f0[3] != R.STEP or K.clean(f0[0], f0[1], int((f0[2] - f0[1]) * R.SFPS) // f0[3]):
            break
    return [dict(kind="fin", f=f, t=s, n=int((e - s) * R.SFPS) // st, st=st, z=z, cx=cx, cy=cy, sh=False)
            for f, s, e, st, z, cx, cy in R.FINALS[key]]


# ---------------- план ----------------
def variant(rng: random.Random, c: str, ti: int) -> dict:
    used: set = set()
    v = dict(concept=c, ti=ti, seed=rng.randrange(10 ** 9), px=rng.choice([48, 52, 56]),
             bed=rng.randrange(len(list((K.D / "bed").glob("bed_*.wav")))), boom=str(rng.choice(BOOMS)),
             whoosh=str(rng.choice(WHOOSH)), mus_t=round(rng.uniform(0, 25), 2))
    if c == "A":
        g = game_cuts(rng, rng.randint(100, 118))
        st = [stock_piece(rng, rng.randint(38, 50), used) for _ in range(3)]
        v.update(segs=g + st, sw=sum(x["n"] for x in g), mus=str(rng.choice(EPIC)), mus0=str(rng.choice(LOFI)),
                 by=rng.randint(560, 620))
    elif c == "B":
        fin = finale(rng)
        nf_fin = sum(x["n"] for x in fin)
        top_total = rng.randint(236, 250)
        g = game_cuts(rng, top_total - nf_fin, hook=True) + fin
        st, left = [], top_total
        while left > 0:
            n = min(left, rng.randint(44, 62))
            if left - n < 25:
                n = left
            st.append(stock_piece(rng, n, used, land_only=True))
            left -= n
        v.update(top=st, bot=g, nf=top_total, gy=[round(rng.uniform(.3, .45), 3) for _ in g],
                 mus=str(rng.choice(BEAT)))
    else:
        rounds, segs, sw = 3, [], []
        for r in range(rounds):
            s = stock_piece(rng, rng.randint(28, 34), used)
            gl = game_cuts(rng, rng.randint(32, 40), hook=True)
            segs.append(s)
            sw.append(sum(x["n"] for x in segs))
            segs += gl
            sw.append(sum(x["n"] for x in segs))
        fin = finale(rng)
        segs += fin
        v.update(segs=segs, sw=sw, mus=str(rng.choice(BEAT)), by=rng.randint(600, 660))
    return v


# ---------------- кадры ----------------
def seg_filter(k: int, s: dict, out_wh=(W, H), band=None) -> tuple[list, str]:
    """→ (аргументы входа, фильтр [k:v]→[p{k}] размером out_wh (n кадров))."""
    n = s["n"]
    ow, oh = out_wh
    if s["kind"] == "stock":
        src = D / "px" / s["f"]
        ins = ["-ss", f"{s['s'] / FPS:.3f}", "-t", f"{n / FPS + 0.4:.3f}", "-i", str(src)]
        sw_, sh_ = (1920, 1080) if s["land"] else (1080, 1920)
        if band:
            ow, oh = band[:2]
        # окно нужного соотношения, зум z, медленный сдвиг по x (dx от ширины за кусок)
        ar = ow / oh
        ch = int(min(sh_, sw_ / ar) / s["z"]) // 2 * 2
        cw = int(ch * ar) // 2 * 2
        room = sw_ - cw
        x0 = room * s["px"]
        x1 = min(max(x0 + s["dx"] * sw_, 0), room)
        y0 = (sh_ - ch) // 2 // 2 * 2
        f = (f"[{k}:v]setpts=N/{FPS}/TB,crop={cw}:{ch}:'{x0:.1f}+({x1 - x0:.1f})*n/{max(1, n - 1)}':{y0},"
             f"scale={ow}:{oh}:flags=bicubic,setsar=1,tpad=stop_mode=clone:stop={n},trim=end_frame={n},"
             f"setpts=PTS-STARTPTS,format=yuv420p")
        if band:
            f += f",pad={out_wh[0]}:{out_wh[1]}:0:{band[2]}:black"
        return ins, f + f"[p{k}]"
    # игра
    st = s.get("st", R.STEP)
    crop, owh = R.piece_geom(s["z"], s["cx"], s["cy"], s["sh"])
    if st == R.STEP:
        ins = ["-ss", f"{max(0.0, s['t'] / 4):.3f}", "-t", f"{n / FPS + 0.3:.3f}", "-i", str(R.X4 / f"{s['f']}.mp4")]
        pf = R.piece_filter(k, n, 1, s["sh"], owh if crop else None, f"q{k}")
        if crop:
            x0, y0, cw, ch = crop
            pf = pf.replace(f"[{k}:v]", f"[{k}:v]crop={cw}:{ch}:{x0}:{y0},scale={owh[0]}:{owh[1]}:flags=bicubic,", 1)
    else:
        ins = ["-ss", f"{max(0.0, s['t']):.3f}", "-t", f"{n * st / R.SFPS + 0.4:.3f}",
               *R.gin(R.SRCF[s["f"]], crop=crop, resize=owh if crop else None)]
        pf = R.piece_filter(k, n, st, s["sh"], owh if crop else None, f"q{k}")
    if (ow, oh) != (W, H):                                 # нижняя половина сплита: полоса из кадра игры
        cy = s.get("gy", .4)
        y = int(min(max(cy * H - oh / 2, 0), H - oh)) // 2 * 2
        pf += f";[q{k}]crop={ow}:{oh}:0:{y}[p{k}]"
    else:
        pf += f";[q{k}]null[p{k}]"
    return ins, pf


def overlays(v: dict, nf: int, cap_end: int) -> list[tuple]:
    """(строки, кегль, верх, с кадра, до кадра)."""
    c, ti, px = v["concept"], v["ti"], v["px"]
    if c == "A":
        p1, p2 = A_TXT[ti]
        return [(p1, px, 860, 0, v["sw"]), (p2, px + 8, v["by"] - 150, v["sw"], nf)]
    if c == "B":
        t, b = B_TXT[ti]
        return [([t], px + 4, 230, 0, nf), ([b], px + 4, 1000, 0, cap_end)]
    sw = v["sw"]
    out = [(C_TXT[ti], px, 240, 0, cap_end)]
    a = 0
    for r in range(3):
        out.append((["the ad:"], px - 4, v["by"] + 30, a, sw[2 * r]))
        out.append((["the game:"], px - 4, v["by"] + 30, sw[2 * r], sw[2 * r + 1]))
        a = sw[2 * r + 1]
    return out


def build_audio(v: dict, nf: int, dest: Path) -> None:
    n = nf * SR // FPS
    out = np.zeros((n, 2), np.float32)

    def put(a, s, db):
        a = a * 10 ** ((db - I.loud_db(a)) / 20)
        s = max(0, min(s, n - 1))
        e = min(n, s + len(a))
        out[s:e] += a[: e - s]

    bed = I.load_audio(K.D / "bed" / f"bed_{v['bed']:02d}.wav", 0, n / SR)
    if len(bed) < n:
        bed = np.concatenate([bed, np.zeros((n - len(bed), 2), np.float32)])
    c = v["concept"]
    if c == "A":
        k = v["sw"] * SR // FPS
        put(bed[:k], 0, -20)
        put(I.load_audio(Path(v["mus0"]), v["mus_t"], k / SR), 0, -27)
        put(I.load_audio(Path(v["mus"]), v["mus_t"], (n - k) / SR), k, -15)
        put(I.load_audio(Path(v["boom"]), 0, 1.6), k - int(0.03 * SR), -12)
    elif c == "B":
        put(I.load_audio(Path(v["mus"]), v["mus_t"], n / SR), 0, -16)
        put(bed[:n], 0, -24)
    else:
        put(I.load_audio(Path(v["mus"]), v["mus_t"], n / SR), 0, -18)
        put(bed[:n], 0, -25)
        for r in range(3):
            put(I.load_audio(Path(v["whoosh"]), 0, 0.9), v["sw"][2 * r] * SR // FPS - int(0.25 * SR), -18)
    fo = int(0.3 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-13.5 - I.loud_db(out)) / 20)
    out = (0.92 * np.tanh(out / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    from core.plan_first import run_watch
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    ins, fc = [], []
    c = v["concept"]
    if c == "B":
        tl, bl = [], []
        for s in v["top"]:
            k = sum(1 for x in ins if x == "-i")
            a, f = seg_filter(k, s, (W, 960))
            ins += a; fc.append(f); tl.append(f"[p{k}]")
        for s, gy in zip(v["bot"], v["gy"]):
            k = sum(1 for x in ins if x == "-i")
            s = dict(s, gy=gy)
            a, f = seg_filter(k, s, (W, 960))
            ins += a; fc.append(f); bl.append(f"[p{k}]")
        nf = v["nf"]
        fc.append("".join(tl) + f"concat=n={len(tl)}:v=1:a=0,setpts=N/{FPS}/TB[top]")
        fc.append("".join(bl) + f"concat=n={len(bl)}:v=1:a=0,setpts=N/{FPS}/TB[bot]")
        fc.append(f"[top][bot]vstack,drawbox=x=0:y=957:w={W}:h=6:color=white@1:t=fill[base]")
        cap_end = nf - v["bot"][-1]["n"]
    else:
        labs = []
        for s in v["segs"]:
            k = sum(1 for x in ins if x == "-i")
            band = (W, W, v["by"]) if s["kind"] == "stock" and s["land"] else None
            a, f = seg_filter(k, s, (W, H), band)
            ins += a; fc.append(f); labs.append(f"[p{k}]")
        nf = sum(s["n"] for s in v["segs"])
        fc.append("".join(labs) + f"concat=n={len(labs)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
        last = v["segs"][-1]
        cap_end = nf - last["n"] if last["kind"] == "fin" else nf
    cur = "base"
    for j, (lines, px, top, a, b) in enumerate(overlays(v, nf, cap_end)):
        p = K.plate(lines, px, top, tag=f"1832{c}")
        k = sum(1 for x in ins if x == "-i")
        ins += ["-framerate", str(FPS), "-i", str(p[0])]
        fc.append(f"[{k}:v]format=rgba,loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB[L{j}]")
        fc.append(f"[{cur}][L{j}]overlay={p[1]}:{p[2]}:enable='between(n,{a},{b - 1})':format=yuv420[o{j}]")
        cur = f"o{j}"
    fc.append(f"[{cur}]format=yuv420p,settb=1/{FPS},setpts=N,fps={FPS}[v]")
    build_audio(v, nf, keep / "a.wav")
    ai = sum(1 for x in ins if x == "-i")
    ins += ["-i", str(keep / "a.wav")]
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{ai}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = run_watch(cmd, stall_s=20, limit_s=90)
    if r.returncode:
        raise RuntimeError((r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else r.stderr)[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.split()[0].strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))
    jobs = [(c, ti) for c in "ABC" for ti in rng.sample(range(5), 2)]

    def one(job):
        c, ti = job
        dest = out / f"1832_{c}{ti + 1}.mp4"
        err = ""
        for _ in range(4):
            try:
                render(variant(rng, c, ti), dest)
                return dest.name, "ок"
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        return dest.name, err
    with ThreadPoolExecutor(6) as ex:
        for name, st in ex.map(one, jobs):
            print(name, st, flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1832_kolibri.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"kolibri_{plat.lower()}_{i + 1:04d}_1832.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        k = i + (7 if plat == "YT" else 0)
        c, ti = "ABC"[k % 3], (k // 3) % 5
        for a in range(6):                                  # каждая попытка — свой план (зависший/бракованный не повторяем)
            rng = random.Random(hash((plat, i, 1832, a, os.environ.get("K_SALT", ""))) & 0xFFFFFFFF)
            try:
                render(variant(rng, c, ti), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1832 Kolibri: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=14)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
