#!/usr/bin/env python3
"""
1631 June's Journey — наша карусель JJ5 v2 «Signs I'm becoming a grandma before my time.» (TikTok @delaney.hart69
7708761319389826334), правка юзера 19.11: 1-й кадр — эмоциональное шок-лицо (Flow: чашки нет, рука у лица).
200 TT каруселей + 200 YT видео (юзер: «200 каруселей и 200 ют видео»).
Фото — downloads/1631/flow (P06F — 8 новых шок-селфи; P07–P10, P17 — старые + новые варианты из Flow).
Движки — build_jj5_carousels (карусели 3:4, своя уникализация кадров) и build_jj5_video (свайп 9:16, cozy-песни).

  python build_1631_jj.py car --test            # 2 карусели → output/_work/jj5/test
  python build_1631_jj.py car                   # 200 → output/1631_junes_journey_TT_200
  python build_1631_jj.py video --test          # 2 видео → output/_work/jj1631_video/test
  python build_1631_jj.py video --shard 0/2     # 200 YT → output/1631_junes_journey_YT_200 (вторая машина — 1/2)
"""
from __future__ import annotations

import json
import random
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (ноутбук: nvenc → Quick Sync)
import build_jj5_carousels as C  # noqa: E402

C.FLOW = ROOT / "downloads" / "1631" / "flow"
N = 200


def cars(argv: list[str]) -> int:
    test = "--test" in argv
    sys.argv = [sys.argv[0], "--vers", "v2", "--n", str(2 if test else N), "--seed", "16310"] + (["--test"] if test else [])
    rc = C.main()
    if not test:
        src, dst = ROOT / "output" / f"junes_journey_5_v2_{N}", ROOT / "output" / f"1631_junes_journey_TT_{N}"
        if dst.exists():
            shutil.rmtree(dst)
        src.rename(dst)
        print("→", dst)
    return rc


def video(argv: list[str]) -> int:
    import build_jj5_video as V
    V.C.FLOW = C.FLOW
    V.WORK = ROOT / "output" / "_work" / "jj1631_video"
    test = "--test" in argv
    shard = next((argv[i + 1] for i, x in enumerate(argv) if x == "--shard"), "0/1")
    jobs_n = int(next((argv[i + 1] for i, x in enumerate(argv) if x == "--jobs"), "5"))
    sr, sk = (int(x) for x in shard.split("/"))
    V.WORK.mkdir(parents=True, exist_ok=True)
    bc = ROOT / "output" / "_work" / "jj5_video" / "beats.json"     # доли песен уже посчитаны для JJ5
    beats = json.loads(bc.read_text(encoding="utf-8"))
    rng = random.Random(16311)
    d = V.WORK / "test" if test else ROOT / "output" / f"1631_junes_journey_YT_{N}"
    d.mkdir(parents=True, exist_ok=True)
    jobs = []
    for k in range(2 if test else N):
        song = V.SONGS[k % len(V.SONGS)]
        ss, ends, total = V.timing(beats[song.name], beats[song.name][-1], rng)
        jobs.append(dict(out=str(d / f"1631_junes_journey_yt_{k + 1:03d}_1.mp4"), ver="v2", i=k + 300,
                         seed=rng.randrange(1 << 30), song=str(song), ss=ss, ends=ends, total=total))
    todo = [j for q, j in enumerate(jobs) if q % sk == sr and not Path(j["out"]).exists()]
    print(f"видео 1631: {len(jobs)} в плане, моих {len(todo)} (часть {shard})", flush=True)
    t0, bad = time.time(), []
    with ProcessPoolExecutor(jobs_n) as ex:
        for j, f in [(j, ex.submit(V.render, j)) for j in todo]:
            try:
                f.result()
            except Exception as e:                      # noqa: BLE001
                Path(j["out"]).unlink(missing_ok=True)
                bad.append(Path(j["out"]).name)
                print("  ОШИБКА", Path(j["out"]).name, e, flush=True)
    print(f"ГОТОВО за {time.time() - t0:.0f} с, ошибок {len(bad)} {bad[:5]}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    raise SystemExit(cars(rest) if what == "car" else video(rest))
