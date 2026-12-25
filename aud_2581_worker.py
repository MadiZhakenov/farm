#!/usr/bin/env python3
"""Ноутбук (ttshop): звук роликов POST-2581 по заданиям ПК — output/_work/2581/audq/<ролик>.job (24.12).

build_2581_nextale.py кладёт задание (аргументы ffmpeg с путями ПК), ноутбук берёт его заявкой <ролик>.take (O_EXCL),
собирает wav прямо в общую папку и пишет <ролик>.ok (ошибка — <ролик>.err). Не взял за 20 с / не успел — ПК собирает сам.

  python farm_jobs.py run --hosts ttshop aud_2581_worker.py 8     # 8 звуков сразу
  стоп: файл output/_work/2581/audq/STOP или 40 мин без заданий
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import hw  # noqa: E402

hw.install()                                                  # -filter_complex_script → -/filter_complex (ffmpeg 9)
Q = ROOT / "output" / "_work" / "2581" / "audq"
PC_ROOT = r"C:\Users\user\Documents\GitHub\farm"
HOST = socket.gethostname()
N = int(sys.argv[1]) if len(sys.argv) > 1 else 8


def fix(a: str) -> str:
    return str(ROOT) + a[len(PC_ROOT):] if a.startswith(PC_ROOT) else a


running: set[str] = set()
lock = threading.Lock()
made = [0, 0]


def do(stem: str) -> None:
    try:
        d = json.loads((Q / f"{stem}.job").read_text(encoding="utf-8"))
        args = [fix(a) for a in d["args"]]
        t = time.time()
        r = subprocess.run(args, capture_output=True)
        if r.returncode == 0:
            (Q / f"{stem}.ok").write_text(f"{HOST} {time.time() - t:.1f}", encoding="utf-8")
            made[0] += 1
        else:
            (Q / f"{stem}.err").write_text(r.stderr.decode(errors="replace")[-3000:], encoding="utf-8")
            made[1] += 1
    except Exception as e:  # noqa: BLE001
        try:
            (Q / f"{stem}.err").write_text(repr(e)[-3000:], encoding="utf-8")
        except OSError:
            pass
        made[1] += 1
    finally:
        with lock:
            running.discard(stem)


def main() -> int:
    Q.mkdir(parents=True, exist_ok=True)
    pool = ThreadPoolExecutor(N)
    alive = Q / f"worker_{HOST}.alive"
    last_job, t_log = time.time(), 0.0
    print(f"{HOST}: звук 2581, {N} сразу, очередь {Q}", flush=True)
    while not (Q / "STOP").exists():
        alive.write_text(json.dumps(dict(t=time.time(), running=len(running), ok=made[0], err=made[1])), encoding="utf-8")
        jobs = sorted(Q.glob("*.job"), key=lambda p: p.stat().st_mtime if p.exists() else 0)
        if jobs:
            last_job = time.time()
        for j in jobs:
            with lock:
                if len(running) >= N:
                    break
                if j.stem in running:
                    continue
            try:
                os.close(os.open(Q / f"{j.stem}.take", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            except OSError:
                continue
            with lock:
                running.add(j.stem)
            pool.submit(do, j.stem)
        if time.time() - t_log > 60:
            print(f"  {time.strftime('%H:%M')} готово {made[0]}, ошибок {made[1]}, сейчас {len(running)}", flush=True)
            t_log = time.time()
        if time.time() - last_job > 40 * 60 and not running:
            break
        time.sleep(1.0)
    pool.shutdown(wait=True)
    alive.unlink(missing_ok=True)
    print(f"{HOST}: звук 2581 закончен — {made[0]} готово, {made[1]} ошибок", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
