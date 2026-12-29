"""Вкладка «📁 Проекты» дашборда (юзер 19.12): все проекты списком; по нажатию — полное ТЗ (что спрашивали), документ ТЗ из
Google Docs текстом, переписка по проекту, тесты и отзывы, сдача на NAS, очередь, заметки Клода, скрипты, связанные проекты.

Откуда берётся:
- ТЗ и переписка — сообщения юзера в чатах Claude (~/.claude/projects/C--Users-user-Documents-GitHub-farm*/*.jsonl). Индекс
  сообщений дописывается по мере роста файлов (output/_work/_projects/msgs.json): первый проход ~10 с, дальше — миллисекунды.
  «POST-XXXX» в начале строки — начало ТЗ проекта XXXX (до следующего «POST-…»); сообщение, которое начинается с «XXXX …», —
  тоже ТЗ. Остальные сообщения, где встречается ID, — «переписка».
- ТЗ из ClickUp (юзер 23.12: с 21.12 ТЗ приходят задачами доски, а не сообщением в чат) — описание задачи POST-<ID> с
  вложениями; кэш output/_work/_projects/clickup/<ID>.json на 3 ч, недостающие для свежих проектов дочитываются в фоне.
- Google Docs по ссылке из ТЗ — текстом (export?format=txt), кэш output/_work/_projects/docs/ на сутки.
- Сдача — вкладка «Сдано» (progress_server.delivered), тесты — tests_tab, очередь — wait_queue.json, заметки — память Клода
  (memory/project-*.md), скрипты — *.py в корне с ID в имени.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
PDIR = WORK / "_projects"
IDX = PDIR / "msgs.json"
DOCS = PDIR / "docs"
TRS = Path.home() / ".claude" / "projects"
MEM = TRS / "C--Users-user-Documents-GitHub-farm" / "memory"
LOCK = threading.Lock()
STOP = {"1080", "1920", "1440", "1350", "2025", "2026", "2027", "3070", "8767", "8768", "4096", "1024", "2048",
        "1000", "1500", "2000", "2500", "3000", "4000", "5000"}                # разрешения, годы, порты, количества

_idx: dict | None = None
_seen: set = set()
_cache: dict = {"key": None, "tz": {}, "ment": {}}
_notes: dict = {"t": 0.0, "v": {}}
_docs_lock = threading.Lock()


# ---- индекс сообщений юзера -------------------------------------------------------------------------------------------
def _load() -> dict:
    global _idx, _seen
    if _idx is None:
        try:
            _idx = json.loads(IDX.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _idx = {"files": {}, "msgs": []}
        _seen = {(m["t"], m["q"][:160]) for m in _idx["msgs"]}
    return _idx


def _save() -> None:
    PDIR.mkdir(parents=True, exist_ok=True)
    tmp = IDX.with_suffix(".tmp")
    tmp.write_text(json.dumps(_idx, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, IDX)


def scan() -> int:
    """Дочитать новые строки историй чатов. → сколько новых сообщений юзера."""
    import claude_tab
    with LOCK:
        idx, new = _load(), 0
        for f in sorted(TRS.glob("C--Users-user-Documents-GitHub-farm*/*.jsonl")):
            key = f"{f.parent.name}/{f.name}"
            try:
                size = f.stat().st_size
            except OSError:
                continue
            off = idx["files"].get(key, 0)
            if size < off:                                 # файл переписали — читаем заново (повторы отсеются)
                off = 0
            if size == off:
                continue
            with open(f, "rb", buffering=1 << 22) as fh:
                fh.seek(off)
                pos = off
                for line in fh:
                    if not line.endswith(b"\n"):           # строку ещё дописывают — дочитаем в следующий раз
                        break
                    pos += len(line)
                    if b'"type":"user"' not in line or b'"tool_use_id"' in line:
                        continue
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    q = claude_tab._human(d)
                    if not q:
                        continue
                    t = d.get("timestamp") or ""
                    k = (t, q[:160])
                    if k in _seen:
                        continue
                    _seen.add(k)
                    idx["msgs"].append({"t": t, "s": f.stem, "q": q})
                    new += 1
            idx["files"][key] = pos
        if new:
            idx["msgs"].sort(key=lambda m: m["t"])
        _save()
        return new


def scan_loop() -> None:
    while True:
        try:
            scan()
        except Exception:                                   # pythonw: печатать некуда; следующий проход повторит
            pass
        time.sleep(60)


def msgs() -> list[dict]:
    with LOCK:
        return list(_load()["msgs"])


# ---- ТЗ и упоминания ------------------------------------------------------------------------------------------------
MARK = re.compile(r"POST[-\s]?(\d{4})(?!\d)", re.I)
ID_RE = re.compile(r"(?<![\d/=_.#%&?-])(\d{4})(?!\d)")
NAS_PATH = re.compile(r"\\\\192\.168\.")
HEAD = re.compile(r"\s*(?:POST[-\s]?)?(\d{4})(?=$|[\s.,:;—–-])", re.I)


def _segments(q: str) -> list[tuple[str, str]]:
    """Куски сообщения, которые являются ТЗ: [(ID, текст)]."""
    if q.startswith("Отзыв по тестам"):
        return []
    first = next((l for l in q.splitlines() if l.strip()), "")
    if len(set(ID_RE.findall(first))) >= 2:               # «2423, 2450, 2452 — дай…» — вопрос про несколько проектов
        return []
    marks = [m for m in MARK.finditer(q) if len(q[q.rfind("\n", 0, m.start()) + 1:m.start()].strip()) <= 20]
    if not marks:
        m = HEAD.match(q)
        if m and len(q) >= 60 and m.group(1) not in STOP and int(m.group(1)) >= 1200:
            return [(m.group(1), q.strip())]
        return []
    if len({m.group(1) for m in marks}) == 1:
        return [] if NAS_PATH.search(q) else [(marks[0].group(1), q.strip())]     # пути на NAS — про сдачу, не ТЗ
    out: dict[str, list[str]] = {}
    for i, m in enumerate(marks):
        a = 0 if i == 0 else m.start()
        b = marks[i + 1].start() if i + 1 < len(marks) else len(q)
        out.setdefault(m.group(1), []).append(q[a:b].strip())
    return [(k, "\n\n".join(v)) for k, v in out.items() if not NAS_PATH.search("".join(v))]


def index() -> tuple[dict, dict]:
    """ID → [ТЗ {t, s, text}], ID → [сообщения, где ID упомянут {t, s, q}] (без самих ТЗ)."""
    ms = msgs()
    key = (len(ms), ms[-1]["t"] if ms else "")
    if _cache["key"] == key:
        return _cache["tz"], _cache["ment"]
    tz: dict[str, list] = {}
    ment: dict[str, list] = {}
    for m in ms:
        segs = _segments(m["q"])
        for k, text in segs:
            tz.setdefault(k, []).append({"t": m["t"], "s": m["s"], "text": text})
        used = {k for k, _ in segs}
        for k in set(ID_RE.findall(m["q"])) - used - STOP:
            ment.setdefault(k, []).append(m)
    _cache.update(key=key, tz=tz, ment=ment)
    return tz, ment


# ---- ТЗ из ClickUp ---------------------------------------------------------------------------------------------------
CUD = PDIR / "clickup"
_cu_all: dict = {"key": None, "v": {}}
_cu_busy = threading.Lock()


def cu_tz(pid: str, fresh: bool = False) -> dict | None:
    """ТЗ из задачи ClickUp POST-<ID>: {t, name, url, status, text, docs}. Нет задачи — None. Кэш на диске на 3 ч."""
    f = CUD / f"{pid}.json"
    old = None
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
        if not fresh and time.time() - f.stat().st_mtime < 3 * 3600:
            return old or None
    except (OSError, ValueError):
        pass
    import clickup_api
    import tasks_tab
    if not clickup_api.cfg().get("token"):
        return old or None
    v = tasks_tab.one("POST-" + pid, fresh)
    if v.get("ok"):
        desc = (v.get("desc") or "").replace("\\_", "_").replace("\\-", "-").strip()
        desc = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)",                    # markdown-ссылка → просто ссылка
                      lambda m: m.group(2) if m.group(1).strip() == m.group(2) else f"{m.group(1)} {m.group(2)}", desc)
        att = "\n".join(f"📎 {a['title']} — {a['url']}" for a in v.get("att") or [])
        new = dict(t=v.get("created") or 0.0, name=v.get("name") or "", url=v.get("url") or "", status=v.get("status") or "",
                   text=f"POST-{pid} — {v.get('name') or ''}\n\n{desc or '(без описания)'}" + (f"\n\n{att}" if att else ""),
                   docs=v.get("docs") or [])
    elif any(x in str(v.get("err")) for x in ("OAUTH_027", "404", "ITEM_013", "not found")):
        new = {}
    else:
        return old or None
    CUD.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)
    return new or None


def cu_cached() -> dict[str, dict]:
    """Все ТЗ ClickUp из кэша (без запросов): ID → запись."""
    try:
        fs = sorted(CUD.glob("*.json"))
        key = tuple((x.name, x.stat().st_mtime) for x in fs)
    except OSError:
        return {}
    if _cu_all["key"] != key:
        v = {}
        for x in fs:
            try:
                d = json.loads(x.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d:
                v[x.stem] = d
        _cu_all.update(key=key, v=v)
    return _cu_all["v"]


def cu_prefetch(pids: list[str]) -> None:
    """Дочитать в фоне ТЗ ClickUp, которых ещё нет в кэше (до 30 задач за проход, ClickUp даёт 100 запросов/мин)."""
    if not pids or not _cu_busy.acquire(blocking=False):
        return

    def run():
        try:
            for pid in pids[:30]:
                try:
                    cu_tz(pid)
                except Exception:                           # сеть/ClickUp — повторим на следующем проходе
                    pass
        finally:
            _cu_busy.release()
    threading.Thread(target=run, daemon=True).start()


def _cu_entry(c: dict) -> dict:
    """Запись ClickUp → как ТЗ из чата для сводки (t — ISO, как у сообщений)."""
    return {"t": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(c.get("t") or 0)), "s": "", "text": c.get("text") or "",
            "cu": True}


# ---- Google Docs из ТЗ ----------------------------------------------------------------------------------------------
GDOC = re.compile(r"docs\.google\.com/document/d/([\w-]{20,})")


def doc_text(did: str, fresh: bool = False) -> dict:
    """Текст Google-документа (доступ «по ссылке»). Кэш на сутки."""
    DOCS.mkdir(parents=True, exist_ok=True)
    f = DOCS / f"{did}.txt"
    err = DOCS / f"{did}.err"
    with _docs_lock:
        if f.exists() and not fresh and time.time() - f.stat().st_mtime < 86400:
            return {"ok": True, "text": f.read_text(encoding="utf-8"), "t": f.stat().st_mtime}
        if err.exists() and not fresh and time.time() - err.stat().st_mtime < 1800 and not f.exists():
            return {"ok": False, "err": err.read_text(encoding="utf-8")}
        try:
            r = requests.get(f"https://docs.google.com/document/d/{did}/export?format=txt", timeout=15)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("text/plain"):
                text = r.content.decode("utf-8-sig", "replace").replace("\r\n", "\n").strip()
                f.write_text(text, encoding="utf-8")
                err.unlink(missing_ok=True)
                return {"ok": True, "text": text, "t": time.time()}
            msg = "документ закрыт (нет доступа по ссылке)" if "accounts.google" in r.url else f"Google ответил {r.status_code}"
        except requests.RequestException as ex:
            msg = f"не скачался: {type(ex).__name__}"
        if f.exists():                                      # старая копия лучше, чем ничего
            return {"ok": True, "text": f.read_text(encoding="utf-8"), "t": f.stat().st_mtime, "stale": msg}
        err.write_text(msg, encoding="utf-8")
        return {"ok": False, "err": msg}


# ---- заметки Клода (память) -----------------------------------------------------------------------------------------
def notes() -> dict[str, list[dict]]:
    """ID → [{name, desc, body}] из memory/project-*.md (ID в имени файла, иначе первый ID в описании)."""
    if time.time() - _notes["t"] < 60:
        return _notes["v"]
    out: dict[str, list] = {}
    for f in sorted(MEM.glob("project-*.md")):
        try:
            s = f.read_text(encoding="utf-8")
        except OSError:
            continue
        m = re.match(r"---\n(.*?)\n---\n?(.*)", s, re.S)
        head, body = (m.group(1), m.group(2)) if m else ("", s)
        desc = (re.search(r"^description:\s*(.*)$", head, re.M) or [None, ""])[1].strip()
        house = re.search(r"night|evening|queue-\d+$|cleanup|disk|pc-|ram", f.stem) and not re.search(r"queue-\d{4}-\d{4}", f.stem)
        ids = ((re.findall(r"(?<!\d)(\d{4})(?!\d)", f.stem) if not house else []) or re.findall(r"POST[-\s]?(\d{4})(?!\d)", desc)[:1]
               or re.findall(r"^\W*(\d{4})(?!\d)", desc)[:1])
        for k in dict.fromkeys(ids):
            if k not in STOP:
                out.setdefault(k, []).append({"name": f.stem, "desc": desc, "body": body.strip()})
    _notes.update(t=time.time(), v=out)
    return out


def scripts(pid: str) -> list[str]:
    rx = re.compile(rf"(?<!\d){pid}(?!\d)")
    return sorted(f.name for f in ROOT.glob("*.py") if rx.search(f.stem))


# ---- продукт (клиент) ------------------------------------------------------------------------------------------------
PRODUCTS = [
    (r"june.?s.?journey|\bjj\b", "June’s Journey"), (r"bandle", "Bandle"), (r"inspoy", "Inspoy"),
    (r"one.?state", "OneState"), (r"matr[eyj]?[oe]?shk|матр[её]шк", "Матрёшка"), (r"date.?my.?age", "DateMyAge"),
    (r"vibe.?city", "Vibe City"), (r"kolibri|\bibt\b", "Kolibri (IBT)"), (r"gains", "Gains"), (r"dramifly", "Dramifly"),
    (r"nixly", "Nixly"), (r"skinive", "Skinive"), (r"essenherb", "ESSENHERB"), (r"drops", "Drops"),
    (r"nextale", "Nextale"), (r"yandex|яндекс|es_ya", "Яндекс"), (r"harbor", "Harbor Gateway"),
    (r"global.?work", "Global Work"), (r"millie", "Millie Moon"), (r"polymarket|полимаркет", "Polymarket"),
    (r"cozy", "Cozy Home"), (r"magic.?sort", "Magic Sort"), (r"uno\b", "UNO"), (r"trade.?alpha", "Trade Alpha"),
    (r"polyalert", "Polymarket"), (r"reachify", "Nixly"),
]
_PR = [(re.compile(r, re.I), n) for r, n in PRODUCTS]


def product(*texts: str) -> str:
    for t in texts:
        if not t:
            continue
        best = min(((m.start(), n) for rx, n in _PR if (m := rx.search(t))), default=None)
        if best:
            return best[1]
    return ""


# ---- сборка списка и карточки -----------------------------------------------------------------------------------------
def _ts(iso: str) -> float:
    import calendar
    try:
        return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0.0


def _chat_names() -> dict[str, dict]:
    """id истории (cli) → {title, id чата в приложении, открыт ли во вкладке «Клод»}."""
    import claude_tab
    out = {}
    live = {c["cli"] for c in claude_tab.chats()}
    for f in claude_tab.DATA.glob("*/claude-code-sessions/*/*/local_*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sid = d.get("cliSessionId")
        if sid:
            out[sid] = {"title": d.get("title") or "", "id": d.get("sessionId") or f.stem, "live": sid in live}
    return out


def _strip_id(s: str, pid: str) -> str:
    s = re.sub(rf"^[\s\"'«]*(?:Тесты\s+[\d.]+\s*—\s*)?(?:POST[-\s]?)?{pid}\w*\s*[·:—–-]?\s*", "", s or "", flags=re.I)
    return s.strip().strip('"').strip()


def _plain(x: str) -> bool:
    """Строка годится в название: не ссылка, не путь к файлу, не одни цифры/количества."""
    return (2 < len(x) <= 90 and not re.search(r"https?://|[A-Za-z]:\\|\\\\", x)
            and not re.fullmatch(r"[\d\s/+×x.,]+(?:инст\w*|ig|tt|yt|с|сек)?", x, re.I))


def _tz_title(text: str, pid: str) -> tuple[str, bool]:
    """Короткое название из ТЗ: остаток строки с ID (надёжно) или первая содержательная строка после неё."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, l in enumerate(lines):
        k = l.upper().find("POST")
        if not re.search(rf"(?<!\d){pid}(?!\d)", l):
            continue
        rest = _strip_id(l[k:] if k >= 0 else l, pid)
        if _plain(rest):
            return rest, len(rest) >= 12
        for x in lines[i + 1:i + 4]:
            if _plain(x) and len(x) <= 70:
                return x, False
        break
    return "", False


def _counts(folders: list[dict]) -> str:
    by: dict[str, int] = {}
    for f in folders:
        m = re.search(r"_(TT|YT|IG|INSTA)(?=_|$)", f["name"], re.I)
        k = m.group(1).upper() if m else ("кар." if (f.get("kind") == "карусели" or re.search(r"carous|car_", f["name"], re.I)) else "шт.")
        n = f.get("target") or 0
        if f.get("state") not in ("gone", "taken", "missing", "count"):
            n = round(f.get("peak") or f.get("done") or 0) or n
        by[k] = by.get(k, 0) + int(n)
    return " + ".join(f"{n} {k}" for k, n in by.items() if n)


DONE_ST = {"ok", "taken", "gone"}
PROB_ST = {"short", "less", "bad", "missing"}


def build(dlv: dict, tsets: list[dict], queue: dict) -> dict[str, dict]:
    """Все проекты: ID → сводка (без тяжёлых полей)."""
    tz, ment = index()
    cus = cu_cached()
    nt = notes()
    reps: dict[str, list] = {}
    for p in dlv.get("projects", []):
        if p.get("id") and not p["dir"].startswith("_"):
            reps.setdefault(p["id"], []).append(p)
    oth = {o["id"]: o for o in dlv.get("others", []) if re.fullmatch(r"\d{4}", o["id"])}
    tests = {}
    for s in tsets:
        m = re.match(r"\d{4}", s["id"])
        if m:
            tests.setdefault(m.group(0), s)                  # свежие первыми
    qs: dict[str, dict] = {}
    for it in queue.get("items", []):
        m = re.match(r"\d{4}", it["id"])
        if m:
            qs.setdefault(m.group(0), it)
    ids = set(tz) | set(reps) | set(tests) | set(qs) | set(nt) | set(oth)
    out = {}
    for pid in ids - STOP:
        rp = sorted(reps.get(pid, []), key=lambda p: -p["at"])
        ts, tq, notes_ = tests.get(pid), qs.get(pid), nt.get(pid, [])
        tzl = ([_cu_entry(cus[pid])] if pid in cus else []) + tz.get(pid, [])
        title = ""
        for cand in ([rp[0]["title"]] if rp else []) + ([ts["title"]] if ts else []) + ([tq["title"]] if tq else []):
            title = _strip_id(cand, pid)
            if title:
                break
        tzt, strong = _tz_title(tzl[0]["text"], pid) if tzl else ("", False)
        if not title and strong:
            title = tzt
        if not title and notes_:
            title = re.split(r"(?<=[a-zа-я)])[;.] ", _strip_id(notes_[0]["desc"], pid))[0][:110]
        title = title or tzt
        folders = [f for p in rp for f in p["folders"]] + (oth[pid]["folders"] if pid in oth else [])
        t_tz = _ts(tzl[0]["t"]) if tzl else 0.0
        t_last_tz = _ts(tzl[-1]["t"]) if tzl else 0.0
        dl_at = rp[0]["at"] if rp else (oth[pid]["at"] if pid in oth else 0.0)
        mts = [_ts(m["t"]) for m in ment.get(pid, [])[-1:]]
        last = max([t_last_tz, dl_at, ts["t"] if ts else 0.0] + mts)
        # состояние: сдача → очередь → тесты → ТЗ
        st, cls, sub = "ТЗ получено", "none", ""
        states = {f["state"] for f in folders}
        if rp or pid in oth:
            order = ["missing", "bad", "short", "less", "nodrive", "writing", "building", "count", "gone", "taken", "ok"]
            worst = min(states, key=lambda x: order.index(x) if x in order else 0) if states else "ok"
            if worst in PROB_ST:
                st, cls = "сдан с проблемой", "bad"
            elif worst == "nodrive":
                st, cls = "сдан · IG не на Google Drive", "warn"
            elif worst == "building":
                st, cls = "собирается", "wait"
            elif worst == "writing":
                st, cls = "копируется на NAS", "wait"
            elif worst == "count":
                st, cls = "сдан · считаю NAS", "wait"
            elif rp and rp[0].get("state") == "check":         # автопроверка перед «сдано» (29.12, check_tab.py)
                st, cls = "сдан · Клод проверяет файлы", "wait"
            elif rp and rp[0].get("state") == "checkbad":
                st, cls = "проверка нашла брак", "bad"
            else:
                st, cls = "сдан", "ok"
            if t_last_tz > dl_at + 3600:
                st, cls, sub = "новое ТЗ после сдачи", "wait", "добор/повтор"
        if tq:                                            # в очереди (сданное очередь не отдаёт) — остаток/добор ещё впереди
            if rp or pid in oth:
                sub = "часть сдана"
            st, cls = {"идёт": ("в очереди · идёт", "wait"), "остановлена": ("очередь остановлена", "warn")}.get(
                tq.get("status"), ("в очереди", "wait"))
        if cls == "none" and ts:
            st, cls = {"yes": ("тесты одобрены", "wait"), "no": ("тесты: переделать", "warn")}.get(ts.get("verdict"), ("тесты ждут оценки", "warn"))
        if cls == "none" and any("DONE" in n["desc"] or "DONE" in n["body"][:400] for n in notes_):
            st, cls, sub = "сдан", "ok", "по заметкам"
        elif cls == "none" and not tzl:
            st = "старый проект" if notes_ else "упоминается в чатах"
        if cls != "ok" and last and time.time() - last > 14 * 86400 and st not in ("старый проект", "упоминается в чатах"):
            st, cls, sub = "старый проект", "none", st              # 2+ недели тишины: не «в работе», а архив (что было — в подписи)
        snip = ""
        if tzl:
            snip = re.sub(r"\s+", " ", re.sub(rf"^\s*(?:POST[-\s]?)?{pid}\s*[—–-]?\s*", "", tzl[0]["text"], flags=re.I))[:220]
        out[pid] = dict(
            id=pid, title=title or f"Проект {pid}", status=st, cls=cls, sub=sub,
            product=product(" ".join(f["name"] for f in folders), title, tzl[0]["text"][:400] if tzl else "",
                            notes_[0]["desc"] if notes_ else ""),
            t_tz=t_tz, t_dl=dl_at, last=last or (min((_ts(m["t"]) for m in ment.get(pid, [])), default=0.0)),
            count=_counts(folders), snip=snip, n_tz=len(tzl), n_msg=len(ment.get(pid, [])),
            tests=bool(ts), queue=bool(tq), notes=len(notes_))
    # свежие проекты (неделя) без ТЗ ClickUp в кэше — дочитать в фоне; появятся на следующем обновлении списка
    fresh_ids = sorted((k for k, v in out.items() if k not in cus and not (CUD / f"{k}.json").exists()
                        and v["last"] and time.time() - v["last"] < 7 * 86400 and int(k) >= 2400), reverse=True)
    cu_prefetch(fresh_ids)
    return out


def search(projects: dict[str, dict], q: str) -> list[str]:
    """ID проектов, где q есть в названии, ТЗ, документе ТЗ (из кэша), переписке или заметках."""
    q = q.strip().lower()
    if not q:
        return list(projects)
    tz, ment = index()
    nt = notes()
    hit = []
    for pid, p in projects.items():
        hay = [pid, p["title"], p["product"], p["status"]]
        cu = cu_cached().get(pid)
        for x in ([{"text": cu.get("text") or ""}] if cu else []) + tz.get(pid, []):
            hay.append(x["text"])
            for did in GDOC.findall(x["text"]):
                f = DOCS / f"{did}.txt"
                if f.exists():
                    hay.append(f.read_text(encoding="utf-8", errors="replace"))
        hay += [m["q"] for m in ment.get(pid, [])]
        hay += [n["desc"] + "\n" + n["body"] for n in nt.get(pid, [])]
        if any(q in h.lower() for h in hay):
            hit.append(pid)
    return hit


def detail(pid: str, base: dict | None, dlv: dict, tsets: list[dict], queue: dict, review: dict, fresh: bool = False) -> dict:
    tz, ment = index()
    names = _chat_names()

    def chat(s: str) -> dict:
        c = names.get(s) or {}
        return {"chat": c.get("title") or "чат без названия", "cid": c.get("id") if c.get("live") else ""}

    tzl = []
    cu = cu_tz(pid, fresh)
    if cu:
        tzl.append(dict(t=cu.get("t") or 0.0, text=cu.get("text") or "", docs=cu.get("docs") or [], chat="ClickUp", cid="",
                        src="cu", url=cu.get("url") or ""))
    for x in tz.get(pid, []):
        docs = []
        for did in dict.fromkeys(GDOC.findall(x["text"])):
            d = doc_text(did, fresh)
            docs.append(dict(url=f"https://docs.google.com/document/d/{did}/edit", **d))
        tzl.append(dict(t=_ts(x["t"]), text=x["text"], docs=docs, **chat(x["s"])))
    tz_t = {x["t"] for x in tz.get(pid, [])}
    ml = [dict(t=_ts(m["t"]), text=m["q"][:6000], cut=len(m["q"]) > 6000,
               kind="отзыв с вкладки «Тесты»" if m["q"].startswith("Отзыв по тестам") else "", **chat(m["s"]))
          for m in ment.get(pid, []) if m["t"] not in tz_t]
    reps = sorted((p for p in dlv.get("projects", []) if p.get("id") == pid and not p["dir"].startswith("_")), key=lambda p: -p["at"])
    oth = next((o for o in dlv.get("others", []) if o["id"] == pid), None)
    sets = [s for s in tsets if re.match(r"\d{4}", s["id"]) and s["id"][:4] == pid]
    tests = []
    for s in sets:
        r = review.get(s["id"]) or {}
        tests.append(dict(id=s["id"], title=s["title"], t=s["t"], n_vid=s["n_vid"], n_car=s["n_car"], verdict=r.get("verdict") or "",
                          comment=r.get("comment") or "", up=s["up"], down=s["down"],
                          marks=[dict(k=k[4:] if k.startswith("car:") else k, v=m.get("v") or "", c=m.get("c") or "")
                                 for k, m in (r.get("items") or {}).items() if m.get("v") or (m.get("c") or "").strip()],
                          sent=[x.get("t") for x in r.get("sent") or []]))
    q = [dict(id=it["id"], title=it["title"], status=it.get("status"), detail=it.get("detail", ""), left=it.get("left", ""),
              done=it.get("done", 0), total=it.get("total", 0)) for it in queue.get("items", []) if it["id"][:4] == pid]
    known = set((base or {}).keys())
    rel_src = " ".join([x["text"] for x in tzl] + [(base or {}).get(pid, {}).get("title", "")])
    related = [k for k in dict.fromkeys(ID_RE.findall(rel_src)) if k != pid and k in known]
    related = [dict(id=k, title=base[k]["title"], status=base[k]["status"], cls=base[k]["cls"]) for k in related][:12]
    tl = []
    for x in tzl:
        tl.append(dict(t=x["t"], what="ТЗ" if not tl else "ещё ТЗ / дополнение"))
    for s in tests:
        tl.append(dict(t=s["t"], what=f"тесты {s['id']}"))
        for st in s["sent"]:
            tl.append(dict(t=st, what=f"отзыв по тестам {s['id']}"))
    for p in reps:
        tl.append(dict(t=p["at"], what="сдача: " + (_counts(p["folders"]) or p["dir"])))
    tl.sort(key=lambda x: x["t"])
    return dict(
        id=pid, summary=(base or {}).get(pid), tz=tzl, msgs=ml[-80:], n_msgs=len(ml), timeline=tl, tests=tests, queue=q,
        delivered=[dict(dir=p["dir"], title=p["title"], at=p["at"], state=p["state"], samples=p.get("samples", 0),
                        folders=[dict(name=f["name"], path=f["path"], state=f["state"], target=f.get("target"),
                                      n=round(f.get("peak") or f.get("done") or 0), kind=f.get("kind", ""), extra=f.get("extra", False))
                                 for f in p["folders"]]) for p in reps],
        nas_other=[dict(name=f["name"], path=f["path"], state=f["state"], target=f.get("target"),
                        n=round(f.get("peak") or f.get("done") or 0)) for f in (oth["folders"] if oth else [])],
        notes=notes().get(pid, []), scripts=scripts(pid), related=related)
