#!/usr/bin/env python3
"""Отправка готовых папок на сервер (общая папка юзера) — с прогрессом на дашборде http://localhost:8767
(юзер 19.11: «дай видеть прогресс отправки в сервак»).

  python make_upload.py output/inspoy_1627_YT_200_p2 [output/…] --to \\\\192.168.11.87\\Madi
  python make_upload.py output/a --to \\\\192.168.11.87\\Madi --as новое_имя      # одна папка под другим именем

Файл, который на сервере уже есть с тем же размером, не копируется (повторный запуск = докачка + сверка).
Копия идёт во временный файл и переименовывается — недокачанный файл на сервере не остаётся.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.farm_node import Progress  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="+")
    ap.add_argument("--to", required=True)
    ap.add_argument("--as", dest="as_", default=None)
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    pairs = []
    for s in a.src:
        s = Path(s)
        d = Path(a.to) / (a.as_ if a.as_ and len(a.src) == 1 else s.name)
        for f in sorted(p for p in s.iterdir() if p.is_file()):
            pairs.append((f, d / f.name))
    total, size_all = len(pairs), sum(f.stat().st_size for f, _ in pairs)
    prog = Progress("make_upload.py")
    lock, st = threading.Lock(), dict(n=0, b=0, skip=0)
    t0 = time.time()

    def one(p):
        f, d = p
        sz = f.stat().st_size
        if not (d.exists() and d.stat().st_size == sz):
            d.parent.mkdir(parents=True, exist_ok=True)
            tmp = d.with_name(d.name + ".part")
            shutil.copy2(f, tmp)
            os.replace(tmp, d)
        else:
            with lock:
                st["skip"] += 1
        with lock:
            st["n"] += 1
            st["b"] += sz
            mb = st["b"] / 2 ** 20
            sp = mb / max(0.1, time.time() - t0)
            prog(f"Отправка на сервер {a.to}: {mb:.0f} из {size_all / 2 ** 20:.0f} МБ, {sp:.1f} МБ/с", st["n"], total)

    prog(f"Отправка на сервер {a.to}", 0, total)
    with ThreadPoolExecutor(a.threads) as ex:
        list(ex.map(one, pairs))
    bad = [d for f, d in pairs if not d.exists() or d.stat().st_size != f.stat().st_size]
    prog(f"Отправлено на сервер: {total - len(bad)} из {total}", total - len(bad), total)
    time.sleep(3)
    prog.close()
    print(f"отправлено {total - st['skip']}, уже было {st['skip']}, всего {total}, несовпадений {len(bad)} {bad[:3]}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
