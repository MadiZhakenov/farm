"""Ежедневный трекер трендов — один запуск на день (подробно: trends/README.md).

С 24.12: сначала ночной поиск популярного под наши продукты (trends/find.py) → разбор → сводка в Телеграм и на вкладку «Новое»,
потом, уже без скачивания и Телеграма, общий топ Creative Center.

    .venv\\Scripts\\python.exe make_trends.py            собрать → разобрать топ-ролики → дайджест в Телеграм и на вкладку
    … make_trends.py --no-tg                            без Телеграма (только вкладка «📈 Тренды» на 8767)
    … make_trends.py --resend                           отправить дайджест за день ещё раз
    … make_trends.py --skip-collect                     не ходить в TikTok, пересобрать разбор/дайджест из базы
    … make_trends.py --max 4                            скачать и разобрать только 4 новых ролика (быстрая проверка)
    … make_trends.py --once                             для расписания: дайджест за день уже ушёл — ничего не делать;
                                                       собран, но не ушёл — только отправить
    … make_trends.py --night                            только ночной поиск и сводка, без общего топа
    … make_trends.py --apify                            + платный источник по нишам (нужен APIFY_TOKEN, см. apify_source.py)

Этапы и прогресс видны на дашборде (output/_work/_qa_progress/<pid>.json). Аккаунты TikTok не используются.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from trends import collect, digest, find, lib, night, store                    # noqa: E402
from trends.common import WORK, config, done_progress, log, tick, utf8_stdout   # noqa: E402


def ours(day: str, a) -> bool:
    """Ночной поиск под наши продукты: слова → отбор → скачивание → разбор → сводка. True — сводка готова."""
    w = WORK / day
    stat = {}
    if not a.skip_collect or not (w / "night_picked.json").is_file():
        stat = find.search(day)
        if not stat["seen"]:
            log("  ночной поиск ничего не увидел (нет связи?) — сводку не отправляю, попробую при следующем запуске")
            return False
        w.mkdir(parents=True, exist_ok=True)
        got = find.fetch(day, find.pick(a.max or config()["max_download"]))
        have = {v["id"] for v in got}
        got = [v for v in lib.read(w / "night_picked.json", []) if v["id"] not in have] + got
        lib.save(w / "night_picked.json", got)
        log(f"  отобрано и скачано: {len(have)} → downloads/trends/{day}/")
    try:                                                   # просмотры роликов из библиотеки форматов → рост за день
        tick("тренды: цифры форматов")
        lib.refresh()
    except Exception:
        log("библиотека форматов не обновилась:\n" + traceback.format_exc())
    picked = lib.read(w / "night_picked.json", [])
    cmd = [sys.executable, "-I", str(ROOT / "trends" / "analyze.py"), "--day", day, "--list", "night_", "--cpu",
           "--prog", str(os.getpid())]                    # видеокарту не трогаем: 24.12 разбор совпал с партией → синий экран 0x119
    tick("тренды: разбор найденного")
    try:
        r = subprocess.run(cmd, cwd=ROOT, timeout=1500, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))     # партии важнее
        for ln in (r.stdout or "").splitlines():
            if ln[:2].isdigit():
                log("  " + ln)
    except subprocess.TimeoutExpired:
        log("  разбор не уложился в 25 мин — сводка без идей")
    d = night.build(day, picked, stat)
    log(f"  новое под продукты: {len(d['clips'])} роликов, звуков-повторов {len(d['sounds'])}")
    if not a.no_tg and d["clips"]:
        import tg_notify
        r = digest.send(d, a.resend, night.text(d, getattr(tg_notify, "SITE", "")))
        log("  Телеграм: " + r["msg"])
    return True


def main() -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="Ежедневный трекер трендов TikTok")
    ap.add_argument("--day", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--no-tg", action="store_true")
    ap.add_argument("--resend", action="store_true")
    ap.add_argument("--skip-collect", action="store_true")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--apify", action="store_true")
    ap.add_argument("--night", action="store_true", help="только ночной поиск под наши продукты и сводка")
    ap.add_argument("--max", type=int, default=None, help="сколько новых роликов скачать и разобрать (по умолчанию из config.json)")
    ap.add_argument("--once", action="store_true", help="для расписания: не повторять то, что за день уже сделано")
    a = ap.parse_args()
    t0 = time.time()
    if a.once:                                             # расписание стартует в 5:00, 5:20 и 5:40 — вдруг связь оборвалась
        con = store.connect()
        row = con.execute("SELECT tg_mid FROM digests WHERE day=?", (a.day,)).fetchone()
        con.close()
        if row and row["tg_mid"]:
            log(f"по расписанию: сводка за {a.day} уже отправлена — делать нечего")
            return 0
    try:
        ok = ours(a.day, a)
        if a.night:
            return 0 if ok else 1
        if not a.skip_collect:                             # общий топ — реклама брендов: только цифры, без скачивания и разбора
            collect.main(a.day, False, a.max)
        if a.apify:
            from trends import apify_source
            log("  " + str(apify_source.fetch(a.day, config()).get("msg", "Apify: готово")))
        tick("тренды: дайджест")
        d = digest.build(a.day)
        digest.save(d)
        c = d["counts"]
        log(f"дайджест {a.day}: {c['hashtags']} хештегов, {c['videos']} роликов, с разбором {c['analysed']} "
            f"→ вкладка http://localhost:8767/trends")
        log(f"всего {time.time() - t0:.0f} с")
    except Exception:                                      # расписание идёт без окна — ошибку видно только в журнале
        log("ошибка:\n" + traceback.format_exc())
        return 1
    finally:
        done_progress()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
