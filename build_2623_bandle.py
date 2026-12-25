#!/usr/bin/env python3
"""POST-2623 Bandle — дубль ТЗ 2548 («[A] Drums + face hook»), но короче и быстрее, + уник.

ТЗ (ClickUp 25.12): «дублируем тз чуть ускоряя чтобы так долго не шёл ролик, и уник, и можно ещё подрезать всё, чтобы сильно
короче было; 500+20». Формула 2548 (лицо говорит хук → наушники → сверху лицо слушает, снизу Bandle, слои по одному → ответ),
но: 3 слоя по 1,2–1,9 с вместо 3–5 по 2,3–3,6 с, ответ 2,1–2,4 с вместо 3,6–4 → ролик ~8–9 с вместо 14–19 с.
Уник: свои сиды (другие дубли/песни/окна лица), зум/сдвиг/зеркало, лёгкий цвет (eq) и место подписи у каждого ролика свои.
Сборка — граф ffmpeg 2548 (build_ff): cuvid → обычная память → NVENC.
  python build_2623_bandle.py --test
  python build_2623_bandle.py --batch --jobs 7 [--reverse]
"""
from __future__ import annotations

import argparse
import inspect
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2548_bandle as S  # noqa: E402

M = S.M
ID = "2623"
S.ID = ID
S.WORK = ROOT / "output" / "_work" / ID
S.LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else S.WORK
COUNTS = {"TT": 500, "YT": 0, "IG": 20}               # юзер 25.12: «500 TT 20 IG»
S.COUNTS = COUNTS
FPS = S.FPS

_mj = M.make_job


def make_job(r: dict, tag: str, mode: str, seed, n_layers: int | None = None) -> dict | None:
    """Как 2189/2548, но 3 коротких слоя и короткий ответ (музыка непрерывна: сдвиг слоя = сумма прошлых)."""
    j = _mj(r, tag, mode, seed, n_layers=3)
    if not j or len(j["layers"]) < 3:
        return None
    rng = random.Random(f"{ID}-{seed}")
    dk = [rng.uniform(1.6, 1.9), rng.uniform(1.2, 1.4), rng.uniform(1.2, 1.4)]
    off = np.cumsum([0] + dk[:-1])
    j.update(layers=j["layers"][:3], dk=[round(x, 3) for x in dk], off=[round(float(x), 3) for x in off],
             ans=rng.uniform(3.5, 4.0))             # юзер 25.12: «в конце музыка — дай немного поиграть»
    return j


M.make_job = make_job
_mr = S.make_row


def make_row(plat: str, n: int, take: dict, r: dict) -> dict | None:
    v = _mr(plat, n, take, r)
    if v:
        rng = random.Random(f"{ID}-uniq-{plat}-{n}")
        v.update(eqc=round(rng.uniform(1.0, 1.07), 3), eqs=round(rng.uniform(0.98, 1.14), 3),
                 eqb=round(rng.uniform(-0.025, 0.02), 3), hy=rng.choice((220, 260, 300)),
                 zh=round(rng.uniform(1.0, 1.15), 3), zt=round(rng.uniform(1.0, 1.2), 3))
    return v


S.make_row = make_row
_ht = S.hook_takes
HOOK_MAX = 3.4                                         # короче: только дубли, где хук сказан за ≤ 3,4 с (было до 4,4 с)


def hook_takes() -> list[dict]:
    """Только Alex: у Marinna нет отдельных кадров «слушает» — в каждом её дубле она в конце вставляет наушники, и на каждом
    слое выходило «опять вставляет» (юзер 25.12: «странно»). У Alex — отдельные ролики «слушает/реакция»."""
    return [t for t in _ht() if t["F"] <= HOOK_MAX and t["who"] == "alex"]


# окна «слушает/реакция» Alex без рук у ушей (начала роликов, где он поправляет/вставляет наушники, срезаны; лист alex_wins.jpg)
S.LISTEN["alex"] = [("IMG_7215", 2.0, 13.0), ("IMG_7216", 1.0, 14.3), ("IMG_7217", 6.5, 21.0), ("IMG_7219", 4.0, 8.8),
                    ("IMG_7220", 3.6, 15.3), ("IMG_7221", 4.6, 14.3)]
S.REACT["alex"] = [("IMG_7218", 1.0, 11.5), ("IMG_7216", 1.0, 14.3)]
S.FIRST["alex"] = S.LISTEN["alex"]                    # наушники он вставляет уже в конце дубля хука — второй раз не показываем


S.hook_takes = hook_takes
# лёгкий цвет на весь кадр — в конец графа build_ff
_src = inspect.getsource(S.build_ff)
_old = 'fc.append(f"[hk][sp]concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N,format=yuv420p[v]")'
_new = ('fc.append(f"[hk][sp]concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N,'
        'eq=contrast={v[\'eqc\']}:saturation={v[\'eqs\']}:brightness={v[\'eqb\']},format=yuv420p[v]")')
assert _old in _src
exec(compile(_src.replace(_old, _new), S.__file__, "exec"), S.__dict__)


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_bandle_{pl}_{COUNTS[pl]}" / f"{ID}_bandle_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


S.out_path = out_path


def test() -> int:
    rows = S.plan()
    out = S.WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        (out / "_old").mkdir(exist_ok=True)
        f.replace(out / "_old" / f.name)
    pick, seen = [], set()
    for pl, who in (("TT", "alex"), ("TT", "alex"), ("YT", "alex"), ("YT", "alex"), ("IG", "alex"), ("IG", "alex")):
        for v in rows:
            if v["plat"] == pl and v["who"] == who and v["song"] not in seen and \
                    sum(" ".join(p["lines"]) == " ".join(v["lines"]) for p in pick) < 2:
                seen.add(v["song"])
                pick.append(v)
                break

    def one(v):
        dest = out / f"{ID}_t{pick.index(v) + 1}_{v['plat'].lower()}_{v['who']}.mp4"
        S.build_ff(v, dest)
        return f"{dest.name}: {(v['nh'] + sum(v['nk']) + v['na']) / FPS:.1f} с, хук «{' '.join(v['lines'])}», {v['song']}"
    with ThreadPoolExecutor(6) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    S.WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return S.batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
