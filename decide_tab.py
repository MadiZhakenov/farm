"""Вкладка «👉 Решения» дашборда (юзер 29.12): всё, что ждёт юзера из всех чатов, одной лентой — тесты, вопросы чатов,
запуск партий, брак из автопроверки. Смахнул вправо — «да», влево — «нет», ответ уходит в тот чат, который ждёт.

Карточки (одна на проект — тест, очередь и слова чата про один ID склеиваются):
  test  — тесты выданы и без отзыва (tests_tab);
  ask   — вопрос с вариантами (AskUserQuestion), на котором чат стоит (claude_tab);
  run   — проект в очереди ждёт разрешения на запуск;
  say   — чат закончил ответ вопросом или «жду твоего …»;
  card  — чат сам положил вопрос:  python decide_tab.py ask <ID> "вопрос" [--note "…"] [--chat <чат>] [--yes "…"] [--no "…"]
          (снять: python decide_tab.py drop <ID>);
  fix   — автопроверка нашла брак, который копией не починить (check_tab).
Решение ждёт UNDO секунд («Отменить»), потом уходит через claude_tab.ask — в настоящий чат приложения.
Хранилище: output/_work/decisions.json (решения, скрытые карточки), output/_work/_decide/*.json (карточки чатов).
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
STORE = WORK / "decisions.json"
CARDS = WORK / "_decide"
UNDO = 6.0                                                 # с на «Отменить»
FRESH = 3 * 86400
LOCK = threading.RLock()
S = None                                                   # модуль progress_server (передаёт init)
_ST: dict = {"d": None}
_F: dict = {"t": 0.0, "v": None}
_ME: dict = {"sig": None, "ids": {}}

ID_RE = re.compile(r"(?<![\d/=_.#%&?:-])(\d{4})(?![\d.:%])")
# чат закончил ход словами «дело за тобой»
WAITS = re.compile(r"жд[уёе]т?\s+(?:от\s+теб|тво|ваш|реш|ответ|разреш|команд)|тво(?:его|ё|й)\s+(?:«|реш|ответ|ок\b|да\b)|"
                   r"\bскажи\b|\bнапиши\b|\bвыбери\b|\bподтверди\b|\bнажм[иёе]|разреша(?:ешь|ете)|после\s+(?:твоего\s+)?«да", re.I)
NOT_NOW = re.compile(r"не разбирать|не делать|пока не|на паузе|отложен", re.I)
RUN_OK = re.compile(r"разреш|готов[аоы]?\b.*запуск|ждёт запуск|жд[её]т .*запускай", re.I)


# ---------------------------------------------------------------- хранилище
def _load() -> dict:
    if _ST["d"] is None:
        try:
            _ST["d"] = json.loads(STORE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ST["d"] = {}
        _ST["d"].setdefault("acts", [])
        _ST["d"].setdefault("hide", {})
    return _ST["d"]


def _save() -> None:
    d = _load()
    d["acts"] = d["acts"][-300:]
    now = time.time()
    d["hide"] = {k: t for k, t in d["hide"].items() if now - t < 14 * 86400}
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def _touch() -> None:
    _F["t"] = 0.0


# ---------------------------------------------------------------- что ждёт
def _paras(a: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", a or "") if p.strip()]


def tail(a: str) -> str:
    """Конец ответа чата, если он ждёт юзера: последний абзац с вопросом или «жду твоего …». Иначе ''."""
    ps = _paras(a)
    while ps and re.match(r"(?:sources|источники)\b", ps[-1], re.I):
        ps.pop()
    if not ps:
        return ""
    p = ps[-1]
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)|[*`_]", lambda m: m.group(1) or "", p)
    if "?" in plain[-160:] or WAITS.search(plain):
        return p
    return ""


def open_question(p: str) -> bool:
    """На это нельзя ответить просто «да/нет»: выбор «или», вопросы «какой/где/сколько»."""
    q = re.sub(r"[*`]", "", p)
    qs = re.findall(r"[^.!?\n]*\?", q)
    last = (qs[-1] if qs else q).strip().lower()
    return bool(re.search(r"\sили\s|^(?:как|где|когда|сколько|что|кто|куда|зачем|почему|чем|чей)\b|\bкак(?:ой|ая|ое|ие|ую|им)\b", last))


def find_ids(s: str) -> list[str]:
    """Номера проектов в тексте чата: сначала POST-2675, потом голые 2675 (не из ссылок вида #local_eba5728d)."""
    s = re.sub(r"\]\([^)]*\)|https?://\S+|local_[\w-]+", " ", s or "")
    out = re.findall(r"POST[-\s]?(\d{4})(?!\d)", s, re.I) + [i for i in ID_RE.findall(s) if 1200 <= int(i) < 5000 and not 2024 <= int(i) <= 2030]
    return list(dict.fromkeys(out))


def shown(full: str, say: str, pid: str) -> str:
    """Что показать на карточке: короткий ответ целиком, из длинного — куски про этот проект и про то, чего ждут."""
    if len(full) <= 900:
        return full
    ps = [p for p in _paras(full) if p != say and ((pid and pid in p) or WAITS.search(p))][-2:]
    return "\n\n".join(ps + [say])[-1400:]


def _my_words() -> dict[str, float]:
    """ID → когда юзер последний раз писал про него в чат (свежие 3 дня)."""
    ms = S.projects_tab.msgs()
    sig = (len(ms), ms[-1]["t"] if ms else "")
    if sig != _ME["sig"]:
        out: dict[str, float] = {}
        lim = time.time() - FRESH - 86400
        for m in reversed(ms):
            t = S.projects_tab._ts(m["t"])
            if t and t < lim:
                break
            for i in set(ID_RE.findall(m["q"][:3000])):
                out[i] = max(out.get(i, 0), t)
        _ME.update(sig=sig, ids=out)
    return _ME["ids"]


def _chat_cards() -> list[dict]:
    """Файлы карточек, которые положили сами чаты."""
    out = []
    try:
        fs = list(CARDS.glob("*.json"))
    except OSError:
        return out
    for f in fs:
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if time.time() - c.get("t", 0) < 7 * 86400:
            out.append(c)
    return out


def _media(tid: str, n: int = 12) -> list[dict]:
    out = []
    for it in S.tests_tab.items(tid):
        for r in it["files"] if not it["v"] else it["files"][:1]:
            f = S.tv_file(f"{tid}/{r}")
            v = bool(f) and f.suffix.lower() in S.VID
            out.append(dict(n=r, v=v, th=S.media_url("tvthumb", tid, r),
                            src=S.media_url("tvlite" if v and S.ex_lite(f) else "tv", tid, r), hd=S.media_url("tv", tid, r)))
            if len(out) >= n:
                return out
    return out


def _title(pid: str, t: str) -> str:
    return re.sub(rf"^\s*(?:POST[-\s]?)?{re.escape(pid)}\s*[·—–:-]?\s*", "", t or "").strip() if pid else (t or "")


def build() -> dict:
    now = time.time()
    hide = _load()["hide"]
    cards: dict[str, dict] = {}                            # ключ склейки (ID или чат) → карточка
    later: list[dict] = []
    ct = S.claude_tab
    chats = [c for c in ct.chats() if now - c["last"] < FRESH]
    mine = _my_words()

    # тесты
    for s in S.tests_sets():
        if s.get("sent") or s.get("delivered") or now - s["t"] > FRESH:
            continue
        num = re.match(r"\d+", s["id"])
        pid = num.group(0) if num else s["id"]
        c = dict(key=f"test:{s['id']}:{int(s['t'])}", kind="test", id=pid, tid=s["id"], title=_title(pid, s["title"]) or "тесты",
                 t=s["t"], n_vid=s["n_vid"], n_car=s["n_car"], up=s["up"], down=s["down"], yes="Да, запускай", no="Переделать", swipe=True)
        if s["phase"] == "checking":
            later.append(dict(c, why="чат ещё проверяет тесты"))
            continue
        info = S.tests_tab._info(WORK / s["id"] / "test")
        c["note"] = info.get("note") or ""
        g = S.TEST_CHAT.get(s["id"])
        if not g or now - g[0] > 300:
            g = (now, S.tests_tab.guess_chat(s["id"], ct.chats(), ct.turns))
            S.TEST_CHAT[s["id"]] = g
        c["chat"] = g[1]
        if mine.get(pid, 0) > s["t"]:                      # уже писал про него в чат после тестов — возможно, решено там
            c["why"] = "после тестов ты уже писал про него в чат"
            c["soft"] = True
        cards[pid] = c

    # очередь: готово и ждёт разрешения
    for q in S.queue_list()["items"]:
        if q["skip"] or q["status"] not in ("ждёт",) or q["blocked"]:
            continue
        pid = (re.match(r"\d+", str(q["id"])) or [str(q["id"])])[0]
        if NOT_NOW.search(q["left"]):
            later.append(dict(key=f"run:{q['id']}", kind="run", id=pid, title=_title(pid, q["title"]), t=0, why=q["left"]))
            continue
        if not RUN_OK.search(q["left"]):
            continue
        note = q["detail"]
        rk = f"run:{q['id']}:{zlib.crc32((q['left'] + q['title']).encode()):x}"   # поменялось условие запуска — спросить снова
        c = cards.get(pid)
        if c:                                              # тест того же проекта: решение одно — запускать партию
            c.update(kind="run", key=f"{rk}:{c['key']}", title=_title(pid, q["title"]), note=note, soft=False, why="",
                     yes="Запускай", no="Не сейчас")
        else:
            cards[pid] = dict(key=rk, kind="run", id=pid, title=_title(pid, q["title"]), note=note, t=0, yes="Запускай",
                              no="Не сейчас", swipe=True, chat=_owner(pid, ct))

    # карточки, которые положил чат
    for x in _chat_cards():
        pid = str(x.get("id") or "")
        base = cards.get(pid)
        ch = next((c["id"] for c in chats if x.get("chat") in (c["id"], c["title"])), None) or (base or {}).get("chat")
        c = dict(base or {}, key=f"card:{pid}:{int(x['t'])}", kind="card", id=pid, title=_title(pid, x.get("title") or (base or {}).get("title") or ""),
                 say=x["q"], note=x.get("note") or (base or {}).get("note") or "", t=x["t"], yes=x.get("yes") or "Да", no=x.get("no") or "Нет",
                 swipe=True, chat=ch, soft=False, why="")
        cards[pid] = c

    # чаты: вопрос с вариантами или конец ответа «дело за тобой»
    for ch in chats:
        try:
            tu = ct.turns(ch)
        except OSError:
            continue
        if not tu:
            continue
        a, last = ct._pending(tu), tu[-1]
        if a:
            cards["ask:" + ch["id"]] = dict(key=f"ask:{a['id']}", kind="ask", id="", title=ch["title"], t=ct._ts(a["t"]), ask=a, chat=ch["id"],
                                            swipe=False)
            continue
        if not last.get("done"):
            continue
        say = tail(last.get("a") or "")
        if not say:
            continue
        t = ct._ts(last.get("end") or last.get("t") or "")
        ids = find_ids(say) or find_ids(last["a"])[:1]
        own = next((i for i in ids if i in cards and cards[i]["kind"] in ("test", "run", "card")), None)
        if own:                                            # про тот же проект — слова чата в ту же карточку
            c = cards[own]
            if c["kind"] != "card":
                if c.get("say") and c.get("chat") != ch["id"]:   # о проекте ждут два чата — слова того, кто его ведёт
                    continue
                c.update(say=shown(last["a"], say, own), full=last["a"], chat=c.get("chat") or ch["id"], t=max(c["t"], t))
                if c.get("soft") and t > mine.get(own, 0):  # чат ответил после твоих слов и снова ждёт
                    c.update(soft=False, why="")
            continue
        op = open_question(say)
        cards["say:" + ch["id"]] = dict(key=f"say:{ch['id']}:{last.get('end') or last.get('t')}", kind="say", id=ids[0] if ids else "",
                                        title=ch["title"], say=shown(last["a"], say, ids[0] if ids else ""), full=last["a"], t=t, chat=ch["id"], yes="Да", no="Нет", swipe=not op,
                                        open=op)

    # брак, который автопроверка не смогла починить копией
    for r in S.check_tab.data()["checks"]:
        if r.get("state") == "bad" and not r.get("pass") and now - (r.get("t1") or 0) < FRESH and r.get("by") == "auto":
            cards["fix:" + r["dir"]] = dict(key=f"fix:{r['dir']}:{int(r['t1'])}", kind="fix", id=r.get("id") or "", dir=r["dir"],
                                            title=_title(r.get("id") or "", r.get("title") or r["dir"]), t=r["t1"], bad=r["bad"], yes="Починить",
                                            no="Отдать как есть", swipe=True, chat=_owner(r.get("id") or "", ct))

    names = {c["id"]: c["title"] for c in ct.chats()}
    busy = {a["key"] for a in _load()["acts"] if a["state"] in ("undo", "wait", "sending", "queued", "ok")}
    out = []
    for c in cards.values():
        if c["key"] in busy:
            continue
        c["chat_t"] = names.get(c.get("chat") or "", "")
        if c["key"] in hide:
            later.append(dict(c, why="ты убрал её из ленты", hidden=True))
        elif c.pop("soft", False):
            later.append(c)
        else:
            if c.get("tid"):
                c["media"] = _media(c["tid"])
            out.append(c)
    # кто держит работу дольше — выше; вопросы, на которых чат стоит прямо сейчас, — самые первые
    out.sort(key=lambda c: (c["kind"] != "ask", c["t"] or now))
    for c in later:
        c.pop("full", None)
        c.pop("ask", None)
    return dict(cards=out, later=later[:20], names=names)


def _owner(pid: str, ct) -> str | None:
    return S.tests_tab.guess_chat(pid, ct.chats(), ct.turns) if pid else None


def feed() -> dict:
    with LOCK:
        if _F["v"] is None or time.time() - _F["t"] > 2.5:
            _F["v"] = build()
            _F["t"] = time.time()
        acts = [dict(a) for a in _load()["acts"][-40:]][::-1]
        for a in acts:
            a.pop("text", None)
            j = S.claude_tab.JOBS.get(a.get("chat") or "") if a["state"] in ("wait", "sending") else None
            if j and j.get("state") == "wait":
                a["idle"] = True                          # за ПК работают — ждём минуту простоя
        # без «сейчас» в ответе: иначе данные «меняются» каждую секунду и сервер толкает страницу впустую
        return dict(undo=UNDO, cards=_F["v"]["cards"], later=_F["v"]["later"], acts=acts, names=_F["v"]["names"])


def count() -> dict:
    return {"n": len(feed()["cards"])}


# ---------------------------------------------------------------- решение
def act(key: str, v: str, c: str = "", sel=None, own=None, chat: str = "") -> dict:
    """v: yes | no | text (свой ответ) | sel (варианты вопроса)."""
    with LOCK:
        _touch()
        card = next((x for x in feed()["cards"] if x["key"] == key), None)
        if not card:
            return {"ok": False, "gone": True, "msg": "Это уже решено — лента обновилась."}
        cid = chat or card.get("chat") or ""
        need = not (card["kind"] == "fix" and v == "no")
        if need and not any(x["id"] == cid for x in S.claude_tab.chats()):
            return {"ok": False, "need_chat": True, "msg": "Не понял, в какой чат отправить, — выбери чат."}
        text = ""
        if card["kind"] == "ask":
            text = S.claude_tab._answer_text(card["ask"]["qs"], sel or [], own or [])
            if not text:
                return {"ok": False, "msg": "выбери вариант в каждом вопросе"}
        elif v == "text" and not c.strip():
            return {"ok": False, "msg": "пустой ответ"}
        now = time.time()
        a = dict(id=f"{int(now * 1000)}", key=key, kind=card["kind"], pid=card.get("id") or "", tid=card.get("tid") or "", dir=card.get("dir") or "",
                 aid=(card.get("ask") or {}).get("id") or "", title=card["title"], v=v, c=c.strip()[:8000], sel=sel, own=own, chat=cid,
                 chat_t=next((x["title"] for x in S.claude_tab.chats() if x["id"] == cid), ""), t=now, due=now + UNDO, state="undo",
                 bad=card.get("bad"), text=text, label={"yes": card.get("yes"), "no": card.get("no")}.get(v) or text or c.strip()[:120])
        _load()["acts"].append(a)
        _save()
        _touch()
        return {"ok": True, "id": a["id"]}


def undo(aid: str) -> dict:
    with LOCK:
        a = next((x for x in _load()["acts"] if x["id"] == aid), None)
        if not a:
            return {"ok": False, "msg": "нет такого"}
        if a["state"] == "wait":
            r = S.claude_tab.cancel(a["chat"])
            if not r.get("ok"):
                return r
        elif a["state"] not in ("undo", "err"):                # queued — уже в очереди самого приложения
            return {"ok": False, "msg": "Уже ушло в чат."}
        _load()["acts"].remove(a)
        _save()
        _touch()
        return {"ok": True}


def force(aid: str) -> dict:
    a = next((x for x in _load()["acts"] if x["id"] == aid), None)
    return S.claude_tab.force(a["chat"]) if a and a["state"] == "wait" else {"ok": False, "msg": "нечего отправлять"}


def retry(aid: str) -> dict:
    with LOCK:
        a = next((x for x in _load()["acts"] if x["id"] == aid and x["state"] == "err"), None)
        if not a:
            return {"ok": False, "msg": "нечего повторять"}
        S.claude_tab.cancel(a["chat"])
        a.update(state="undo", due=time.time(), t=time.time(), err="")
        a.pop("gone", None)
        _save()
        return {"ok": True}


def hide(key: str, on: bool = True) -> dict:
    with LOCK:
        h = _load()["hide"]
        if on:
            h[key] = time.time()
        else:
            h.pop(key, None)
        _save()
        _touch()
        return {"ok": True}


def message(a: dict) -> str:
    """Текст, который увидит чат."""
    c = a["c"]
    if a["kind"] == "test":
        info = S.tests_tab._info(WORK / a["tid"] / "test")
        return S.tests_tab.message(a["tid"], info.get("title") or a["title"])
    if a["kind"] == "ask":
        return a["text"]
    if a["v"] == "text":
        return c if a["kind"] == "say" else f"{'POST-' + a['pid'] + ': ' if a['pid'].isdigit() else ''}{c}"
    if a["kind"] == "say":
        return ("Да" if a["v"] == "yes" else "Нет") + (f". {c}" if c else ".")
    name = f"POST-{a['pid']} {a['title']}" if a["pid"].isdigit() else a["title"]
    if a["kind"] == "fix":
        return (f"Автопроверка сдачи {name} нашла брак — почини и замени на NAS (вкладка «Проверки»):\n" + "\n".join(f"• {b}" for b in a.get("bad") or [])
                + (f"\nКомментарий: {c}" if c else "") + f"\nПотом проверь ещё раз: python check_tab.py {a['pid']}")
    yes = {"run": "✅ ДА — запускай", "card": f"✅ ДА — {a['label']}"}[a["kind"]]
    no = {"run": "✋ НЕ СЕЙЧАС — пока не запускай", "card": f"❌ НЕТ — {a['label']}"}[a["kind"]]
    return f"Решение по {name} — с дашборда, вкладка «Решения».\nИтог: {yes if a['v'] == 'yes' else no}" + (f"\nКомментарий: {c}" if c else "")


def _go(a: dict) -> None:
    """Время «Отменить» вышло — отправляем."""
    if a["kind"] == "fix" and a["v"] == "no":
        S.check_tab.accept(a["dir"])
        a.update(state="ok", done=time.time())
        return
    if a["kind"] == "test":
        S.tests_tab.mark(a["tid"], "", {"yes": "yes", "no": "no"}.get(a["v"], ""), a["c"] or None)
    text = message(a).strip()[:S.claude_tab.MAX_Q]
    if a["kind"] == "ask":
        r = S.claude_tab.answer(a["chat"], a["aid"], a["sel"], a["own"])
    else:
        r = S.claude_tab.ask(a["chat"], text, again=True)
    if not r.get("ok") and "ещё не ушёл" in str(r.get("msg")):
        a["due"] = time.time() + 2                         # в этот чат уже летит другое решение — встанем следом
        return
    if not r.get("ok"):
        a.update(state="err", err=r.get("msg") or "не ушло")
        return
    a.update(state="wait", text=text, sent=time.time())
    if a["kind"] == "test":
        S.tests_tab.record_sent(a["tid"], a["chat"], a["chat_t"], text)
    if a["kind"] == "card":
        drop(a["pid"])


def loop() -> None:
    """Одно место, где решения уходят в чаты и отмечаются доставленными."""
    with LOCK:                                             # после перезапуска: что было в пути — проверить по истории чата
        for a in _load()["acts"]:
            if a["state"] in ("wait", "sending", "queued"):
                a["lost"] = True
    while True:
        time.sleep(0.4)
        try:
            with LOCK:
                live = [a for a in _load()["acts"] if a["state"] in ("undo", "wait", "sending", "queued")]
                if not live:
                    continue
                sig = json.dumps([[a["state"], a.get("err")] for a in live])
                for a in live:
                    if a["state"] == "undo":
                        if time.time() >= a["due"]:
                            _go(a)
                        continue
                    j = S.claude_tab.JOBS.get(a["chat"])
                    if j and j.get("q") == a["text"]:
                        if j["state"] == "error":
                            a.update(state="err", err=j.get("err") or "не ушло")
                        else:
                            a["state"] = j["state"] if j["state"] in ("sending", "queued") else "wait"
                    else:                                  # из пути ушло: дошло, отменили во вкладке «Клод» или перезапуск сервера
                        c = S.claude_tab._chat(a["chat"])
                        if c and S.claude_tab._landed(c, a["text"], a.get("sent", a["t"]) - 5):
                            a.update(state="ok", done=time.time())
                        elif a["state"] == "queued" and c and not (S.claude_tab.turns(c) or [{}])[-1].get("done"):
                            a.pop("gone", None)            # чат ещё отвечает — вопрос в очереди приложения, ждём
                        elif time.time() - a.setdefault("gone", time.time()) > 15:
                            a.update(state="err", err="дашборд перезапускался, отправь ещё раз" if a.get("lost") else "отправку отменили")
                        if a["state"] in ("ok", "err"):
                            a.pop("gone", None)
                            a.pop("lost", None)
                if json.dumps([[a["state"], a.get("err")] for a in live]) != sig:
                    _save()
                    _touch()
        except Exception as ex:  # noqa: BLE001 — pythonw: печатать некуда
            S.claude_tab.log(f"решения: {type(ex).__name__}: {ex}")
            time.sleep(3)


def init(mod) -> None:
    global S
    S = mod
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- из чата
def _card_file(pid: str) -> Path:
    return CARDS / (re.sub(r"[^\w-]+", "_", pid)[:60] + ".json")


def drop(pid: str) -> bool:
    f = _card_file(pid)
    ok = f.exists()
    f.unlink(missing_ok=True)
    return ok


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import argparse
    p = argparse.ArgumentParser(description="карточка во вкладку «Решения»")
    sp = p.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("ask", help="положить вопрос юзеру")
    a.add_argument("id")
    a.add_argument("q")
    for n in ("title", "note", "chat", "yes", "no"):
        a.add_argument("--" + n, default="")
    d = sp.add_parser("drop", help="снять свою карточку")
    d.add_argument("id")
    x = p.parse_args()
    pid = re.sub(r"^POST-", "", x.id)
    if x.cmd == "drop":
        print("карточка снята" if drop(pid) else "такой карточки нет")
        return 0
    CARDS.mkdir(parents=True, exist_ok=True)
    f = _card_file(pid)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(id=pid, q=x.q, t=time.time(), **{n: getattr(x, n) for n in ("title", "note", "chat", "yes", "no") if getattr(x, n)}),
                              ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)
    print(f"карточка {pid} во вкладке «Решения»: https://farm.tailc28e61.ts.net/decide")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
