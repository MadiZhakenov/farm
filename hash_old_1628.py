#!/usr/bin/env python3
"""1628 Kolibri: отпечатки КАЖДОГО кадра (весь кадр 17×16, dHash + зеркало, как core.uniq_fast.real_hash) всех прошлых
Kolibri/Calibri партий → output/_work/1628/old30.npz {путь: ((кадры, 2, 256) uint8 0/1, mtime)} — банк прошлых для
build_1628_kolibri.py и --refs-cache для check_uniq_allframes.py.

  python hash_old_1628.py
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("UF_HWDEC", "4")
from core.uniq_fast import real_hash  # noqa: E402

OLD = ["kolibri_TT_100", "kolibri_YT_100", "kolibri2_TT_100", "kolibri2_YT_200", "kolibri3_TT_100", "kolibri3_YT_200",
       "kolibri4_YT_100", "kolibri5_YT_150", "_old/kolibri_TT_100_14s", "_old/kolibri_TT_100_7s_flat",
       "_old/kolibri_YT_100_14s"]
OUT = ROOT / "output" / "_work" / "1628" / "old30.npz"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    files = [f.resolve() for d in OLD for f in sorted((ROOT / "output" / d).glob("*.mp4"))]
    d = {}
    if OUT.exists():
        d = dict(np.load(OUT, allow_pickle=True)["d"].item())
    todo = [f for f in files if str(f) not in d or d[str(f)][1] != f.stat().st_mtime]
    print(f"прошлых роликов {len(files)}, посчитать {len(todo)}", flush=True)

    def one(f):
        h, m = real_hash(f, (0, 1920))
        return f, np.stack([h, m], 1).astype(np.uint8)
    with ThreadPoolExecutor(8) as ex:
        for i, (f, a) in enumerate(ex.map(one, todo), 1):
            d[str(f)] = (a, f.stat().st_mtime)
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT, d=np.array(d, dtype=object))
    print(f"готово: {len(d)} роликов, кадров {sum(len(v[0]) for v in d.values())} → {OUT}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
