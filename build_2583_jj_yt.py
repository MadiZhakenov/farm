#!/usr/bin/env python3
"""POST-2583 June's Journey (23.12) — дубль 2385 «лицо → мама играет», ТОЛЬКО 500 YouTube (юзер капсом: «500 штук ютуба,
а не 500 и 1000»). 10 рилсов с ИИ-бабушкой из ТЗ — отдельно, после генераций юзера.

Формат, тексты (8 историй ТЗ дословно), раскладка, музыка без Content ID — сборщик build_2385_jj_face.py; свой план (seed
2583), своя папка. Две машины: заявки output/_work/2583/claims.

  python build_2583_jj_yt.py --jobs 7                                   # ПК
  python farm_jobs.py run --hosts ttshop --copies 2 build_2583_jj_yt.py --jobs 3 --reverse   # ноутбук берёт часть очереди
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2385_jj_face as J  # noqa: E402

J.WORK = J.B.WORK = ROOT / "output" / "_work" / "2583"
J.B.LAY = J.WORK / "layers"
J.COUNTS = {"YT": 500}
OUT = ROOT / "output" / "2583_junes_journey_YT_500"


def out_path(v: dict) -> Path:
    return OUT / f"2583_jj_yt_{v['n'] + 1:04d}.mp4"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")      # ноутбук берёт очередь с конца
    a = ap.parse_args()
    from core.farm_node import Claims, Progress
    rows = J.plan(seed=2583)
    assert len(rows) == 500
    for k in range(len(J.T)):                                 # слои заранее (и проверка безопасной зоны)
        for side in ("top", "bottom"):
            for wd in J.B.WIDTHS["stroke"]:
                J.B.wall_png(k, side, wd, "stroke")
    cl = Claims(J.WORK / "claims")
    prog = Progress("build_2583_jj_yt.py")
    t0, made = time.time(), [0]
    OUT.mkdir(parents=True, exist_ok=True)

    def one(v):
        key = f"YT_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        try:
            J.render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 50 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2583 June's Journey YT: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(one, rows[::-1] if a.reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; всего готово "
          f"{len(list(OUT.glob('2583_jj_yt_*.mp4')))} из 500", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
