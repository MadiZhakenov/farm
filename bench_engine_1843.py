"""Замер farm_engine на реальном формате (1843, 45 текстволлов): видео/мин против прежних 94 с на 45."""
import sys, time
from pathlib import Path
sys.argv = [sys.argv[0]]
import build_1843_ru_walls as P
import farm_engine as E
OUT = P.WORK / "engine"
jobs = []
for v in P.rows():
    png, tx, ty = P.layer2(v["k"])
    jobs.append(dict(src=str(P.B.SRC / v["clip"]), crop=(v["x0"], v["y0"], v["w"], v["h"]) if v["z"] > 1.001 else None, dur=v["dur"],
                     mirror=v["mirror"], bri=v["bri"], layer=(str(png), tx, ty), audio=str(P.REF_AUDIO), ss=0.0,
                     dest=str(OUT / f"{v['set']}_{v['n'] + 1:03d}.mp4")))
k = int(sys.argv[1]) if len(sys.argv) > 1 else None
t0 = time.time()
if __name__ == "__main__":
    E.render_pipeline(jobs, decoders=2, encoders=k, progress=lambda d, n, s: (d % 15 == 0 or d == n) and print(f"{d}/{n} за {s:.0f} с", flush=True))
    s = time.time() - t0
    print(f"ИТОГ: {len(jobs)} видео за {s:.0f} с = {len(jobs) / s * 60:.0f} видео/мин (было 45 за 94 с ≈ 29/мин)")
