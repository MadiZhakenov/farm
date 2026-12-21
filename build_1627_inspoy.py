#!/usr/bin/env python3
"""
1627 Inspoy — «male gaze / female gaze» (наш 1380 v2, YouTube GGQwrBM9UWs), ещё пачка с правками юзера 19.11:
  • новые фото (Flow-правки наших): male gaze — откровеннее (мини, вырезы), female gaze — стильнее и закрытее;
  • видео обрезано до 9.0 с, приложение (CTA + App Store) появляется раньше: с 6-го фото female gaze (7.46 с) вместо
    7-го (8.32 с) — ближайшая доля песни на ~1 с раньше; в ролике 4 фото male + 7 female;
  • карусели — те же 3 слайда (2×2 male, 2×2 female, App Store) по новым фото, близкие кадры по диагонали.
Итого 600 видео + 600 каруселей, пачками по 200 → 6 папок: inspoy_1627_{video,carousel}_200_p1..p3.

  python build_1627_inspoy.py video --test
  python build_1627_inspoy.py video --shard 0/2      # вторая машина — 1/2
  python build_1627_inspoy.py car
  python build_1627_inspoy.py video --n 800 --shard 0/2   # 19.11: +200 (p4) для второй YouTube-папки
"""
from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (ноутбук: nvenc → Quick Sync)
import build_1380_video as V  # noqa: E402

SL = ROOT / "output" / "1627" / "slides"
WORK = ROOT / "output" / "_work" / "1627"
N_ALL, PACK = 600, 200
V.SL = SL
V.N_MALE, V.N_FEMALE, V.CTA_FROM = 4, 7, 6
_main = json.loads((V.MUSIC.parent / "_tuner.json").read_text(encoding="utf-8"))   # тайминг одобренного ролика
TUNE = WORK / "_tuner_9s.json"


def video(argv: list[str]) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    n = V.N_MALE + V.N_FEMALE
    TUNE.write_text(json.dumps({"start": _main["start"], "cuts": _main["cuts"][:n - 1],
                                "end": round(_main["start"] + 9.0, 3)}), encoding="utf-8")
    V.TUNE = TUNE
    test = "--test" in argv
    shard = next((argv[i + 1] for i, x in enumerate(argv) if x == "--shard"), "0/1")
    jobs = int(next((argv[i + 1] for i, x in enumerate(argv) if x == "--jobs"), "4"))
    sr, sk = (int(x) for x in shard.split("/"))
    n_all = int(next((argv[i + 1] for i, x in enumerate(argv) if x == "--n"), str(N_ALL)))
    ov = V.overlays(WORK / "ov")
    rows = V.plan(n_all, 16270)                       # 600 (19.11: +200 = 800) разных наборов фото, первые 600 — те же
    for r in rows:                                    # кадр фото: зум 1.00–1.12 (шире, чем 1380) — больше различий
        for s in r["shots"]:
            s["z0"] = round(1.0 + (s["z0"] - 1.0) / 0.07 * 0.12, 3)
    if test:
        rows = rows[:3]
    todo = []
    for q, r in enumerate(rows):
        pack = q // PACK + 1
        out = WORK / "test" if test else ROOT / "output" / f"inspoy_1627_video_{PACK}_p{pack}"
        out.mkdir(parents=True, exist_ok=True)
        rr = dict(r, i=q % PACK + 1)
        if q % sk == sr and not (out / f"{rr['i']:03d}_1.mp4").exists():
            todo.append((rr, out))
    print(f"видео 1627: план {len(rows)}, моих {len(todo)} (часть {shard}), длина 9.0 с", flush=True)
    with ThreadPoolExecutor(jobs) as ex:
        for d in ex.map(lambda t: V.render(t[0], ov, t[1]), todo):
            pass
    print("готово", flush=True)
    return 0


def cars(argv: list[str]) -> int:
    import subprocess
    out, flat = WORK / "carousels_600", WORK / "carousels_600_flat"
    subprocess.run([sys.executable, "build_1380_carousels.py", "-n", str(N_ALL), "--slides", str(SL), "--diag",
                    "--suffix", "1", "--seed", "16271", "--out", str(out), "--flat", str(flat)], check=True, cwd=ROOT)
    for f in flat.glob("sort_*_*_1.jpg"):             # sort_<слайд>_<номер>_1.jpg → пачки по 200
        k, i = int(f.stem.split("_")[1]), int(f.stem.split("_")[2])
        p = (i - 1) // PACK + 1
        d = ROOT / "output" / f"inspoy_1627_carousel_{PACK}_p{p}"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d / f"sort_{k}_{(i - 1) % PACK + 1}_1.jpg")
    print("карусели → inspoy_1627_carousel_200_p1..p3", flush=True)
    return 0


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    raise SystemExit(video(rest) if what == "video" else cars(rest))
