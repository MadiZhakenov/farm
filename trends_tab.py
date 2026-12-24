"""Вкладка «📈 Тренды» дашборда: дайджест трекера трендов TikTok за день (собирает make_trends.py, см. trends/README.md).

С 24.12 первой идёт библиотека форматов под наши продукты (trends/lib.py: products.json, library.json, clips.json).
Только чтение готового: output/_work/trends/<день>/digest.json. Ролики и обложки для просмотра на вкладке —
downloads/trends/<день>/<номер>.mp4|jpg (чужие файлы: отдаём как медиа, по строгому шаблону имени).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from trends import lib as formats_lib
from trends import night as formats_night

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work" / "trends"
DL = ROOT / "downloads" / "trends"
PROG = ROOT / "output" / "_work" / "_qa_progress"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}$")
_NAME = re.compile(r"(\d{5,25}|[\w-]{11})\.(mp4|jpg)$")            # номер ролика TikTok или YouTube
_lock = threading.Lock()
_cache: dict[str, tuple[float, dict, float]] = {}


def days() -> list[str]:
    try:
        return sorted((d.name for d in WORK.iterdir() if _DAY.match(d.name) and (d / "digest.json").is_file()), reverse=True)
    except OSError:
        return []


def media_file(rel: str) -> Path | None:
    """<день>/<номер>.mp4|jpg из папки чужих роликов — и ничего кроме."""
    day, _, name = rel.replace("\\", "/").partition("/")
    if not _DAY.match(day) or not _NAME.match(name):
        return None
    f = DL / day / name
    return f if f.is_file() else None


def _running() -> dict | None:
    """Идёт ли сбор прямо сейчас (этап из output/_work/_qa_progress/<pid>.json, свежее 2 мин)."""
    try:
        for f in PROG.glob("*.json"):
            if time.time() - f.stat().st_mtime < 120:
                j = json.loads(f.read_text(encoding="utf-8"))
                if str(j.get("stage") or "").startswith("тренды"):
                    return dict(stage=j.get("stage"), done=j.get("done"), total=j.get("total"))
    except (OSError, ValueError):
        pass
    return None


def _lib(sign=None) -> dict:
    """Форматы под наши продукты; сломанный library.json не должен уронить вкладку."""
    try:
        return dict(formats_lib.view(sign, media_file), nights=formats_night.recent(sign, media_file))
    except Exception as e:                                                  # noqa: BLE001
        return dict(products=[], formats=[], error=f"{type(e).__name__}: {e}"[:200])


def data(day: str = "", sign=None) -> dict:
    ds = days()
    day = day if day in ds else (ds[0] if ds else "")
    if not day:
        return dict(days=[], empty=True, running=_running(), lib=_lib(sign),
                    msg="Трендов ещё нет. Запуск: .venv\\Scripts\\python.exe make_trends.py")
    f = WORK / day / "digest.json"
    mt = f.stat().st_mtime
    with _lock:
        hit = _cache.get(day)
        if not hit or hit[0] != mt or time.time() - hit[2] > 43200:      # подписи ссылок на ролики живут 8 дней
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return dict(days=ds, empty=True, lib=_lib(sign), msg="дайджест не читается — пересобери: make_trends.py --skip-collect")
            for v in d.get("videos") or []:
                md = v.get("media_day")
                if not md or not _DAY.match(str(md)):
                    continue
                for key, ext in (("video", "mp4"), ("cover", "jpg")):
                    name = f"{v['item_id']}.{ext}"
                    if media_file(f"{md}/{name}"):
                        v[key] = sign("trv", md, name) if sign else f"/trv/{md}/{name}"
            _cache.clear()
            _cache[day] = hit = (mt, d, time.time())
    return dict(hit[1], days=ds, running=_running(), lib=_lib(sign))
