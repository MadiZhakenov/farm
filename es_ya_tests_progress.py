"""Яндекс «ES YA»: прогресс тестов 48 концепций на дашборде 8767 (+ обновление страницы проверки при каждом новом ролике).
Пишет output/_work/_qa_progress/<pid>.json: stage / done / total. Ролик засчитан, когда файл дописан (ffprobe видит длительность)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "output" / "_work" / "review_es_ya"))
W = ROOT / "output" / "_work"
T = W / "es_ya" / "tests"
PF = W / "_qa_progress" / f"{os.getpid()}.json"
FIRST = {1: "1_trailer.mp4", 2: "2_news.mp4", 9: "3_game.mp4", 14: "4_diploma.mp4", 34: "5_guess.mp4", 28: "6_speedrun.mp4"}
TOTAL = 48
_ok: dict = {}


def ready(p: Path) -> bool:
    try:
        st = p.stat()
    except OSError:
        return False
    if time.time() - st.st_mtime < 8:
        return False
    key = (p, st.st_size, st.st_mtime)
    if key not in _ok:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True)
        try:
            _ok[key] = float(r.stdout.strip()) > 5
        except ValueError:
            _ok[key] = False
    return _ok[key]


def video(n: int) -> Path | None:
    if n in FIRST:
        p = T / FIRST[n]
        return p if p.exists() else None
    c = sorted(T.glob(f"{n:02d}_*.mp4"))
    return c[0] if c else None


def main():
    PF.parent.mkdir(parents=True, exist_ok=True)
    seen, t0, last = set(), time.time(), ""
    while True:
        done = {n for n in range(1, TOTAL + 1) if (v := video(n)) and ready(v)}
        if done != seen:
            new = sorted(done - seen)
            if new:
                last = ", ".join(f"№{n}" for n in new[-3:])
            seen = done
            subprocess.run([sys.executable, str(W / "review_es_ya" / "make_review.py")], capture_output=True)
        wait = [n for n in range(1, TOTAL + 1) if n not in done]
        stage = (f"Яндекс ES YA · тесты концепций: {len(done)} из {TOTAL}" + (f" · последние: {last}" if last else "")
                 + (f" · ждём: {' '.join(map(str, wait[:16]))}{' …' if len(wait) > 16 else ''}" if wait else " · все готовы"))
        PF.write_text(json.dumps({"stage": stage, "done": len(done), "total": TOTAL, "started": t0}, ensure_ascii=False),
                      encoding="utf-8")
        if not wait:
            time.sleep(60)
            PF.unlink(missing_ok=True)
            return
        time.sleep(10)


if __name__ == "__main__":
    main()
