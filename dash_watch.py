"""Сторож сайта-дашборда (юзер 22.12: «да, добавь проверку сайта с автозапуском»).

Планировщик Windows, задача «farm site watch», раз в минуту: сайт отвечает → сразу выходим. Не запущен (порт закрыт
дважды с паузой 15 с и процесса нет) → запускаем тем же ярлыком автозагрузки «farm dashboard.lnk» через проводник:
так сервер не зависит ни от Claude, ни от этой задачи.

Работающий процесс сторож НИКОГДА не убивает: порт открыт, но ответа нет → только запись в журнал. Второй сервер рядом
с живым не запускаем: Windows пустит обоих на один порт. Рабочий процесс (--worker) поднимает сам передний.
Пауза (нужно надолго остановить сайт): создать пустой файл output/_work/dash_watch.off.
Журнал — output/_work/dash_watch.log, пишем только события.
"""
from __future__ import annotations

import http.client
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
LOG, OFF = WORK / "dash_watch.log", WORK / "dash_watch.off"
LNK = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/farm dashboard.lnk"
PORTS = ((8767, "/api/dash_perf"), (8768, "/"))          # дома и снаружи; оба отдаёт передний процесс


def log(s: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%d.%m %H:%M:%S ") + s + "\n")


def state() -> str:
    """ok — оба порта отвечают; down — порт закрыт; hung — порт открыт, а ответа нет."""
    for port, path in PORTS:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", path)
            c.getresponse().read()
        except ConnectionRefusedError:
            return "down"
        except (OSError, http.client.HTTPException):
            return "hung"
        finally:
            c.close()
    return "ok"


def servers() -> list[int]:
    """Передние процессы сайта (без рабочего и разовых команд)."""
    import psutil
    out = []
    for p in psutil.process_iter(["name", "cmdline"]):
        a = p.info["cmdline"] or []
        if (p.info["name"] or "").lower().startswith("python") and any(x.endswith("progress_server.py") for x in a) \
                and not {"--worker", "--warm", "--set-password"} & set(a):
            out.append(p.pid)
    return out


def main() -> int:
    if OFF.exists() or state() == "ok":
        return 0
    time.sleep(15)                                       # обычный перезапуск занимает 3–13 с — не мешаем ему
    s = state()
    if s == "ok" or OFF.exists():
        return 0
    if s == "hung":
        log("порт открыт, но сайт не отвечает — процесс не трогаю")
        return 1
    if pids := servers():
        log(f"порт закрыт, но сервер есть (pid {pids}) — второй не запускаю")
        return 1
    if LNK.exists():
        subprocess.Popen(["explorer.exe", str(LNK)])
    else:
        subprocess.Popen([str(ROOT / ".venv/Scripts/pythonw.exe"), "-X", "utf8", "progress_server.py"], cwd=ROOT,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    t0 = time.time()
    while time.time() - t0 < 60:
        time.sleep(1)
        if state() == "ok":
            log(f"сайт не работал — запустил, отвечает через {time.time() - t0:.0f} с")
            return 0
    log("сайт не работал — запустил, но за 60 с он не ответил")
    return 1


if __name__ == "__main__":
    sys.exit(main())
