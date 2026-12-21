#!/usr/bin/env python3
"""1834 Kolibri (Idle Bank Tycoon) — повторный заказ 1000 TT + 1000 YT, новые концепции (26.11).

Формат 1628 сохраняем: плашка посередине кадра (белая, чёрный TikTok-шрифт), «Oh my god!» ×3, громкий звон монет игры,
геймплей ×4 короткими склейками, финал — LEVEL UP / награды. Новое — три концепции:
  A «поворот»: плашка-завязка → на втором OMG сменяется панчлайном («me: i'll play 5 minutes» → «me at 4am:»);
  B «мой счёт / счёт в игре»: «my real bank account:» + красное $12.47 → «my bank in this game:» + зелёный счётчик;
  C «строки на удары»: 3 строки появляются по одной (day N of playing ad games …).

  python build_1834_kolibri.py --prep         # звон монет из исходников → downloads/1834/bed
  python build_1834_kolibri.py --test
  python build_1834_kolibri.py --batch --tt 1000 --yt 1000 --jobs 7
"""
from __future__ import annotations

import argparse
import random
import shutil
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (шрифт TikTok + эмодзи, звук)
import build_1807_ibt_rich as R  # noqa: E402  (×4 заготовки, моменты, финалы LEVEL UP, геометрия кусков)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1834"
WORK = ROOT / "output" / "_work" / "1834"
FOLDER = {"TT": "1834_kolibri_TT_1000", "YT": "1834_kolibri_YT_1000"}
OMG = (R.CAL / "sounds" / "ohmygod.mp3", 3.3, 4.95)
import os as _os
CPUDEC = _os.environ.get("K_CPUDEC", "1") == "1"
LVL = [k for k in R.FINALS if k.startswith("lvl")]

# A: (завязка, панчлайн)
A_TXT = [(["me: i'll just play", "for 5 minutes"], ["me at 4am:"]),
         (["my mom: go to sleep"], ["me, a bank owner:"]),
         (["i deleted this game", "yesterday"], ["me today:"]),
         (["i said one more upgrade"], ["47 upgrades later:"]),
         (["he said he's busy tonight"], ["what he's actually doing:"])]
# B: (подпись 1, красная сумма, подпись 2)
B_TXT = [(["my real bank account:"], "$12.47", ["my bank in this game:"]),
         (["my savings:"], "$3.80", ["my savings in this game:"]),
         (["my salary:"], "$1,240", ["my income in this game:"]),
         (["my bank in real life:"], "-$27.15", ["my bank here:"]),
         (["what i actually have:"], "$0.62", ["what i own here:"])]
# C: три строки по одной
C_TXT = [["day 12 of playing ad games", "i just bought my 3rd bank", "and i still can't afford rent"],
         ["day 31 of playing ad games", "i now own more banks", "than i have friends"],
         ["day 5 of playing ad games", "my bank makes millions", "my real bank makes fees"],
         ["day 18 of playing ad games", "now i understand", "why rich people never sleep"],
         ["day 40 of playing ad games", "i can't stop upgrading", "send help 😭"]]


# ---------------- звон монет (один раз) ----------------
def prep() -> int:
    """Окна 9 с с самым частым звоном монет (полоса 5,5–9,5 кГц) из звука исходников IBT → bed_XX.wav."""
    out = D / "bed"
    out.mkdir(parents=True, exist_ok=True)
    wins = []
    for key, src in R.SRCF.items():
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le",
                              "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).reshape(-1, 2)
        m = a.mean(1)
        hop = SR // 10
        n = len(m) // hop - 1
        fr = np.lib.stride_tricks.sliding_window_view(m, 4096)[::hop][:n] * np.hanning(4096)
        sp = np.abs(np.fft.rfft(fr, axis=1))
        fq = np.fft.rfftfreq(4096, 1 / SR)
        hi = sp[:, (fq > 5500) & (fq < 9500)].sum(1)
        lo = sp[:, (fq > 100) & (fq < 3000)].sum(1) + 1e-6
        on = np.maximum(0, np.diff(hi, prepend=hi[0]))          # всплески (удары монет), а не ровный шум
        score = np.convolve(on / (lo.mean()), np.ones(90), "valid")
        skip = int(R.SKIP0[key] * 10)
        cand = np.argsort(-score[skip:])[:400] + skip
        taken: list[int] = []
        for c in cand:
            if all(abs(c - t) > 110 for t in taken):
                taken.append(int(c))
            if len(taken) >= 12:
                break
        wins += [(key, a, t / 10) for t in taken]
    for i, (key, a, t) in enumerate(wins):
        seg = a[int(t * SR): int((t + 9) * SR)].copy()
        seg *= 10 ** ((-19 - I.loud_db(seg)) / 20)
        with wave.open(str(out / f"bed_{i:02d}.wav"), "wb") as wf:
            wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
            wf.writeframes((np.clip(seg, -1, 1) * 32767).astype("<i2").tobytes())
        print(i, key, f"{t:.1f}", flush=True)
    return 0


# ---------------- плашки ----------------
def plate(lines: list[str], px: int, top: int, tag: str = "") -> tuple[Path, int, int, int]:
    """Белая плашка по центру по x, верх = top. → (png, x, y, h)."""
    d = WORK / "plates"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{abs(hash((tuple(lines), tag))) % 10 ** 10}_{px}_{top}.png"
    while px > 40 and max(I.line_w(I.font(px), ln) for ln in lines) > 700:
        px -= 2
    f = I.font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.12)
    tw = max(I.line_w(f, ln) for ln in lines)
    th = adv * (len(lines) - 1) + asc + desc
    padx, pady, r = round(px * 0.4), round(px * 0.18), round(px * 0.3)
    bw, bh = round(tw + 2 * padx), round(th + 2 * pady)
    if not p.exists():
        img = Image.new("RGBA", (bw + 30, bh + 34), (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((15, 19, 15 + bw, 19 + bh), radius=r, fill=(0, 0, 0, 70))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(img).rounded_rectangle((15, 15, 15 + bw, 15 + bh), radius=r, fill=(255, 255, 255, 252))
        for i, ln in enumerate(lines):
            I.draw_line(img, 15 + bw / 2, 15 + pady + i * adv + asc - round(px * 0.04), ln, f, (14, 14, 14, 255))
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(img, ((W - img.width) // 2, top - 15))
        if bad := check_overlay(full):
            raise SystemExit(f"плашка вне безопасной зоны: {lines} {bad}")
        img.save(p)
    return p, (W - bw - 30) // 2, top - 15, bh


def big_num(txt: str, px: int, col, edge, hgt: int | None = None) -> Image.Image:
    hgt = hgt or round(px * 1.6)
    while px > 50 and I.font(px).getlength(txt) > 760:          # цифры — внутри безопасной рамки x 140–940
        px -= 4
    f = I.font(px)
    im = Image.new("RGBA", (1000, hgt), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = (500, im.height // 2)
    sw = max(6, px // 10)
    d.text((c[0] + 4, c[1] + 6), txt, font=f, anchor="mm", fill=(0, 0, 0, 150), stroke_width=sw, stroke_fill=(0, 0, 0, 150))
    d.text(c, txt, font=f, anchor="mm", fill=col, stroke_width=sw, stroke_fill=edge)
    return im


def counter_frames(v: dict, nf: int, n0: int, dest: Path) -> int:
    """Зелёный счётчик с кадра n0 до конца ролика (растёт каждый кадр). → высота полосы."""
    dest.mkdir(parents=True, exist_ok=True)
    rng = random.Random(v["seed"])
    a, b = np.log10(v["cnt0"]), np.log10(v["cnt1"])
    blank = None
    hh = 0
    cur = v["cnt0"]
    for k in range(nf):
        if k < n0:
            if blank is None:
                blank = dest / "blank.png"
                Image.new("RGBA", (1000, round(v["cpx"] * 1.6)), (0, 0, 0, 0)).save(blank)
            shutil.copyfile(blank, dest / f"c{k:04d}.png")
            continue
        t = (k - n0) / max(1, nf - 1 - n0)
        cur = max(cur, 10 ** (a + (b - a) * t ** 1.2) * rng.uniform(0.996, 1.004))
        val = int(v["cnt1"]) if k == nf - 1 else int(cur)
        im = big_num(f"${val:,}", v["cpx"] + (8 if k - n0 < 3 else 0), (92, 232, 74, 255), (16, 60, 14, 255),
                     hgt=round(v["cpx"] * 1.6))
        hh = im.height
        im.save(dest / f"c{k:04d}.png", compress_level=1)
    return round(v["cpx"] * 1.6) or hh


# ---------------- план ----------------
import json as _json
_DUPS = {k: set(v) for k, v in _json.loads((D / "x4_dups.json").read_text()).items()} if (D / "x4_dups.json").exists() else {}


def clean(f: str, t: float, n: int) -> bool:
    """Кусок ×4 из заготовки без повторов кадров внутри исходника (иначе bad_frames бракует ролик → пересборка)."""
    s = round(max(0.0, t) / 4 * FPS)
    return not any(k in _DUPS.get(f, ()) for k in range(s - 1, s + n + 2))


def variant(rng: random.Random, concept: str, ti: int) -> dict:
    nf = int(round(rng.uniform(7.4, 8.2) * FPS))
    final = rng.choice(LVL)
    for _ in range(30):
        f0 = R.FINALS[final][0]
        if f0[3] != R.STEP or clean(f0[0], f0[1], int((f0[2] - f0[1]) * R.SFPS) // f0[3]):
            break
        final = rng.choice(LVL)
    fin = list(R.FINALS[final])
    fin_nf = sum(int((e - s) * R.SFPS) // st for _, s, e, st, *_ in fin)
    hook_f = rng.choice(["B03", "B06", "NEW", "NEW"])
    hn = rng.randint(30, 38)
    mons = [m for m in R.moments(hook_f) if m[1] == "money" and clean(hook_f, m[0] - 0.6, hn)] or         [m for m in R.moments(hook_f) if m[1] == "money"]
    h = rng.choice(mons)
    cuts = [(hook_f, h[0] - 0.6, hn, round(rng.uniform(1.2, 1.32), 3), h[2], h[3], rng.random() < .6)]
    left = nf - cuts[0][2] - fin_nf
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
        if not clean(f, t - 0.4, n):
            j += 1
            continue
        z = round(rng.uniform(1.18, 1.35), 3) if kind == "money" else round(rng.uniform(1.05, 1.2), 3)
        cuts.append((f, t - 0.4, n, z, cx, cy, kind == "money" and rng.random() < .4))
        left -= n
        j += rng.randint(2, 4)
    while left > 0:
        f, t, n0, z, cx, cy, sh = cuts[-1]
        cuts.append((f, t + n0 * R.STEP / R.SFPS, min(22, left), 1.0, .5, .5, False))
        left -= min(22, left)
    body = nf - fin_nf
    sw = rng.randint(int(body * 0.42), int(body * 0.55))       # смена плашки (A/B) — на втором OMG
    return dict(concept=concept, ti=ti, nf=nf, cuts=cuts, fin=fin, final=final, sw=sw,
                px=rng.choice([46, 50, 54]), top=rng.randint(780, 880), seed=rng.randrange(10 ** 9),
                bed=rng.randrange(len(list((D / "bed").glob("bed_*.wav")))), bed_off=round(rng.uniform(0, 0.8), 2),
                pitch=round(rng.uniform(0.97, 1.03), 4), cpx=rng.choice([92, 100, 108]),
                cnt0=rng.uniform(1.5e6, 9e6), cnt1=rng.choice([1e9, 2.2e8 * rng.uniform(1, 1.6), 3.1e9 * rng.uniform(.9, 1.3)]),
                c_at=[0, rng.randint(32, 40), rng.randint(70, 80)])


# ---------------- звук ----------------
def build_audio(v: dict, nf: int, omg_at: list[int], dest: Path) -> None:
    n = nf * SR // FPS
    out = np.zeros((n, 2), np.float32)
    bed = I.load_audio(D / "bed" / f"bed_{v['bed']:02d}.wav", v["bed_off"], n / SR / v["pitch"] + 0.1)
    idx = np.clip((np.arange(n) * v["pitch"]).astype(int), 0, len(bed) - 1)      # высота ±3 %
    out += bed[idx]
    mm = I.load_audio(OMG[0], OMG[1], OMG[2] - OMG[1])
    mm *= 10 ** ((-14 - I.loud_db(mm)) / 20)
    for k in omg_at:
        s = min(int(k * SR / FPS), n - 1)
        e = min(n, s + len(mm))
        out[s:e] += mm[: e - s]
    fo = int(0.3 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-13 - I.loud_db(out)) / 20)
    out = (0.92 * np.tanh(out / 0.92)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def layers(v: dict, nf: int, cap_end: int, keep: Path) -> tuple[list, list, list[int]]:
    """→ (входы, фильтры поверх [base], кадры OMG). Плашки — по кадрам enable."""
    c, ti, top, px = v["concept"], v["ti"], v["top"], v["px"]
    over = []                                             # (png | seq, x, y, n_from, n_to)
    if c == "A":
        s, p = A_TXT[ti]
        p1 = plate(s, px, top)
        p2 = plate(p, px + 6, top)
        over += [(p1[0], p1[1], p1[2], 0, v["sw"]), (p2[0], p2[1], p2[2], v["sw"], cap_end)]
        omg = [0, v["sw"], nf - 50]
    elif c == "B":
        s, red, p = B_TXT[ti]
        p1 = plate(s, px + 4, top)
        p2 = plate(p, px + 4, top)
        rn = keep / "red.png"
        big_num(red, v["cpx"] + 10, (255, 72, 72, 255), (90, 10, 10, 255)).save(rn)
        ny = top + p1[3] + 40
        over += [(p1[0], p1[1], p1[2], 0, v["sw"]), (rn, 40, ny, 0, v["sw"]), (p2[0], p2[1], p2[2], v["sw"], cap_end)]
        ch = counter_frames(v, nf, v["sw"], keep / "cnt")
        over.append((keep / "cnt" / "c%04d.png", 40, top + p2[3] + 40, v["sw"], cap_end))
        assert top + p2[3] + 40 + ch < 1540, "счётчик ниже безопасной зоны"
        omg = [0, v["sw"], nf - 50]
    else:
        lines = C_TXT[ti]
        at = v["c_at"]
        for k in range(3):
            pk = plate(lines[:k + 1], px, top, tag="c")
            over.append((pk[0], pk[1], pk[2], at[k], at[k + 1] if k < 2 else cap_end))
        omg = [0, at[2], nf - 50]
    ins, fc, cur = [], [], "base"
    for j, (src, x, y, a, b) in enumerate(over):
        if "%04d" in str(src):
            ins += ["-framerate", str(FPS), "-i", str(src)]
            lab = f"L{j}"
            fc.append(f"[{{i{j}}}:v]format=rgba,setpts=PTS-STARTPTS[{lab}]")
        else:
            ins += ["-framerate", str(FPS), "-i", str(src)]
            lab = f"L{j}"
            fc.append(f"[{{i{j}}}:v]format=rgba,loop=loop={nf}:size=1:start=0,setpts=N/{FPS}/TB[{lab}]")
        nxt = f"o{j}"
        fc.append(f"[{cur}][{lab}]overlay={x}:{y}:enable='between(n,{a},{b - 1})':format=yuv420[{nxt}]")
        cur = nxt
    fc.append(f"[{cur}]format=yuv420p,settb=1/{FPS},setpts=N,fps={FPS}[v]")
    return ins, fc, omg


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    ins, fc, labels = [], [], []
    pieces = [(f, t, n, R.STEP, z, cx, cy, sh) for f, t, n, z, cx, cy, sh in v["cuts"]]
    pieces += [(f, s, int((e - s) * R.SFPS) // st, st, z, cx, cy, False) for f, s, e, st, z, cx, cy in v["fin"]]
    for k, (f, t, n, st, z, cx, cy, sh) in enumerate(pieces):
        crop, owh = R.piece_geom(z, cx, cy, sh)
        if st == R.STEP and (R.X4 / f"{f}.mp4").exists() and CPUDEC:
            # заготовка ×4 1080×1920: процессор распаковывает ~25 кадров от ключевого быстрее, чем открывается
            # распаковщик видеокарты (15 распаковщиков на ролик × 4 сборки → зависания NVDEC 26.11)
            ins += ["-ss", f"{max(0.0, t / 4):.3f}", "-t", f"{n / FPS + 0.3:.3f}", "-i", str(R.X4 / f"{f}.mp4")]
            pf = R.piece_filter(k, n, 1, sh, owh if crop else None, f"p{k}")
            if crop:
                x0, y0, cw, ch = crop
                pf = pf.replace(f"[{k}:v]", f"[{k}:v]crop={cw}:{ch}:{x0}:{y0},scale={owh[0]}:{owh[1]}:flags=bicubic,", 1)
            fc.append(pf)
        elif st == R.STEP and (R.X4 / f"{f}.mp4").exists():
            ins += ["-ss", f"{max(0.0, t / 4):.3f}", "-t", f"{n / FPS + 0.3:.3f}",
                    *R.gin(R.X4 / f"{f}.mp4", crop=crop, resize=owh if crop else None)]
            fc.append(R.piece_filter(k, n, 1, sh, owh if crop else None, f"p{k}"))
        else:
            ins += ["-ss", f"{max(0.0, t):.3f}", "-t", f"{n * st / R.SFPS + 0.4:.3f}",
                    *R.gin(R.SRCF[f], crop=crop, resize=owh if crop else None)]
            fc.append(R.piece_filter(k, n, st, sh, owh if crop else None, f"p{k}"))
        labels.append(f"[p{k}]")
    nf = sum(p[2] for p in pieces)
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    cap_end = nf - pieces[-1][2]                     # на звезде LEVEL UP / награде плашку убираем
    lins, lfc, omg = layers(v, nf, cap_end, keep)
    base_i = len(pieces)
    nl = sum(1 for x in lins if x == "-i")
    lfc = [s.replace("{i", "{").format(*range(base_i, base_i + nl)) if "{" in s else s for s in lfc]
    ins += lins
    fc += lfc
    build_audio(v, nf, omg, keep / "a.wav")
    ins += ["-i", str(keep / "a.wav")]
    ai = base_i + nl
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{ai}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        from core.plan_first import run_watch
        r = run_watch(cmd, stall_s=20, limit_s=90)          # зависший ffmpeg (0 % 2+ мин 26.11) — убить и повторить
    if r.returncode:
        raise RuntimeError((r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else r.stderr)[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"брак кадров {bad[:5]}")
    tmp.replace(dest)


def job_of(plat: str, i: int) -> tuple[str, int]:
    k = i + (7 if plat == "YT" else 0)
    return "ABC"[k % 3], (k // 3) % 5


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))
    jobs = [(c, ti) for c in "ABC" for ti in (rng.randrange(5), rng.randrange(5))]

    def one(job):
        c, ti = job
        dest = out / f"1834_{c}{ti + 1}.mp4"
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
    prog = Progress("build_1834_kolibri.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"kolibri_{plat.lower()}_{i + 1:04d}_1834.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1834, _os.environ.get("K_SALT", ""))) & 0xFFFFFFFF)
        c, ti = job_of(plat, i)
        for _ in range(5):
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
        prog("1834 Kolibri: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=1000)
    ap.add_argument("--yt", type=int, default=1000)
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.prep:
        return prep()
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
