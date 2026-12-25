#!/usr/bin/env python3
"""POST-2614 June's Journey · текстволлы 2557 + ИИ-визуал на первом кадре: 600 YT + 10 IG × 7 с.

ТЗ (ClickUp 25.12): «текстволлы, 10 инст, 600 ют + добавляем ии визуал на первый кадр» + док 2557 («копируем эти рилсы
(текст) + немного видоизменяем пару тройку слов, но меняем визуал на фоне; всегда лицо + игра»).
  * тексты — 9 вариантов 2557 (3 истории рефов × 3, по 2–3 слова изменены), белые с чёрной обводкой;
  * кадр 1 — ИИ-бабушка Veo (6 роликов 2583, окна без открытого рта), кадр 2 — Kristie из-за плеча, на телефоне June's
    Journey; стена текста снизу, лицо бабушки сверху открыто (формат 2583, клиент: «Да, кайф»);
  * звук — свежие треки без Content ID (downloads/2589/music_fresh), с громкого места.
  python build_2614_jj_ai.py --test             → output/_work/2614/test (6 роликов) + лист
  python build_2614_jj_ai.py --batch --jobs 7   → output/2614_junes_journey_{YT_600,IG_10} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import ast
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2583_granny as G3  # noqa: E402  (ИИ-бабушки + J = build_2385_jj_face на 7 с)

J, B = G3.J, G3.B
ID = "2614"
WORK = ROOT / "output" / "_work" / ID
COUNTS = {"YT": 600, "IG": 10}
FOLDER = {p: f"{ID}_junes_journey_{p}_{c}" for p, c in COUNTS.items()}
DUR = J.DUR


def _texts_2557() -> list[str]:
    tree = ast.parse((ROOT / "build_2557_jj.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "T":
            return ast.literal_eval(node.value)
    raise RuntimeError("нет T в build_2557_jj.py")


T = _texts_2557()                                     # 0,3,6 — блокнот бабушки; 1,4,7 — «не звони после 9»; 2,5,8 — «после девяти»
B.T = T
B.LAY = WORK / "layers"
B.layout.cache_clear()
B.wrap.cache_clear()
FRESH = [str(p) for p in sorted((ROOT / "downloads" / "2589" / "music_fresh").glob("*.mp3"))]
J.M.TRACKS = FRESH
# бабушка под настроение истории: блокнот «DO NOT TRUST» — хитрая/«тсс»; мама с «планами» — увлечённо играет
MOOD = {0: ("glasses", "shh", "kitchen", "armchair"), 1: ("kitchen", "armchair", "lights", "cookie", "shh"),
        2: ("lights", "cookie", "armchair", "glasses", "kitchen")}


def loud_starts(tr: str) -> tuple[float, ...]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", tr, "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    sec = np.sqrt((x[:len(x) // 8000 * 8000].reshape(-1, 8000) ** 2).mean(1))
    win = np.array([sec[i:i + int(DUR) + 1].mean() for i in range(max(1, len(sec) - int(DUR) - 2))])
    thr = np.percentile(win, 60)
    return tuple(float(i) + 0.5 for i in range(len(win)) if win[i] >= thr and i >= 1) or (0.5,)


def plan() -> list[dict]:
    rng = random.Random(2614)
    use: dict = {}
    cache = WORK / "loud.json"
    if cache.exists():
        starts = json.loads(cache.read_text(encoding="utf-8"))
    else:
        with ThreadPoolExecutor(8) as ex:
            starts = dict(zip([Path(f).name for f in FRESH], ex.map(loud_starts, FRESH)))
        WORK.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(starts), encoding="utf-8")

    def least(xs, key):
        m = min(xs, key=lambda x: use.get(key(x), 0) + rng.random() * 1.5)
        use[key(m)] = use.get(key(m), 0) + 1
        return m

    order = sorted([(p, n) for p, c in COUNTS.items() for n in range(c)], key=lambda r: ((r[1] + 0.5) / COUNTS[r[0]], r[0]))
    rows = []
    for j, (plat, n) in enumerate(order):
        k = j % len(T)
        g = least(MOOD[k % 3], lambda x: "g" + x)
        gseg = G3.GR[g][2]
        sa = round(rng.uniform(2.6, gseg), 2)
        seg = (sa, round(DUR - sa, 2))
        width = rng.choice(B.WIDTHS["stroke"])
        ok = []
        for w in [w for w in B.GRAN if B.SIDE[w[0]] == "bottom"]:      # текст снизу: лицо бабушки сверху открыто
            if w[3] - w[2] < seg[1] + 0.3:
                continue
            pl = B.place(w[4], J.HALF, "bottom", B.wall_frac(k, "bottom", width, "stroke"), 1.0, 1.3, rng)
            if pl[2]:
                ok.append((w, pl))
        assert ok, f"нет кадра игры мимо текста {k}"
        w, (z2, y2, _, pos) = least(ok, lambda x: "w" + x[0][1] + str(x[0][2]))
        t2 = round(rng.uniform(w[2], w[3] - seg[1] - 0.2), 2)
        z1 = round(rng.uniform(1.0, 1.12), 3)
        y1 = int(J.H * (z1 - 1) * rng.uniform(0.0, 0.4)) // 2 * 2
        t1 = round(rng.uniform(0.0, max(0.0, gseg + 0.15 - sa)), 2)
        assert max(z1, z2) <= 1.35
        ti = (n * 7 + j) % len(FRESH)
        rows.append(dict(plat=plat, n=n, k=k, width=width, side="bottom", seg=seg, granny=g,
                         face=dict(clip=str(G3.proxy(g)), t=t1, z=z1, yoff=y1),
                         play=dict(clip=B.clip(w[1]).name, t=t2, z=z2, yoff=y2, pos=pos, push=False),
                         grade=rng.choice(list(B.GRADES)), track=ti,
                         mss=round(rng.choice(starts[Path(FRESH[ti]).name]) + rng.uniform(0, 0.8), 1), mirror=rng.random() < 0.5))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_junes_journey_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def test() -> int:
    rows = plan()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        (out / "_old").mkdir(exist_ok=True)
        f.replace(out / "_old" / f.name)
    pick, gs = [], set()
    for k in range(6):
        cand = [v for v in rows if v["k"] == k and (v["plat"] == "IG") == (k == 1)]
        v = min(cand, key=lambda v: (v["granny"] in gs, v["n"]))
        gs.add(v["granny"])
        pick.append(v)
    jobs = [(v, out / f"{ID}_t{i + 1}_text{v['k'] + 1}_{v['granny']}_{v['plat'].lower()}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: J.render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in (0.8, v["seg"][0] - 0.3, v["seg"][0] + 0.6, 6.5):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 8) * 240}_{(i // 8) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(WORK / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, "бабушка", v["granny"], "→", v["play"]["clip"][10:14], "z", v["play"]["z"],
              Path(FRESH[v["track"]]).stem, v["mss"], flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_jj_ai.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            J.render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"{ID} June's Journey ИИ-бабушки: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
