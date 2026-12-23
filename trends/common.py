"""Общее для трекера трендов: пути, настройки, прогресс для дашборда, журнал."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "output" / "_work" / "trends"
DB = WORK / "trends.db"
DL = ROOT / "downloads" / "trends"                      # чужие ролики: только медиа, скриптов здесь нет
LOG = WORK / "trends.log"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")

_lock = threading.Lock()
_state = {"done": 0, "total": 0, "stage": ""}


def config() -> dict:
    return json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))


def tick(stage: str | None = None, total: int | None = None, done: int | None = None) -> None:
    """Этап и прогресс для дашборда (раздел «Сейчас идёт»): output/_work/_qa_progress/<pid>.json."""
    with _lock:
        if stage is not None:
            _state.update(stage=stage, done=0, total=total or 0)
        elif done is not None:
            _state["done"] = done
        else:
            _state["done"] += 1
        if total is not None:
            _state["total"] = total
        try:
            PROG.parent.mkdir(parents=True, exist_ok=True)
            PROG.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


def done_progress() -> None:
    try:
        PROG.unlink()
    except OSError:
        pass


def log(msg: str) -> None:
    line = time.strftime("%d.%m %H:%M:%S ") + msg
    try:
        print(line, flush=True)
    except (UnicodeEncodeError, OSError):
        print(line.encode("ascii", "replace").decode(), flush=True)
    try:
        WORK.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def utf8_stdout() -> None:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")


def env_key(name: str) -> str:
    """Ключ из окружения или .env проекта. Значение никуда не печатаем."""
    v = (os.environ.get(name) or "").strip()
    if v:
        return v
    try:
        for ln in (ROOT / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if ln.startswith(name + "="):
                return ln.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def num(x) -> int:
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def short(n) -> str:
    """12 345 678 → «12,3 млн»."""
    n = num(n)
    for lim, div, suf in ((1e9, 1e9, " млрд"), (1e6, 1e6, " млн"), (1e3, 1e3, " тыс.")):
        if abs(n) >= lim:
            v = n / div
            return (f"{v:.0f}" if abs(v) >= 100 else f"{v:.1f}".replace(".", ",")).replace(",0", "") + suf
    return str(n)
