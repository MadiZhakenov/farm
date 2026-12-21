"""Автосохранение проекта в git раз в день: commit + push на GitHub (юзер 21.12: «чтоб коммит и пуш сами раз в день»).

Запускает Планировщик Windows (задача «farm git backup», каждый день 23:30; пропустил — догонит при включении ПК).
    python git_backup.py            сохранить сейчас
    python git_backup.py --dry      только показать, что вошло бы

Защита:
- файлы с ключами/паролями не коммитятся: по имени (tg_bot.json, clickup.json, пароль дашборда, .env, …) и по
  содержимому добавленных строк (токены Телеграма, ClickUp, Google, GitHub, Anthropic, ElevenLabs);
- файлы > 50 МБ не коммитятся (GitHub не принимает > 100 МБ и ругается на > 50);
- такие файлы остаются как есть на диске, а в Телеграм приходит сообщение, что именно не вошло.
Ошибка отправки на GitHub — тоже сообщение в Телеграм; без проблем бот молчит.
Журнал — output/_work/git_backup.log, последний итог — output/_work/git_backup.json.

Второй шаг (юзер 21.12: «да, копируй на NAS раз в день») — рабочие записи дашборда, которых нет в git, одним zip на
NAS: \\\\192.168.11.87\\Madi\\_farm_archive\\_daily_state\\farm_state_<дата>.zip, хранятся последние 30 дней.
В zip: output/_work/*.json|txt|log|py|ps1|sh|md|csv (очередь, оценки тестов, журнал ссылок ClickUp, отметки
Телеграма, скрипты запуска), _projects/, _farm_jobs/, _archive_lists/, */test/info.json и output/_примеры/*/подпись.txt.
Ключи и пароли (tg_bot.json, clickup.json, dashboard_auth.json, пароль дашборда) на NAS НЕ копируются.
Восстановить: распаковать zip в папку farm (пути внутри — от корня farm).
    python git_backup.py --nas      только копия на NAS
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
LOG = WORK / "git_backup.log"
STATE = WORK / "git_backup.json"
NAS_STATE = Path(r"\\192.168.11.87\Madi\_farm_archive\_daily_state")
NAS_KEEP = 30
STATE_EXT = {".json", ".txt", ".log", ".py", ".ps1", ".sh", ".md", ".csv", ".jsonl", ".state"}
STATE_DIRS = ("_projects", "_farm_jobs", "_archive_lists")
NO_SECRET = {"tg_bot.json", "clickup.json", "dashboard_auth.json", "dashboard_password.txt"}
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GIT = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
MAX_MB = 50
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", LC_ALL="C.UTF-8")

SECRET_NAME = re.compile(r"(^|/)(\.env(\..*)?|credentials\.json|secrets?\.json|tg_bot\.json|clickup\.json|"
                         r"dashboard_password[^/]*|[^/]*\.(pem|key|pfx|p12))$", re.I)
SECRET_TEXT = re.compile(
    r"pk_[0-9]{5,}_[A-Z0-9]{10,}"                     # ClickUp
    r"|\b[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}"             # Телеграм-бот
    r"|AIza[0-9A-Za-z_-]{30,}"                         # Google
    r"|sk-ant-[A-Za-z0-9_-]{20,}"                      # Anthropic
    r"|\bsk_[a-f0-9]{30,}"                             # ElevenLabs
    r"|gh[pousr]_[A-Za-z0-9]{30,}"                     # GitHub
    r"|xox[abpr]-[A-Za-z0-9-]{20,}"                    # Slack
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def log(msg: str) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%d.%m.%Y %H:%M:%S ") + msg + "\n")
    print(msg)


def git(*args: str, timeout: float = 300, check: bool = True) -> str:
    for attempt in range(30):                                       # другой чат держит индекс — ждём до ~5 мин
        r = subprocess.run([GIT, "-c", "core.quotepath=false", *args], cwd=ROOT, env=ENV, capture_output=True, timeout=timeout,
                           creationflags=NO_WIN)
        err = r.stderr.decode("utf-8", "replace")
        if r.returncode and "index.lock" in err and attempt < 29:
            time.sleep(10)
            continue
        if check and r.returncode:
            raise RuntimeError(f"git {' '.join(args[:2])}: {err.strip()[-600:]}")
        return r.stdout.decode("utf-8", "replace")
    return ""


def notify(text: str) -> None:
    try:
        sys.path.insert(0, str(ROOT))
        import tg_notify
        c = tg_notify.conf() or {}
        if c.get("chat_id"):
            tg_notify.call("sendMessage", {"chat_id": c["chat_id"], "text": text})
    except Exception as e:                                          # Телеграм недоступен — хотя бы в журнал
        log(f"телеграм: {e}")


def staged() -> list[str]:
    out = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR")
    return [p for p in out.split("\0") if p]


def secret_hits(files: list[str]) -> dict[str, str]:
    hits = {}
    for p in files:
        if SECRET_NAME.search(p):
            hits[p] = "файл с ключом/паролем по имени"
    rest = [p for p in files if p not in hits]
    for i in range(0, len(rest), 200):
        diff = git("diff", "--cached", "-U0", "--no-color", "--", *rest[i:i + 200], timeout=600)
        cur = None
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                cur = line[6:]
            elif cur and line.startswith("+") and not line.startswith("+++") and SECRET_TEXT.search(line):
                hits.setdefault(cur, "в тексте похоже на ключ/токен")
    return hits


def state_files() -> list[Path]:
    out = [p for p in WORK.iterdir() if p.is_file() and p.suffix.lower() in STATE_EXT]
    for d in STATE_DIRS:
        if (WORK / d).is_dir():
            out += [p for p in (WORK / d).rglob("*") if p.is_file()]
    out += list(WORK.glob("*/test/info.json"))
    out += list((ROOT / "output" / "_примеры").glob("*/подпись.txt"))
    return [p for p in out if p.name.lower() not in NO_SECRET and not SECRET_NAME.search(p.name)
            and p.stat().st_size < 50e6]


def nas_state() -> str:
    """Zip рабочих записей → NAS; вернёт строку для журнала, при ошибке — исключение."""
    files = state_files()
    day = time.strftime("%Y-%m-%d")
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / f"farm_state_{day}.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in files:
                try:
                    zf.write(p, p.relative_to(ROOT).as_posix())
                except OSError:                                     # файл переписали на ходу — пропускаем
                    pass
        NAS_STATE.mkdir(parents=True, exist_ok=True)
        dst, part = NAS_STATE / z.name, NAS_STATE / (z.name + ".part")
        shutil.copyfile(z, part)
        if part.stat().st_size != z.stat().st_size:
            raise RuntimeError(f"NAS: размер копии не совпал ({part})")
        os.replace(part, dst)
        size = dst.stat().st_size
    old = sorted(NAS_STATE.glob("farm_state_*.zip"))[:-NAS_KEEP]
    for p in old:
        p.unlink(missing_ok=True)
    return f"NAS: {dst} — {len(files)} файлов, {size / 1e6:.1f} МБ" + (f", удалено старых {len(old)}" if old else "")


def main() -> int:
    dry = "--dry" in sys.argv
    if "--nas" in sys.argv:
        try:
            log(nas_state())
            return 0
        except Exception as e:
            log(f"ОШИБКА NAS: {e}")
            return 1
    t0 = time.time()
    res = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": False, "commit": None, "files": 0, "skipped": {}, "err": ""}
    try:
        branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
        git("add", "-A", timeout=900)
        files = staged()
        skipped = {}
        for p in files:
            try:
                mb = (ROOT / p).stat().st_size / 1e6
            except OSError:
                continue
            if mb > MAX_MB:
                skipped[p] = f"{mb:.0f} МБ — больше {MAX_MB} МБ"
        skipped.update(secret_hits([p for p in files if p not in skipped]))
        for p in sorted(skipped):
            git("reset", "-q", "--", p)
        files = staged()
        st = git("diff", "--cached", "--name-status", "--diff-filter=ACDMR")
        kinds = [l.split("\t", 1)[0][:1] for l in st.splitlines() if l.strip()]
        n_new, n_mod, n_del = kinds.count("A"), kinds.count("M") + kinds.count("R") + kinds.count("C"), kinds.count("D")
        res.update(files=len(kinds), skipped=skipped)
        if dry:
            git("reset", "-q")
            log(f"[dry] вошло бы {len(kinds)} (новых {n_new}, изменённых {n_mod}, удалённых {n_del}); не вошло: {skipped}")
            return 0
        if kinds:
            msg = (f"Автосохранение {time.strftime('%d.%m.%Y %H:%M')}: {len(kinds)} файлов "
                   f"(новых {n_new}, изменённых {n_mod}, удалённых {n_del})")
            names = [l.split("\t")[-1] for l in st.splitlines() if l.strip()]
            body = "\n".join(names[:60]) + (f"\n… и ещё {len(names) - 60}" if len(names) > 60 else "")
            git("commit", "-q", "-m", msg, "-m", body)
            res["commit"] = git("rev-parse", "--short", "HEAD").strip()
            log(f"commit {res['commit']}: {msg}")
        else:
            log("новых изменений нет")
        ahead = git("rev-list", "--count", f"origin/{branch}..HEAD", check=False).strip() or "?"
        if ahead != "0":
            err = ""
            for attempt in range(3):
                try:
                    git("push", "origin", branch, timeout=1200)
                    err = ""
                    break
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    err = str(e)
                    time.sleep(60)
            if err:
                raise RuntimeError(f"push не прошёл: {err}")
            log(f"push: {ahead} коммит(ов) → GitHub ({branch})")
        res["ok"] = True
        if skipped:
            notify("💾 Автосохранение farm: сохранено и отправлено на GitHub, но НЕ вошло (осталось только на ПК):\n"
                   + "\n".join(f"• {p} — {why}" for p, why in sorted(skipped.items())))
    except Exception as e:
        res["err"] = str(e)[-800:]
        log(f"ОШИБКА: {res['err']}")
        notify(f"⚠ Автосохранение farm не прошло: {res['err'][:600]}\nЖурнал: output/_work/git_backup.log")
    try:                                                            # рабочие записи дашборда → NAS (не зависит от git)
        res["nas"] = nas_state()
        log(res["nas"])
    except Exception as e:
        res["ok"], res["nas_err"] = False, str(e)[-600:]
        log(f"ОШИБКА NAS: {res['nas_err']}")
        notify(f"⚠ Копия рабочих записей farm на NAS не прошла: {res['nas_err'][:500]}\nЖурнал: output/_work/git_backup.log")
    res["sec"] = round(time.time() - t0, 1)
    WORK.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
