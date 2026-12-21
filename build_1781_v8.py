#!/usr/bin/env python3
"""1781 v8 Drops (юзер 27.11: «ещё 500 тт и 500 ют, новая концепция, а то улетим в неориг» → «монтаж как в 1781v7, но
чтобы немного другой»). Основа v7: девушка (UGC Влада) + материалы Drive (айфон снимает ноутбук с сайтом Drops), текстволл
ТЗ дословно по центру все 7 с, звук — треки Drops. Другое — порядок и ритм склеек (как в 1830), поровну по партии:
  A  девушка 2.5 → ноутбук 2.0 → девушка 2.5           (второй кусок девушки — другой момент того же исходника, с наездом)
  B  девушка 3.0 → ноутбук 2.0 → девушка 2.0
  C  девушка 2.0 → ноутбук 2.5 → девушка 2.5
  (юзер 27.11 по тестам: лучше вариант, где «сначала лицо»; схемы «ноутбук первым» убраны)
Без банков уникальности (правило 24.11): свой момент/кроп (≤ 1.35)/зеркало девушки, клип и момент ноутбука, раскладка, трек.
Первая версия v8 (окно с игрой + текст сверху) — «ваще неоч» (27.11), не использовать.

  python build_1781_v8.py --test               → 6 тестов (2 на схему) в output/_work/1781v8/test + лист
  python build_1781_v8.py --batch --jobs 8     → output/1781v8_drops_{TT,YT}_500 (ПК + ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.argv, _ARGV = [sys.argv[0]], sys.argv
import build_1781_drops_walls as B  # noqa: E402  (тексты ТЗ, слои/раскладки стены, треки Drops)
sys.argv = _ARGV
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "1781v8"
B.WORK, B.LAY = WORK, WORK / "layers"
W, H, FPS = 1080, 1920, 30
DUR = 7.0
NF = int(DUR * FPS)
MAT = ROOT / "downloads" / "1781_v7" / "proxy"
SCHEMES = {"A": [("face", 2.5), ("mat", 2.0), ("face2", 2.5)],     # юзер 27.11: лучше B — «сначала лицо показывать»
           "B": [("face", 3.0), ("mat", 2.0), ("face2", 2.0)],     # → все схемы с лица, разный ритм склеек
           "C": [("face", 2.0), ("mat", 2.5), ("face2", 2.5)]}
COUNTS = {"TT": 500, "YT": 500}
FOLDER = {"TT": "1781v8_drops_TT_500", "YT": "1781v8_drops_YT_500"}
ZMAX = 1.35


@functools.lru_cache(maxsize=None)
def mats() -> dict[str, float]:
    return {p.name: B.tlen(str(p)) for p in sorted(MAT.glob("*.mp4")) if B.tlen(str(p)) >= 3.3}


def faces() -> dict[str, list[str]]:
    """Исходник Влада → его окна 4 с (gw — несколько окон одного исходника; fr2/fr3 — одна девушка, разные клипы)."""
    out: dict[str, list[str]] = {}
    for c in sorted(B.META):
        if not c.startswith(("v_gw_", "v_fr2_", "v_fr3_")) or not (B.SRC / c).exists():
            continue
        key = re.sub(r"_w\d+\.mp4$", "", c) if c.startswith("v_gw_") else c[:6]
        out.setdefault(key, []).append(c)
    return out


def box(rng: random.Random, zmin: float = 1.0, zmax: float = ZMAX) -> tuple:
    z = rng.uniform(zmin, zmax)
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    x0 = int(rng.uniform(0, W - w)) // 2 * 2
    y0 = int(rng.uniform(0, (H - h) * 0.6)) // 2 * 2
    assert z <= 1.35 + 1e-6
    return (x0, y0, w, h, round(z, 3))


def order_rows() -> list[tuple[str, int]]:
    return [(("TT", "YT")[i % 2], i // 2) for i in range(sum(COUNTS.values()))]


def plan(seed: int = 17818) -> list[dict]:
    rng = random.Random(seed)
    F = faces()
    keys = sorted(F)
    fuse = {k: 0 for k in keys}
    M = mats()
    muse = {m: 0 for m in M}
    lays = {k: B.layouts(k) for k in B.T}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(B.T) + 1
        sch = "ABC"[(j // len(B.T)) % 3]                        # каждый текст проходит через все схемы
        key = min([q for q in keys if len(F[q]) > 1], key=lambda q: fuse[q] + rng.random() * 2)
        fuse[key] += 1
        fa = rng.choice(F[key])
        bri = round(rng.uniform(-0.09, -0.03), 3)
        mir = rng.random() < 0.5
        fb = box(rng, 1.0, 1.15)
        shots, used_m = [], set()
        for kind, d in SCHEMES[sch]:
            if kind == "face":
                shots.append(dict(src="face", clip=fa, t=round(rng.uniform(0, max(0.0, 4.0 - d - 0.1)), 2), d=d, box=fb))
            elif kind == "face2":                              # другой момент того же исходника + наезд (джамп-кат)
                c2 = rng.choice([w for w in F[key] if w != fa])
                shots.append(dict(src="face", clip=c2, t=round(rng.uniform(0, max(0.0, 4.0 - d - 0.1)), 2), d=d,
                                  box=box(rng, min(fb[4] + 0.12, 1.3), min(fb[4] + 0.2, ZMAX))))
            else:
                m = min([q for q in M if q not in used_m], key=lambda q: muse[q] + rng.random() * 2)
                muse[m] += 1
                used_m.add(m)
                shots.append(dict(src="mat", clip=m, t=round(rng.uniform(0, M[m] - d - 0.15), 2), d=d, box=box(rng, 1.0, 1.25)))
        px, cy, wrap = rng.choice(lays[k])
        rows.append(dict(plat=plat, n=n, k=k, sch=sch, px=px, cy=cy, wrap=wrap, shots=shots, mir=mir, bri=bri,
                         track=rng.randrange(len(B.TRACKS)), seed=rng.randrange(10 ** 6)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1781v8_drops_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    png, tx, ty = B.layer(v["k"], v["px"], v["cy"], v["wrap"])
    rng = random.Random(v["seed"])
    mus = B.TRACKS[v["track"]]
    ss = round(rng.uniform(2.0, max(2.0, B.tlen(mus) - DUR - 1.0)), 2)
    tmp = dest.with_name(dest.stem + ".part.mp4")
    err = ""
    for att in range(4):
        ins, fc, labs = [], "", ""
        for i, s in enumerate(v["shots"]):
            x0, y0, w, h, z = s["box"]
            nf = int(round(s["d"] * FPS))
            src = (B.SRC if s["src"] == "face" else MAT) / s["clip"]
            t = max(0.0, s["t"] - 0.2 * att)                 # повтор: чуть другой момент
            ins += G.gpu_input(src, crop=(x0, y0, w, h) if z > 1.001 else None, resize=(W, H) if z > 1.001 else None, ss=t or None)
            look = (f"{',hflip' if v['mir'] else ''},eq=brightness={v['bri']:.3f}" if s["src"] == "face"
                    else ",eq=brightness=-0.2:contrast=1.05")      # ноутбук как в v7: темнее — текст читается
            fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS{look},tpad=stop_mode=clone:stop_duration=0.3,"
                   f"trim=end_frame={nf},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[s{i}];")
            labs += f"[s{i}]"
        n = len(v["shots"])
        fc += (f"{labs}concat=n={n}:v=1:a=0[bg];[bg][{n}:v]overlay={tx}:{ty}[v];"
               f"[{n + 1}:a]atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={DUR - 0.4:.3f}:d=0.4,"
               f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
        cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(png), "-ss", f"{ss:.3f}", "-i", mus, "-filter_complex", fc,
               "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
               *G.CLEAN, str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            err = r.stderr[-300:]
        else:
            nf, bad = nframes(tmp), G.bad_frames(tmp)
            if nf == NF and not bad:
                tmp.replace(dest)
                return
            err = f"кадров {nf}, стоп-кадры {bad[:5]}"
        time.sleep(1)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick, seen = [], {}
    for v in rows:
        if seen.get(v["sch"], 0) < 1:
            seen[v["sch"]] = seen.get(v["sch"], 0) + 1
            pick.append(v)
        if len(pick) == 3:
            break
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    jobs = [(v, out / f"1781v8_{v['sch']}_t{v['k']}_{v['plat'].lower()}.mp4") for v in pick]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        t = 0.0
        for s in v["shots"]:
            ins += ["-ss", f"{t + s['d'] / 2:.2f}", "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=216:384[x{len(fl)}]")
            t += s["d"]
    n, per = len(fl), 8
    lay = "|".join(f"{(i % per) * 216}_{(i // per) * 384}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, " | ".join(f"{s['src']} {s['clip'][:22]} {s['t']}" for s in v["shots"]))
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1781_v8.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("1781 v8 Drops: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
