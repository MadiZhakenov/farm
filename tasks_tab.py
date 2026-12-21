"""Вкладка «📋 Задачи» дашборда (юзер 21.12): активные задачи списка «Постинг-Контент / Монтаж» в ClickUp —
только «to do» и «in progress», все подряд, назначены на Мади или нет (Карина иногда забывает назначить).
По нажатию — описание задачи и текст Google-документа ТЗ из него.

Токен — clickup_api (output/_work/clickup.json). Список сервер сам обновляет раз в минуту (юзер 21.12: «чтоб держать
свежее состояние»), задача — кэш 30 с, документ — 10 мин.
"""
from __future__ import annotations

import re
import threading
import time

import clickup_api
import projects_tab

LIST_ID = "1100370000151325"            # Постинг-Контент / Монтаж
STATUSES = ("to do", "in progress")
TTL = 75                                # фоновый опрос раз в 60 с (loop) — вкладка всегда берёт готовое из памяти
EVERY = 60
DOC_TTL = 600

_lock = threading.Lock()
_list: dict = {"t": 0.0, "v": None}
_one: dict[str, tuple[float, dict]] = {}


def _err(e: BaseException) -> str:
    s = str(e) or type(e).__name__
    if "Нет токена" in s:
        return "ClickUp не подключён: нет токена (python clickup_api.py save)"
    return s[:300]


def _ms(x) -> float:
    try:
        return int(x) / 1000
    except (TypeError, ValueError):
        return 0.0


def _people(t: dict) -> list[str]:
    return [a.get("username") or a.get("email") or "" for a in t.get("assignees") or []]


def _short(t: dict, n: int = 140) -> str:
    d = re.sub(r"\s+", " ", t.get("text_content") or t.get("description") or "").strip()
    return d[:n] + ("…" if len(d) > n else "")


def _row(t: dict, me: str) -> dict:
    who = _people(t)
    return dict(id=t["id"], cid=t.get("custom_id") or "", name=t.get("name") or "",
                status=((t.get("status") or {}).get("status") or "").lower(),
                color=(t.get("status") or {}).get("color") or "",
                who=who, mine=me in who, by=(t.get("creator") or {}).get("username") or "",
                created=_ms(t.get("date_created")), updated=_ms(t.get("date_updated")), due=_ms(t.get("due_date")),
                url=t.get("url") or "", snip=_short(t), parent=t.get("parent") or "",
                link=(clickup_api.field(t) or "").strip())


def tasks(force: bool = False) -> dict:
    """{ok, t, tasks: [...], err?} — свежий список раз в 30 с; при ошибке — прошлый список + err."""
    with _lock:
        if not force and _list["v"] and time.time() - _list["t"] < TTL:
            return _list["v"]
        try:
            me = clickup_api.cfg().get("user", "")
            st = "&".join("statuses[]=" + s.replace(" ", "%20") for s in STATUSES)
            got: list[dict] = []
            for page in range(20):
                r = clickup_api.api(f"list/{LIST_ID}/task?{st}&subtasks=true&include_timl=true&page={page}", tries=2)
                got += r.get("tasks", [])
                if r.get("last_page", True) or not r.get("tasks"):
                    break
            rows = [_row(t, me) for t in got if ((t.get("status") or {}).get("status") or "").lower() in STATUSES]
            rows.sort(key=lambda x: -x["created"])
            v = dict(ok=True, t=time.time(), me=me, tasks=rows)
        except BaseException as e:                         # clickup_api падает через SystemExit
            if isinstance(e, KeyboardInterrupt):
                raise
            old = _list["v"] or dict(ok=False, tasks=[])
            v = dict(old, err=_err(e), t_err=time.time())
            _list["t"] = time.time() - TTL + 10            # повторить через 10 с, а не долбить на каждом запросе
            _list["v"] = v
            return v
        _list.update(t=time.time(), v=v)
        return v


def _doc(did: str, fresh: bool) -> dict:
    f = projects_tab.DOCS / f"{did}.txt"
    old = not f.exists() or time.time() - f.stat().st_mtime > DOC_TTL
    d = projects_tab.doc_text(did, fresh=fresh or old)
    return dict(url=f"https://docs.google.com/document/d/{did}/edit", **d)


_cu: dict[str, tuple[float, dict]] = {}


def cu_of(pid: str, fresh: bool = False) -> dict:
    """Задача POST-<ID> для вкладки «Проекты»: поле Link, статус, ссылка (юзер 21.12: «тут тоже не хватает поле линк»)."""
    if not re.fullmatch(r"\d{3,5}", pid or "") or not clickup_api.cfg().get("token"):
        return {}
    hit = _cu.get(pid)
    if hit and not fresh and time.time() - hit[0] < 60:
        return hit[1]
    try:
        t = clickup_api.api(f"task/{clickup_api.tid('POST-' + pid)}", tries=1)
        v = dict(ok=True, id="POST-" + pid, link=(clickup_api.field(t) or "").strip(), url=t.get("url") or "",
                 status=((t.get("status") or {}).get("status") or ""), color=((t.get("status") or {}).get("color") or ""))
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        msg = str(e)
        v = dict(ok=False, id="POST-" + pid, err="нет задачи в ClickUp" if "OAUTH_027" in msg or "404" in msg else _err(e))
    _cu[pid] = (time.time(), v)
    return v


def one(tid: str, fresh: bool = False) -> dict:
    """Задача целиком: описание (markdown ClickUp), вложения, документы ТЗ по ссылкам из описания."""
    tid = tid.strip()
    if not re.fullmatch(r"[A-Za-z]+-\d+|[0-9a-z]{5,15}", tid):
        return dict(ok=False, err="неверный номер задачи")
    hit = _one.get(tid)
    if hit and not fresh and time.time() - hit[0] < 30:
        return hit[1]
    try:
        t = clickup_api.api(clickup_api.q(f"task/{clickup_api.tid(tid)}", "include_markdown_description=true"), tries=2)
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        return dict(ok=False, err=_err(e), **(hit[1] if hit else {}))
    desc = (t.get("markdown_description") or t.get("description") or "").strip()
    v = dict(ok=True, **_row(t, clickup_api.cfg().get("user", "")), desc=desc,
             list=(t.get("list") or {}).get("name") or "",
             att=[dict(title=a.get("title") or "файл", url=a.get("url") or "", size=a.get("size") or 0)
                  for a in t.get("attachments") or [] if a.get("url")],
             tags=[x.get("name") for x in t.get("tags") or []])
    seen, docs = set(), []
    for did in projects_tab.GDOC.findall(desc.replace("\\_", "_").replace("\\-", "-")):
        if did not in seen:
            seen.add(did)
            docs.append(_doc(did, fresh))
    v["docs"] = docs
    _one[tid] = (time.time(), v)
    if len(_one) > 200:
        for k in sorted(_one, key=lambda k: _one[k][0])[:100]:
            _one.pop(k, None)
    return v


def loop() -> None:
    """Раз в минуту — свежий список из ClickUp, даже когда вкладку никто не смотрит (1 запрос/мин из 100)."""
    while True:
        if clickup_api.cfg().get("token"):
            tasks(force=True)
        time.sleep(EVERY)
