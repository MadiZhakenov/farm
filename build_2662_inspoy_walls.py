#!/usr/bin/env python3
"""POST-2662 Inspoy — «повторяем ТЗ» 2549 v2 (реф — наш ролик 2549: девушка Pinterest + история «i booked a haircut…»):
1000 TT + 500 YT × 7 с. Юзер 28.12: «просто новые неиспользованные комбинации нужно».

Формула та же, что сдана в 2549 v2 (build_2549_inspoy_walls.py): 3 с девушка из Pinterest (14 отобранных юзером роликов) →
4 с запись экрана Inspoy, 10 историй ТЗ дословно, текст на весь ролик. Новое — только сочетания: новый план со своими
зёрнами, и каждое сочетание (история, ролик девушки, места кусков с точностью 0,5 с, экран приложения) не встречается ни в
сданном 2549 v2, ни дважды внутри 2662.
  python build_2662_inspoy_walls.py --plan          сводка плана
  python build_2662_inspoy_walls.py --test          6 роликов → output/_work/2662/test
  python build_2662_inspoy_walls.py --batch --jobs 8 [--reverse]   (ПК + ноутбук: заявки в output/_work/2662/claims_v2)
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2549_inspoy_walls as B  # noqa: E402

ID = "2662"
OLD_COUNTS = dict(B.COUNTS)                                   # 2549 v2: 500 TT + 500 YT + 20 IG
OLD_SEEDS = {"TT": 254921, "YT": 254922, "IG": 254923}
SEEDS = {"TT": 266221, "YT": 266222}
COUNTS = {"TT": 1000, "YT": 500}
B.ID, B.WORK, B.COUNTS = ID, ROOT / "output" / "_work" / ID, COUNTS


def combo(v: dict) -> tuple:
    return (v["k"], v["who"], tuple(s["f0"] // 15 for s in v["bg"]), v["app"]["name"])


_PLAN: list | None = None


def plan() -> list[dict]:
    global _PLAN
    if _PLAN is not None:
        return _PLAN
    seen = set()
    for plat, n in OLD_COUNTS.items():                        # сданный 2549 v2 — тем же кодом и зёрнами
        rng, use = random.Random(OLD_SEEDS[plat]), {}
        for i in range(n):
            seen.add(combo(B.variant(rng, plat, i, i % len(B.PH), use)))
    old = len(seen)
    rows, redraw = [], 0
    for plat, n in COUNTS.items():
        rng, use = random.Random(SEEDS[plat]), {}
        for i in range(n):
            for _ in range(50):
                v = B.variant(rng, plat, i, i % len(B.PH), use)
                if combo(v) not in seen:
                    break
                redraw += 1
            else:
                raise SystemExit(f"нет нового сочетания для {plat} {i}")
            seen.add(combo(v))
            rows.append(v)
    print(f"план 2662: {len(rows)} роликов, сочетаний 2549 v2 {old}, повторов отсеяно {redraw}", flush=True)
    _PLAN = rows
    return rows


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_inspoy_{pl}_{COUNTS[pl]}" / f"{ID}_inspoy_{pl.lower()}_{v['n'] + 1:04d}_1.mp4"


B.plan, B.out_path = plan, out_path


def test() -> int:
    out = B.WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = plan()
    pick = [rows[i] for i in (0, 1, 2, 3, 5, 7)] + [rows[1000], rows[1003]]

    def one(v):
        dest = out / f"{ID}_t_{v['plat'].lower()}_{v['n'] + 1:04d}_ist{v['k'] + 1}_{v['lay']}.mp4"
        for _ in range(3):
            try:
                B.render(v, dest)
                return dest.name
            except Exception as e:  # noqa: BLE001
                print("пересборка", dest.name, str(e)[-150:], flush=True)
                v = B.variant(random.Random(time.time_ns()), v["plat"], v["n"], v["k"], {})
        raise RuntimeError("тест не собрался")
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for name in ex.map(one, pick):
            print(name, flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    B.WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return B.batch(a.jobs, a.reverse)
    rows = plan()
    from collections import Counter
    print("истории:", sorted(Counter(v["k"] + 1 for v in rows).items()))
    print("ролики девушек:", len({v["who"] for v in rows}), "· окно/весь кадр:", Counter(v["lay"] for v in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
