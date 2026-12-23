"""Ежедневный трекер трендов TikTok — один запуск на день (подробно: trends/README.md).

    .venv\\Scripts\\python.exe make_trends.py            собрать → разобрать топ-ролики → дайджест в Телеграм и на вкладку
    … make_trends.py --no-tg                            без Телеграма (только вкладка «📈 Тренды» на 8767)
    … make_trends.py --resend                           отправить дайджест за день ещё раз
    … make_trends.py --skip-collect                     не ходить в TikTok, пересобрать разбор/дайджест из базы
    … make_trends.py --max 4                            скачать и разобрать только 4 новых ролика (быстрая проверка)
    … make_trends.py --once                             для расписания: дайджест за день уже ушёл — ничего не делать;
                                                       собран, но не ушёл — только отправить
    … make_trends.py --apify                            + платный источник по нишам (нужен APIFY_TOKEN, см. apify_source.py)

Этапы и прогресс видны на дашборде (output/_work/_qa_progress/<pid>.json). Аккаунты TikTok не используются.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from trends import collect, digest, store                    # noqa: E402
from trends.common import WORK, config, done_progress, log, tick, utf8_stdout   # noqa: E402


def analyse(day: str) -> int:
    """Разбор чужих роликов — отдельным изолированным процессом (python -I), результат забираем из analysis.json."""
    w = WORK / day
    try:                                   # звук, подпись и лайки со страниц роликов могли дойти позже выбора — освежаем
        picked = json.loads((w / "picked.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    con = store.connect()
    for p in picked:
        m = con.execute("SELECT * FROM video_meta WHERE item_id=?", (str(p.get("item_id")),)).fetchone()
        if m:
            p.update({k: m[k] for k in m.keys() if k not in ("item_id", "fetched") and m[k] is not None})
    con.close()
    (w / "picked.json").write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")
    cfg = config()
    cmd = [sys.executable, "-I", str(ROOT / "trends" / "analyze.py"), "--day", day,
           "--ollama", cfg.get("local_llm") or "", "--prog", str(os.getpid())]
    tick("тренды: разбор роликов")
    try:
        r = subprocess.run(cmd, cwd=ROOT, timeout=1800, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        log("  разбор роликов: не уложился в 30 мин — пропущен")
        return 0
    for ln in (r.stdout or "").splitlines():
        if ln[:2].isdigit():
            log("  " + ln)
    try:
        res = json.loads((w / "analysis.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log(f"  разбор роликов не дал результата (код {r.returncode})")
        return 0
    con = store.connect()
    for a in res:
        con.execute("INSERT OR REPLACE INTO analysis VALUES(?,?,?,?,?)",
                    (a["item_id"], day, a.get("file") or "", a.get("source") or "", json.dumps(a, ensure_ascii=False)))
    con.commit()
    con.close()
    return len(res)


def main() -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="Ежедневный трекер трендов TikTok")
    ap.add_argument("--day", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--no-tg", action="store_true")
    ap.add_argument("--resend", action="store_true")
    ap.add_argument("--skip-collect", action="store_true")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--apify", action="store_true")
    ap.add_argument("--max", type=int, default=None, help="сколько новых роликов скачать и разобрать (по умолчанию из config.json)")
    ap.add_argument("--once", action="store_true", help="для расписания: не повторять то, что за день уже сделано")
    a = ap.parse_args()
    t0 = time.time()
    if a.once:                                             # расписание стартует в 5:00, 5:20 и 5:40 — вдруг связь оборвалась
        con = store.connect()
        row = con.execute("SELECT tg_mid FROM digests WHERE day=?", (a.day,)).fetchone()
        con.close()
        if row and row["tg_mid"]:
            log(f"по расписанию: дайджест за {a.day} уже отправлен — делать нечего")
            return 0
        a.skip_collect = a.skip_collect or bool(row)
    try:
        if not a.skip_collect:
            collect.main(a.day, not a.no_download, a.max)
        if a.apify:
            from trends import apify_source
            log("  " + str(apify_source.fetch(a.day, config()).get("msg", "Apify: готово")))
        n = analyse(a.day)
        log(f"  разобрано роликов: {n}")
        tick("тренды: дайджест")
        d = digest.build(a.day)
        digest.save(d)
        c = d["counts"]
        log(f"дайджест {a.day}: {c['hashtags']} хештегов, {c['videos']} роликов, с разбором {c['analysed']} "
            f"→ вкладка http://localhost:8767/trends")
        if not a.no_tg:
            r = digest.send(d, a.resend)
            log("  Телеграм: " + r["msg"])
        log(f"всего {time.time() - t0:.0f} с")
    except Exception:                                      # расписание идёт без окна — ошибку видно только в журнале
        log("ошибка:\n" + traceback.format_exc())
        return 1
    finally:
        done_progress()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
