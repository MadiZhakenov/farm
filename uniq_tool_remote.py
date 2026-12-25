#!/usr/bin/env python3
"""Ноутбук помогает окну «Схожесть роликов · 0–1 %»: собирает версии роликов, пока ПК собирает свои.

ПК (uniq_tool_server.py) кладёт задание на одну версию в output/_work/uniq_tool/_remote/<id>.task (исходник,
зум/место кадра/цвет — уже выбраны на ПК). Ноутбук берёт задание заявкой <id>.claim (O_EXCL — одно задание
берёт одна машина), собирает тем же render() — core/hw переводит под Intel: распаковка процессором + crop/scale,
NVENC → Quick Sync, — копирует готовый mp4 в папку задачи и пишет <id>.done. Проверку схожести делает ПК
тем же методом, что и для своих версий (у ноутбука нет torch-cuda, а банк — на ПК).

Запускает сам сервер окна: python farm_jobs.py run --hosts ttshop uniq_tool_remote.py. Без заданий 15 мин —
выходит сам. Пока работает — пишет <машина>.alive раз в 3 с (по нему ПК понимает, что ноутбук на связи).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401 — включает перевод команд под Intel (core/hw.install)
from core.farm_node import HOST, local_dir  # noqa: E402
import uniq_tool_server as S  # noqa: E402

Q = ROOT / "output" / "_work" / "uniq_tool" / "_remote"
PAR = int(os.environ.get("UNIQ_REMOTE_PAR", "2"))          # версий сразу на ноутбуке (Quick Sync держит 2–4)
IDLE = float(os.environ.get("UNIQ_REMOTE_IDLE", str(15 * 60)))
STATE = {"busy": 0, "done": 0, "last": time.time()}
LOCK = threading.Lock()


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def write_json(path: Path, obj: dict) -> None:
    tmp = path.with_name(path.name + f".{HOST}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def beat() -> None:
    while True:
        try:
            write_json(Q / f"{HOST}.alive", {"host": HOST, "t": time.time(), "par": PAR, "busy": STATE["busy"],
                                             "done": STATE["done"], "pid": os.getpid()})
        except OSError:
            pass
        time.sleep(3)


def take() -> Path | None:
    for t in sorted(Q.glob("*.task")):
        c = t.with_suffix(".claim")
        try:
            fd = os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            continue
        os.write(fd, HOST.encode())
        os.close(fd)
        if t.exists():                                     # ПК мог забрать задание себе, пока мы брали заявку
            return t
        c.unlink(missing_ok=True)
    return None


def work(t: Path) -> None:
    done = t.with_suffix(".done")
    tmp = dest = None
    t0 = time.time()
    try:
        d = json.loads(t.read_text(encoding="utf-8"))
        src, dest = ROOT / d["src"], ROOT / d["dest"]
        tmp = local_dir(dest)                              # на ноутбуке — его диск (%LOCALAPPDATA%\farm_work)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        S.render(src, d["info"], d["p"], tmp)
        if tmp != dest:
            part = dest.with_name(dest.name + f".{HOST}.part")
            shutil.copyfile(tmp, part)
            os.replace(part, dest)
        write_json(done, {"ok": True, "host": HOST, "sec": round(time.time() - t0, 1)})
        say(f"{dest.name}: {time.time() - t0:.1f} с")
    except Exception as e:                                 # noqa: BLE001
        say("ошибка", t.name, repr(e))
        try:
            write_json(done, {"ok": False, "host": HOST, "err": str(e)[-500:]})
        except OSError:
            pass
    finally:
        if tmp is not None and tmp != dest:                # свой временный файл на диске ноутбука
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def loop() -> None:
    while True:
        t = take()
        if t is None:
            time.sleep(0.5)
            if time.time() - STATE["last"] > IDLE:
                return
            continue
        with LOCK:
            STATE["busy"] += 1
        try:
            work(t)
        finally:
            with LOCK:
                STATE["busy"] -= 1
                STATE["done"] += 1
                STATE["last"] = time.time()


def main() -> int:
    Q.mkdir(parents=True, exist_ok=True)
    from core import hw
    say(f"помощник «Схожесть роликов» на {HOST}: видео — {hw.mode()}, сразу {PAR}, папка {Q}")
    threading.Thread(target=beat, daemon=True).start()
    th = [threading.Thread(target=loop) for _ in range(PAR)]
    for x in th:
        x.start()
    for x in th:
        x.join()
    try:
        (Q / f"{HOST}.alive").unlink(missing_ok=True)
    except OSError:
        pass
    say(f"заданий нет {IDLE / 60:.0f} мин — выхожу, собрано {STATE['done']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
