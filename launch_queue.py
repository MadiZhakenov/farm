"""Общая кнопка «Начать всё»: проекты из output/_work/launch_jobs.json по очереди сверху вниз.
Следующий стартует, только когда предыдущий выполнен полностью (done >= total); недоделанный — очередь стоит.
Проекты с полем blocked пропускаются (их нельзя запустить без меня)."""
import json, os, subprocess, sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent
PY = str(ROOT / ".venv/Scripts/python.exe"); ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def done(j): return sum(len([f for f in (ROOT / "output" / d).glob("*.mp4") if ".part" not in f.name])
                        for d in j["dirs"] if (ROOT / "output" / d).exists())
jobs = json.loads((ROOT / "output/_work/launch_jobs.json").read_text(encoding="utf-8"))
for j in jobs:
    if j.get("blocked"): log(j["id"], "пропуск: нужен я"); continue
    if done(j) >= j["total"]: log(j["id"], "уже готов"); continue
    log("старт", j["id"]); subprocess.run([PY, "-u", str(ROOT / j["run"])], cwd=ROOT, env=ENV)
    d = done(j)
    if d < j["total"]:
        log(j["id"], f"не доделан ({d}/{j['total']}) — очередь остановлена, дальше не иду"); sys.exit(1)
    log(j["id"], "готов полностью")
log("очередь выполнена")
