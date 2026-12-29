"""Вкладка «🔔 События» (юзер 29.12: «вкладку события… где абсолютно события будем записывать») и что из них слать уведомлением.

Один поток сервера раз в 2–20 с сравнивает, что изменилось с прошлого раза, и пишет строку в журнал:
  answer — чат закончил ответ;                    ask  — вопрос чата, партия ждёт запуска, брак ждёт решения;
  task   — задачи ClickUp: новая, сменила статус; test — тесты: чат проверяет, выданы;
  batch  — сборка: началась, готова, встала;      done — сдачи: появилась, проверена, сдана, альбом в Телеграме;
  bad    — брак, сбои, NAS, место на диске;       me   — что сделал юзер (сообщения, решения, отзывы);
  sys    — сайт, ПК, ноутбук, автокоммит, бот.
Журнал: output/_work/_events/ГГГГ-ММ.jsonl, прошлое состояние: _events/state.json (после перезапуска ничего не теряется и не
повторяется). Уведомления — webpush.py; какие виды слать, юзер выбирает на вкладке.
Своё событие из скрипта:  python events_tab.py add <вид> "заголовок" ["подробности"] [--url /tests#2675]
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

import psutil

import webpush

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
DIR = WORK / "_events"
KEEP = 6000                                                # столько последних держим в памяти для страницы и поиска
LOCK = threading.RLock()
S = None                                                   # модуль progress_server
EV: deque = deque(maxlen=KEEP)
_ST: dict = {"d": None, "dirty": False}
_IDS: dict = {"n": 0}
HERE: dict = {}                                            # чат, открытый сейчас на экране → когда видели
# вид: (название, слать ли уведомление сразу после включения). Тесты и сдачи уже приходят в Телеграм — чтобы не дважды
KINDS = {"answer": ("Клод ответил", True), "ask": ("Нужно твоё решение", True), "bad": ("Сбои и брак", True), "task": ("Задачи ClickUp", True),
         "test": ("Тесты", False), "done": ("Сдачи", False), "batch": ("Сборка", False), "me": ("Твои действия", None), "sys": ("Система", None)}
AUTO = re.compile(r"\s*(?:<[a-z][\w-]*|\[Cross-session|\[Image)")   # ход начал не юзер: письмо другого чата, фоновая задача


# ---------------------------------------------------------------- журнал
def _files() -> list[Path]:
    return sorted(DIR.glob("20*.jsonl"))


def _load() -> dict:
    if _ST["d"] is None:
        try:
            _ST["d"] = json.loads((DIR / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ST["d"] = {}
        rows: list[str] = []
        for f in _files()[-2:]:
            rows += f.read_text(encoding="utf-8", errors="replace").splitlines()
        for r in rows[-KEEP:]:
            try:
                EV.append(json.loads(r))
            except ValueError:
                pass
    return _ST["d"]


def _save() -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f"state.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(_load(), ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, DIR / "state.json")
    _ST["dirty"] = False


def prefs() -> dict:
    p = _load().get("prefs") or {}
    return {**{k: v[1] for k, v in KINDS.items() if v[1] is not None}, "away": False, **p}


def add(k: str, title: str, body: str = "", url: str = "", t: float | None = None, push: bool = True, tag: str = "", quiet: bool = False) -> dict:
    """Записать событие; push — можно ли слать уведомление (решают ещё настройки юзера), quiet — задним числом."""
    now = time.time()
    with LOCK:
        _load()
        _IDS["n"] = max(_IDS["n"] + 1, int(now * 1000))
        e = dict(id=_IDS["n"], t=round(t or now, 1), k=k, ti=title[:200], b=body[:1200], u=url)
        p = prefs()
        if push and not quiet and p.get(k) and now - e["t"] < 900 and not (p["away"] and _at_pc()):
            e["p"] = webpush.send(dict(ti=title[:120], b=body[:300], u=url or "/events", tag=tag or f"{k}:{e['id']}", n=_waiting()))
        EV.append(e)
        DIR.mkdir(parents=True, exist_ok=True)
        with open(DIR / (time.strftime("%Y-%m", time.localtime(e["t"])) + ".jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
        return e


def _at_pc() -> bool:
    try:
        import claude_ui
        return claude_ui.idle_seconds() < 60
    except Exception:  # noqa: BLE001
        return False


def _waiting() -> int:
    try:
        return S.decide_tab.count()["n"]
    except Exception:  # noqa: BLE001
        return 0


def data(kind: str = "", q: str = "", before: float = 0, n: int = 120) -> dict:
    with LOCK:
        _load()
        rows = sorted(EV, key=lambda e: (e["t"], e["id"]), reverse=True)
    words = q.lower().split()
    out = []
    for e in rows:
        if (kind and e["k"] != kind) or (before and e["t"] >= before):
            continue
        if words:
            s = f"{e['ti']} {e['b']}".lower()
            if not all(w in s for w in words):
                continue
        out.append(e)
        if len(out) > n:
            break
    return dict(events=out[:n], more=len(out) > n, kinds={k: v[0] for k, v in KINDS.items()})


def push_info() -> dict:
    return dict(key=webpush.public_key(), prefs=prefs(), kinds={k: v[0] for k, v in KINDS.items() if v[1] is not None}, devs=webpush.devices())


def post(act: str, req: dict) -> dict:
    if act == "sub":
        r = webpush.subscribe(req.get("sub") or {}, str(req.get("name") or ""), str(req.get("old") or ""))
        if r.get("ok") and r.get("new"):
            add("sys", f"Уведомления включены: {str(req.get('name') or 'устройство')[:60]}", push=False)
        return r
    if act == "unsub":
        return webpush.unsubscribe(str(req.get("id") or ""))
    if act == "test":
        return webpush.test(str(req.get("id") or ""), dict(ti="Уведомления работают", b="Так будет приходить, когда Клод ответил или ждёт тебя.", u="/events",
                                                          tag="test", n=_waiting()))
    if act == "pref":
        k = str(req.get("k") or "")
        if k != "away" and KINDS.get(k, (0, None))[1] is None:
            return {"ok": False, "msg": "?"}
        with LOCK:
            _load().setdefault("prefs", {})[k] = bool(req.get("v"))
            _save()
        return {"ok": True}
    if act == "here":
        HERE[str(req.get("c") or "")[:80]] = time.time()
        return {"ok": True}
    return {"ok": False, "msg": "?"}


# ---------------------------------------------------------------- что изменилось
SECRET = re.compile(r"\b\d{8,12}:[\w-]{30,}|\b(?:pk|sk|ghp|gho|xox[bp]|AIza)[_-]?[\w-]{16,}|\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{32,}")


def plain(s: str) -> str:
    s = SECRET.sub("•••", s or "")                         # ключи и пароли, вставленные в чат, в журнал не попадают
    s = re.sub(r"```.*?```", " ", s or "", flags=re.S)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"^\s*(?:[-*•]|\d+\.|#+|>)\s+", "", s, flags=re.M)
    return re.sub(r"\s+", " ", re.sub(r"[*`]{1,3}|(?<!\w)_{1,2}(?=\w)|(?<=\w)_{1,2}(?!\w)", "", s)).strip()


def _cut(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def chats(st: dict, first: bool) -> None:
    ct, now = S.claude_tab, time.time()
    seen = st.setdefault("chat", {})
    for c in ct.chats():
        if now - c["last"] > (3 * 86400 if first else 6 * 3600):
            continue
        try:
            tu = ct.turns(c)
        except OSError:
            continue
        new = c["id"] not in seen                          # чат увидели впервые: прошлое — без уведомлений
        v = seen.setdefault(c["id"], {"q": "", "e": ""})
        url = "/claude#" + c["id"]
        for x in tu if (first or new) else tu[-4:]:
            t, human = ct._ts(x.get("t") or ""), not AUTO.match(x["q"] or "")
            if now - t > 3 * 86400:
                continue
            if human and x["t"] > v["q"]:
                v["q"] = x["t"]
                add("me", f"Ты написал в {c['title']}", _cut(plain(x["q"]), 400), url, t, quiet=first or new)
            end = x.get("end") or ""
            if not x.get("done") or end <= v["e"] or not end:
                continue
            te = ct._ts(end)
            if not (first or new) and now - te < 4:        # вдруг ход тут же продолжится — подождём
                continue
            v["e"] = end
            say = S.decide_tab.tail(x.get("a") or "")
            if not (x.get("a") or "").strip():
                continue
            looking = now - HERE.get(c["id"], 0) < 25      # этот чат и так открыт на экране
            add("answer", f"{c['title']} {'ждёт твоего ответа' if say else 'ответил' if human else 'закончил фоновую работу'}",
                _cut(plain(say or x["a"]), 600), url, te, push=(human or bool(say)) and not looking, tag="chat:" + c["id"], quiet=first or new)


def decisions(st: dict, first: bool) -> None:
    f, seen = S.decide_tab.feed(), st.setdefault("dec", {})
    for c in f["cards"]:
        if c["key"] in seen:
            continue
        seen[c["key"]] = time.time()
        if c["kind"] in ("say", "test"):                   # про них уже есть «ответил» и «тесты выданы»
            continue
        name = " ".join(x for x in (c.get("id"), c["title"]) if x)
        ti = {"ask": f"{c['title']} спрашивает", "run": f"Ждёт запуска: {name}", "fix": f"Брак, нужно решение: {name}", "card": f"Вопрос: {name}"}[c["kind"]]
        body = (c.get("ask") or {}).get("qs", [{}])[0].get("q") if c["kind"] == "ask" else c.get("say") or "; ".join(c.get("bad") or []) or c.get("note")
        add("ask", ti, _cut(plain(body or ""), 400), "/decide", tag="dec:" + c["key"][:40], quiet=first)
    acts = st.setdefault("act", {})
    for a in f["acts"][::-1]:
        if acts.get(a["id"]) == a["state"] or a["state"] not in ("ok", "err"):
            continue
        acts[a["id"]] = a["state"]
        name = " ".join(x for x in (a.get("pid"), a["title"]) if x)
        if a["state"] == "ok":
            add("me", f"Твоё решение дошло: «{_cut(a.get('label') or '', 80)}»", f"{name}. Чат: {a.get('chat_t') or 'не нужен'}", "/decide", a.get("done"), quiet=first)
        else:
            add("bad", "Решение не дошло до чата", f"«{_cut(a.get('label') or '', 80)}», {name}: {a.get('err')}", "/decide", quiet=first)
    for d in (seen, acts):
        while len(d) > 500:
            d.pop(next(iter(d)))


def tests(st: dict, first: bool) -> None:
    seen = st.setdefault("test", {})
    for s in S.tests_sets():
        old = seen.get(s["id"]) or [0, "", 0]
        sent = (s.get("sent") or [{}])[-1].get("t") or 0
        cur = [s["t"], s["phase"], sent]
        if cur == old:
            continue
        seen[s["id"]] = cur
        q = first and time.time() - s["t"] > 3 * 86400
        if q:
            continue
        n = " и ".join(x for x in (f"{s['n_vid']} видео" if s["n_vid"] else "", f"{s['n_car']} карус." if s["n_car"] else "") if x)
        name = re.sub(rf"^\s*(?:POST[-\s]?)?{re.escape(s['id'])}\s*[·—–:-]?\s*", "", s["title"] or "")
        url = "/tests#" + s["id"]
        if s["phase"] == "ready" and (old[1] != "ready" or s["t"] > old[0] + 30):
            add("test", f"Тесты готовы: {s['id']} {name}".strip(), n, url, s["t"] if first else None, tag="test:" + s["id"], quiet=first)
        elif s["phase"] == "checking" and old[1] != "checking":
            add("test", f"Чат проверяет тесты: {s['id']} {name}".strip(), n, url, s["t"] if first else None, push=False, quiet=first)
        if sent > old[2]:
            add("me", f"Ты отправил отзыв по тестам {s['id']}", {"yes": "Запускать", "no": "Переделать"}.get(s.get("verdict"), ""), url, sent, quiet=first)


HOLD = 60.0                                                # столько секунд новое состояние сдачи должно продержаться
_PEND: dict = {}


def deliveries(st: dict, first: bool) -> None:
    ps = S.DLV.get("ps")
    if ps is None:
        return
    seen, now, okd = st.setdefault("dlv", {}), time.time(), st.setdefault("okd", {})
    f0 = not seen
    for p in ps:
        if p["state"] in ("count", "none"):
            continue
        old, names = seen.get(p["dir"]), sorted(f["name"] for f in p["folders"])
        if old == p["state"]:
            _PEND.pop(p["dir"], None)
            if old == "ok":
                okd.setdefault(p["dir"], names)
            continue
        if not f0:                                         # после перезапуска, пока NAS пересчитывается, состояния мигают (29.12, 2609)
            w = _PEND.get(p["dir"])
            if not w or w[0] != p["state"]:
                w = _PEND[p["dir"]] = (p["state"], now)
            if now - w[1] < HOLD:
                continue
        _PEND.pop(p["dir"], None)
        seen[p["dir"]] = p["state"]
        # эти же папки уже были сданы (или сдача старая, а запомнить её ещё не успели)
        again = p["state"] == "ok" and (okd[p["dir"]] == names if p["dir"] in okd else now - p["at"] > 86400)
        if p["state"] == "ok":
            okd[p["dir"]] = names
        if (f0 or old is None) and now - p["at"] > 3 * 86400:
            continue
        ti, url, q = p["title"], "/done#" + str(p.get("id") or ""), f0
        fold = ", ".join(f["name"] for f in p["folders"][:6])
        if again:
            if old in ("missing", "bad", "short", "less"):
                add("done", f"Сдача снова в порядке: {ti}", fold, url, push=False)
        elif p["state"] == "ok" and old not in ("nodrive", "taken", "gone"):
            add("done", f"Сдано: {ti}", fold, url, p["at"] if f0 else None, tag="done:" + p["dir"][:40], quiet=q)
        elif p["state"] in ("writing", "building", "check") and old is None:
            add("done", f"Сдаётся: {ti}", {"writing": "файлы едут на NAS", "building": "ещё собирается", "check": "проверяю файлы"}[p["state"]], url, p["at"] if f0 else None, push=False, quiet=q)
        elif p["state"] in ("missing", "bad", "short", "less") and not f0:
            add("bad", f"Проблема со сдачей: {ti}", {"missing": "папки нет на NAS", "bad": "битые или недокопированные файлы", "short": "не хватает файлов",
                                                     "less": "на NAS стало меньше файлов"}[p["state"]] + (": " + fold if fold else ""), url, push=p["state"] != "less")
        elif p["state"] == "nodrive" and not f0:
            add("bad", f"Instagram ещё не на Google Drive: {ti}", fold, url)
    chk = st.setdefault("chk", {})
    for r in S.check_tab.data()["checks"]:
        if not r.get("t1") or chk.get(r["dir"]) == r["t1"] or r["state"] not in ("ok", "warn", "bad", "fail"):
            continue
        chk[r["dir"]] = r["t1"]
        n = sum(f.get("nas") or 0 for f in r.get("folders") or [])
        b = f"{n} файлов за {round(r['t1'] - r.get('t0', r['t1']))} с" + (f", испорченных копий переложено: {r['fixed']}" if r.get("fixed") else "")
        if r["state"] == "bad":
            add("bad", f"Проверка нашла брак: {r.get('title')}", "; ".join(r.get("bad") or [])[:600], "/checks", r["t1"], push=r.get("by") != "auto", quiet=first)
        else:
            add("done", {"ok": "Проверено, всё чисто", "warn": "Проверено, есть замечания", "fail": "Не удалось проверить"}[r["state"]] + f": {r.get('title')}",
                b + ("" if r["state"] != "warn" else ". " + "; ".join(r.get("note") or [])[:400]), "/checks", r["t1"], push=False, quiet=first)


def batches(st: dict, first: bool) -> None:
    js = S.jobs()
    act: dict = {}
    for j in js:
        for n in j.get("dirs") or []:
            act[n] = max(act.get(n, 0), j.get("started") or 0)
    seen, now = st.setdefault("bat", {}), time.time()
    for f in S.folders(act):
        if f["name"].startswith("_"):
            continue
        n, tg = f["done"], f["target"]
        v = seen.get(f["name"])
        if v is None:
            v = seen[f["name"]] = dict(n=n, on=False)
        if first:
            v.update(n=n, on=bool(f["active"] and (not tg or n < tg)), t0=now)
            continue
        if f["active"] and not v["on"] and (not tg or n < tg) and n >= v["n"]:
            v.update(on=True, t0=now, n0=n)
            add("batch", f"Началась сборка: {f['name']}", f"{n} из {tg}" if tg else "", "/", tag="bat:" + f["name"])
        elif v["on"] and tg and n >= tg:
            v["on"] = False
            m = max(1, round((now - v.get("t0", now)) / 60))
            add("batch", f"Собрано: {f['name']}", f"{n} из {tg}, {m} мин, {round((n - v.get('n0', 0)) / m)} в минуту", "/", tag="bat:" + f["name"])
        elif v["on"] and not f["active"] and f["name"] not in act and now - f["last"] > 900:
            v["on"] = False
            if tg and n >= v["n"]:                         # папку не чистят, а сборщика нет и новых файлов 15 минут
                add("bad", f"Сборка остановилась: {f['name']}", f"{n} из {tg}, новых файлов нет 15 минут", "/", tag="bat:" + f["name"])
        v["n"] = n
    for n in [n for n in seen if not (S.OUT / n).is_dir()]:
        seen.pop(n)


def tasks(st: dict, first: bool) -> None:
    v = S.tasks_tab._list.get("v") or {}
    if not v.get("ok") or v.get("err") or not v.get("tasks"):
        return
    old, cur = st.get("task"), {str(t.get("cid") or t["id"]): t for t in v["tasks"]}
    st["task"] = {i: [t["status"], t["name"]] for i, t in cur.items()}
    if old is None:
        return
    for i, t in cur.items():
        url = "/tasks#" + i
        if i not in old:
            if time.time() - (t.get("created") or 0) < 2 * 86400:
                add("task", f"Новая задача {i} {t['name']}", " ".join(x for x in (f"от {t['by']}." if t.get("by") else "", _cut(t.get("snip") or "", 300)) if x), url, tag="task:" + i)
            else:
                add("task", f"{i} {t['name']} вернулась: «{t['status']}»", "", url, push=False)
        elif old[i][0] != t["status"]:
            add("task", f"{i} {t['name']}: «{t['status']}»", f"было «{old[i][0]}»", url, push=False)
    for i in old:
        if i not in cur:
            add("task", f"{i} {old[i][1]} ушла из колонок «to do» и «in progress»", "", "/projects#" + re.sub(r"\D", "", i), push=False)


def queue(st: dict, first: bool) -> None:
    d = S.queue_list()
    cur = {str(i["id"]): [i["title"], i["status"]] for i in d["items"]}
    old = st.get("queue")
    st["queue"] = cur
    if old is None:
        return
    for i, (ti, s) in cur.items():
        if i not in old:
            add("batch", f"В очередь добавлен: {ti}", "", "/launch", push=False)
        elif old[i][1] != s:
            add("batch", f"Очередь, {ti}: {s}", "", "/launch", push=False)
    for i in old:
        if i not in cur:
            add("batch", f"Из очереди ушёл: {old[i][0]}", "", "/launch", push=False)


def logs(st: dict, first: bool) -> None:
    """Журналы бота и сторожа сайта: каждая новая строка — событие (кроме повторов «уже было»)."""
    for name, path in (("tg", WORK / "tg_notify.log"), ("watch", WORK / "dash_watch.log")):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        pos = st.setdefault("log", {}).get(name)
        st["log"][name] = size
        if pos is None or size <= pos:
            continue
        with open(path, "rb") as f:
            f.seek(pos)
            rows = f.read(200_000).decode("utf-8", "replace").splitlines()
        for r in rows[-30:]:
            r = re.sub(r"^\d\d\.\d\d \d\d:\d\d:\d\d ", "", r).strip()
            if not r or "уже было" in r:
                continue
            if name == "watch":
                add("bad", "Сторож сайта", r, "/")
            else:
                cu = r.startswith("ClickUp")
                add("sys", "ClickUp" if cu else "Телеграм", re.sub(r"^ClickUp\s+", "", r), "")


def system(st: dict, first: bool) -> None:
    y, now = st.setdefault("sys", {}), time.time()
    boot = round(psutil.boot_time())
    if y.get("boot") and boot - y["boot"] > 120:
        add("sys", "ПК включился или перезагрузился", "", "/", boot)
    y["boot"] = boot
    if not y.get("pid") or y["pid"] != os.getpid():
        if y.get("pid"):
            add("sys", "Сервер сайта перезапустился", "", "/")
        y["pid"] = os.getpid()
    free = round(psutil.disk_usage(str(ROOT)).free / 1e9)
    lvl = 2 if free < 25 else 1 if free < 60 else 0
    if lvl > y.get("disk", 0) or (y.get("disk", 0) and free > 75):
        if lvl:
            add("bad", f"На диске ПК осталось {free} ГБ", "Сборки могут встать" if lvl == 2 else "", "/", tag="disk")
        y["disk"] = lvl
    err = S.DLV.get("err") or ""
    if err:
        y.setdefault("nas_t", now)
        if not y.get("nas") and now - y["nas_t"] > 180:
            y["nas"] = True
            add("bad", "NAS не отвечает", err, "/done", tag="nas")
    else:
        y.pop("nas_t", None)
        if y.pop("nas", None):
            add("sys", "NAS снова отвечает", "", "/done")
    for host, i in list(getattr(S, "NODE_INFO", {}).items()):
        on, key = now - i.get("seen", 0) < 60, "node:" + host
        if key in y and y[key] != on:
            add("sys", f"Ноутбук {host} {'на связи' if on else 'пропал из сети'}", "", "/")
        y[key] = on
    try:
        g = json.loads((WORK / "git_backup.json").read_text(encoding="utf-8"))
        if y.get("git") and y["git"] != g.get("t"):
            ok = g.get("ok") or (g.get("commit") and not g.get("err"))
            add("sys" if g.get("ok") else "bad", "Автокоммит сделан" if ok else "Автокоммит не прошёл",
                f"{g.get('files', 0)} файлов" + (f". Копия на NAS не удалась: {g['nas_err']}" if g.get("nas_err") else "") + (f". {g['err']}" if g.get("err") else ""), "/")
        y["git"] = g.get("t")
    except (OSError, ValueError):
        pass


# ответы чатов ловим сразу; тяжёлое (тесты и решения обходят папки) — реже: 29.12 всё вместе занимало 17 % ядра
STEPS = ((chats, 2.0), (decisions, 8.0), (tests, 12.0), (deliveries, 6.0), (batches, 30.0), (tasks, 6.0), (queue, 6.0), (logs, 5.0), (system, 15.0))


def step_all(due: dict, only=None) -> None:
    now = time.time()
    for fn, every in STEPS:
        if only and fn not in only or now < due.get(fn, 0):
            continue
        due[fn] = now + every
        st = _load()
        before = json.dumps(st, ensure_ascii=False, sort_keys=True)
        done = st.setdefault("seen", [])
        try:
            fn(st, fn.__name__ not in done)
            if fn.__name__ not in done:
                done.append(fn.__name__)
        except Exception as ex:  # noqa: BLE001 — одно место сломалось, остальные события пишутся
            due[fn] = now + 60
            e = f"{fn.__name__}: {type(ex).__name__}: {ex}"[:300]
            if st.get("err") != e:
                st["err"] = e
                add("sys", "Журнал событий споткнулся", e, push=False)
        if json.dumps(st, ensure_ascii=False, sort_keys=True) != before:
            with LOCK:
                _save()


def loop() -> None:
    due: dict = {}
    time.sleep(6)                                          # первые данные (чаты, NAS) уже собраны
    while True:
        time.sleep(0.7)
        step_all(due)
        try:
            inbox()
        except OSError:
            pass


def init(mod) -> None:
    global S
    S = mod
    threading.Thread(target=webpush.loop, daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- событие из скрипта или чата
def inbox() -> None:
    for f in sorted((DIR / "in").glob("*.json")):
        try:
            x = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            x = None
        f.unlink(missing_ok=True)
        if x and x.get("k") in KINDS and x.get("ti"):
            add(x["k"], str(x["ti"]), str(x.get("b") or ""), str(x.get("u") or ""))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    url = ""
    if "--url" in a:
        i = a.index("--url")
        url = a[i + 1]
        a = a[:i] + a[i + 2:]
    if len(a) < 3 or a[0] != "add" or a[1] not in KINDS:
        print(__doc__)
        return 1
    (DIR / "in").mkdir(parents=True, exist_ok=True)
    n = DIR / "in" / f"{time.time_ns()}"
    n.with_suffix(".tmp").write_text(json.dumps(dict(k=a[1], ti=a[2], b=a[3] if len(a) > 3 else "", u=url), ensure_ascii=False), encoding="utf-8")
    os.replace(n.with_suffix(".tmp"), n.with_suffix(".json"))
    print("записано во вкладку «События»")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
