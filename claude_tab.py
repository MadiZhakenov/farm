"""Вкладка «Клод» дашборда (юзер 18.12): выбрал чат приложения Claude → задал вопрос → ответ пришёл на страницу.

Без API и без отдельного входа (юзер: «без нужды и без апи … без логина»): вопрос вставляет в НАСТОЯЩИЙ чат само
приложение Claude на ПК (claude_ui.send: ссылка на чат → вставка → Enter), ответ читается из файла истории чата
(~/.claude/projects/<папка>/<id>.jsonl). Переписка видна и в приложении.

Пока за ПК кто-то работает, вопрос ждёт минуту простоя (иначе окно Claude выскакивает поверх работы и нажатия
могут уйти не туда); на странице есть «Отправить сейчас».
"""
from __future__ import annotations

import calendar
import json
import os
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local") / "Claude-Data"
PROJECTS = HOME / ".claude" / "projects"
MAX_Q = 20_000
IDLE_NEED = 60                                             # с без клавиатуры/мыши → можно занимать окно Claude
TAIL = 3_000_000                                           # байт с конца истории для показа переписки

LOCK = threading.Lock()
SEND_LOCK = threading.Lock()                               # окно и буфер обмена одни на всех
JOBS: dict[str, dict] = {}                                 # id чата → вопрос в пути (ждёт / отправляется / ошибка)
_cache: dict = {"t": 0.0, "chats": []}
_turns_cache: dict[str, tuple] = {}


def _transcript(cwd: str, sid: str) -> Path | None:
    p = PROJECTS / re.sub(r"[^A-Za-z0-9]", "-", cwd) / f"{sid}.jsonl"
    if p.exists():
        return p
    return next(iter(PROJECTS.glob(f"*/{sid}.jsonl")), None)


def chats(force: bool = False) -> list[dict]:
    """Чаты из бокового списка приложения (не в архиве, с историей на диске), свежие первыми."""
    if not force and time.time() - _cache["t"] < 5:
        return _cache["chats"]
    out = []
    for f in DATA.glob("*/claude-code-sessions/*/*/local_*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        title, sid, cwd = d.get("title") or "", d.get("cliSessionId"), d.get("cwd") or ""
        if d.get("isArchived") or not sid or not title or title == "Side chat":
            continue
        tr = _transcript(cwd, sid)
        if not tr:
            continue
        out.append(dict(id=d.get("sessionId") or f.stem, title=title, cli=sid, cwd=cwd, tr=str(tr),
                        last=(d.get("lastActivityAt") or 0) / 1000))
    out.sort(key=lambda c: -c["last"])
    _cache.update(t=time.time(), chats=out)
    return out


def _chat(cid: str) -> dict | None:
    return next((c for c in chats() if c["id"] == cid), None) or next((c for c in chats(True) if c["id"] == cid), None)


# ---- чтение истории -------------------------------------------------------------------------------------------
_SR = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def _queued(d: dict) -> str | None:
    """Сообщение, отправленное, пока чат отвечал или ждал ответа на вопрос: приложение пишет его в историю не обычной
    записью, а вложением queued_command (26.12: на странице такие сообщения пропадали)."""
    a = d.get("attachment") or {}
    if d.get("type") != "attachment" or a.get("type") != "queued_command" or (a.get("origin") or {}).get("kind") != "human":
        return None
    p = a.get("prompt")
    if isinstance(p, list):
        p = "\n".join(b.get("text", "") for b in p if isinstance(b, dict) and b.get("type") == "text")
    return p if isinstance(p, str) else None


def _human(d: dict) -> str | None:
    """Текст вопроса человека (без служебных вставок) или None."""
    import claude_ui as ui
    t = _queued(d)
    if t is None:
        t = ui.user_text(d)
        if t is None or (d.get("origin") or {}).get("kind") not in (None, "human") or d.get("isCompactSummary"):
            return None
    t = re.sub(r"</?pasted_content[^>]*>|<[a-z-]+/>", "", _SR.sub("", t)).strip()
    if not t or t.startswith(("[Request interrupted", "<task-notification", "<local-command", "<command-",
                              "This session is being continued from a previous conversation")):
        return None
    return t


def _is_end(d: dict) -> bool:
    import claude_ui as ui
    if d.get("type") == "assistant" and (d.get("message") or {}).get("stop_reason") == "end_turn":
        return True
    if d.get("type") == "system" and d.get("subtype") in ("stop_hook_summary", "turn_duration"):
        return True
    return (ui.user_text(d) or "").startswith("[Request interrupted")


# ---- вопросы Клода с вариантами (AskUserQuestion), юзер 26.12: «добавь возможность кликать ask questions» ----------
NO_ANS = "[User did not answer this question"            # приложение: вместо ответа пришло обычное сообщение


def _ask_new(b: dict, ts: str) -> dict | None:
    """Вопрос из истории → то, что нужно странице: q текст, h короткое имя, m можно несколько, o варианты."""
    qs = (b.get("input") or {}).get("questions")
    out = []
    for q in qs if isinstance(qs, list) else []:
        if not isinstance(q, dict) or not q.get("question"):
            continue
        opts = [dict(l=str(o.get("label") or ""), d=str(o.get("description") or ""),
                     **({"p": str(o["preview"])[:4000]} if o.get("preview") else {}))
                for o in q.get("options") or [] if isinstance(o, dict) and o.get("label")]
        out.append(dict(q=str(q["question"]), h=str(q.get("header") or ""), m=bool(q.get("multiSelect")), o=opts))
    return dict(id=b.get("id") or "", t=ts, st="wait", qs=out) if out else None


def _ask_done(a: dict, b: dict, res) -> None:
    """Результат вопроса: done — ответили кнопками в приложении, msg — ответили сообщением, no — закрыт без ответа."""
    ans = res.get("answers") if isinstance(res, dict) else None
    if b.get("is_error") or not isinstance(ans, dict):
        a["st"] = "no"
        return
    vals = [str(ans.get(q["q"]) or "") for q in a["qs"]]
    a["ans"] = ["" if v.startswith(NO_ANS) else v for v in vals]
    a["st"] = "done" if any(a["ans"]) else "msg"


def _pending(tu: list[dict]) -> dict | None:
    """Вопрос, на который чат ждёт ответа прямо сейчас."""
    if not tu or tu[-1].get("done"):
        return None
    return next((a for a in reversed(tu[-1].get("asks") or []) if a["st"] == "wait"), None)


def _answer_text(qs: list[dict], sel: list, own: list) -> str | None:
    rows = []
    for i, q in enumerate(qs):
        ks = sel[i] if i < len(sel) and isinstance(sel[i], list) else []
        a = [q["o"][k]["l"] for k in ks if isinstance(k, int) and 0 <= k < len(q["o"])]
        t = str(own[i] or "").strip() if i < len(own) else ""
        if t:
            a.append(t)
        if not a:
            return None
        rows.append((q["h"] or q["q"][:80], ", ".join(a)))
    if len(rows) == 1:
        return f"Ответ на вопрос «{rows[0][0]}»: {rows[0][1]}"
    return "Ответы на вопросы:\n" + "\n".join(f"• {h}: {a}" for h, a in rows)


def answer(cid: str, aid: str, sel, own) -> dict:
    """Нажали вариант на странице. Уходит обычным сообщением в чат: приложение само закрывает висящий вопрос и передаёт
    Клоду, что ответ — в этом сообщении (так ушёл ответ в n1_main_chat 26.12 16:34). Вслепую по окну не щёлкаем."""
    c = _chat(cid)
    if not c:
        return {"ok": False, "msg": "чат не найден"}
    a = _pending(turns(c))
    if not a or a["id"] != aid:
        return {"ok": False, "gone": True, "msg": "На этот вопрос уже ответили."}
    text = _answer_text(a["qs"], sel if isinstance(sel, list) else [], own if isinstance(own, list) else [])
    if not text:
        return {"ok": False, "msg": "выбери вариант в каждом вопросе"}
    return ask(cid, text, again=True, aid=aid)


def _tool(b: dict) -> str:
    i = b.get("input") or {}
    if b.get("name") == "AskUserQuestion":
        q = i.get("questions")
        q = q[0] if isinstance(q, list) and q and isinstance(q[0], dict) else {}
        return "❓ вопрос: " + (str(q.get("question") or "").splitlines() or [""])[0][:80]
    w = i.get("description") or i.get("command") or i.get("file_path") or i.get("pattern") or i.get("url") or ""
    return f"{b.get('name', '?')}: {str(w).splitlines()[0][:90]}" if w else str(b.get("name", "?"))


def turns(c: dict, n: int = 15) -> list[dict]:
    """Последние вопросы человека в чате и ответы на них (последний текст хода), с действиями по ходу."""
    import claude_ui as ui
    p = Path(c["tr"])
    st = p.stat()
    key = (st.st_size, st.st_mtime_ns)
    hit = _turns_cache.get(c["id"])
    if hit and hit[0] == key:
        return hit[1]
    for nb in (TAIL, TAIL * 5, TAIL * 25):                    # хвост без вопросов (одни выводы команд) → читаем дальше
        out = _parse(ui.tail_records(p, nb))
        if len(out) >= 3 or nb >= st.st_size:
            break
    out = out[-n:]
    for t in out:
        t["tools"] = t["tools"][-40:]
        if not t["asks"]:
            t.pop("asks")
    _turns_cache[c["id"]] = (key, out)
    return out


def _parse(records: list[dict]) -> list[dict]:
    out: list[dict] = []
    cur = None

    def close():                                              # ход закончился, а ответа на вопрос так и не было
        for a in cur["asks"] if cur else []:
            if a["st"] == "wait":
                a["st"] = "no"
    for d in records:
        q = _human(d)
        ts = d.get("timestamp") or ""
        if q is not None:
            if cur:
                close()
                cur["done"] = True                            # дальше отвечает уже на новое сообщение
            cur = dict(q=q, a="", tools=[], asks=[], t=ts, done=False)
            out.append(cur)
            continue
        if cur is None:
            continue
        if d.get("type") == "assistant":
            for b in (d.get("message") or {}).get("content") or []:
                if b.get("type") == "text" and b.get("text", "").strip():
                    cur["a"] = b["text"]
                elif b.get("type") == "tool_use":
                    cur["tools"].append(_tool(b))
                    a = _ask_new(b, ts) if b.get("name") == "AskUserQuestion" and not d.get("isSidechain") else None
                    if a and all(x["id"] != a["id"] for x in cur["asks"]):
                        cur["asks"].append(a)
        elif d.get("type") == "user" and cur["asks"] and isinstance((d.get("message") or {}).get("content"), list):
            for b in d["message"]["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    a = next((x for x in cur["asks"] if x["id"] == b.get("tool_use_id")), None)
                    if a:
                        _ask_done(a, b, d.get("toolUseResult"))
        if _is_end(d):
            close()
            cur["done"], cur["end"] = True, ts
        elif d.get("type") in ("assistant", "user"):
            cur["done"] = False                                # уведомление/продолжение после конца хода
    return out


# ---- отправка ------------------------------------------------------------------------------------------------
DUP_WINDOW = 600                                           # с: тот же вопрос в тот же чат за это время — не повторять


def _ts(iso: str) -> float:
    try:
        return float(calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))  # в истории время UTC
    except (ValueError, TypeError):
        return 0.0


LOG = ROOT / "output" / "_work" / "claude_tab.log"


def log(msg: str) -> None:
    """Журнал вопросов с дашборда: что пришло со страницы и что ушло в приложение (разбирать «отправилось дважды»)."""
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%d.%m %H:%M:%S ") + msg.replace("\n", " ⏎ ")[:300] + "\n")
    except OSError:
        pass


def _landed(c: dict, q: str, since: float, tu: list | None = None) -> float | None:
    """Когда этот вопрос появился в истории чата (не раньше since), или None."""
    import claude_ui as ui
    want = ui.norm(q)
    for t in reversed(tu if tu is not None else turns(c)):
        ts = _ts(t.get("t") or "")
        if ts and ts < since:
            break
        if ui.norm(t["q"]) == want:
            return ts
    return None


def _sender(cid: str) -> None:
    import claude_ui as ui
    j = JOBS[cid]
    while True:
        if j.get("cancel"):
            JOBS.pop(cid, None)
            return
        if j.get("force") or ui.idle_seconds() >= IDLE_NEED:
            break
        j["state"] = "wait"
        time.sleep(2)
    c = _chat(cid)
    j["state"] = "sending"
    with SEND_LOCK, ui.auto.UIAutomationInitializerInThread():  # COM в своём потоке
        try:
            ui.remember_titles(chats())
            if c and _landed(c, j["q"], j["t"] - 5):           # уже в чате (дошёл раньше) — второй раз не вставляем
                r = {"ok": True}
            elif c and j.get("aid") and (_pending(turns(c)) or {}).get("id") != j["aid"]:
                r = {"ok": False, "msg": "пока ответ ждал отправки, на вопрос уже ответили в приложении"}
            else:
                r = ui.send(c["id"], c["title"], Path(c["tr"]), j["q"]) if c else {"ok": False, "msg": "чат пропал"}
                if c and not r.get("ok"):                      # старый чат ожил с новым файлом истории (26.12: «не ушло»,
                    c2 = next((x for x in chats(True) if x["id"] == cid), None)      # а сообщение в чате) — смотрим его
                    if c2 and c2["tr"] != c["tr"] and _landed(c2, j["q"], j["t"] - 5):
                        r = {"ok": True}
        except Exception as e:                                # окно закрыли посреди отправки и т. п.
            r = {"ok": False, "msg": f"ошибка отправки: {e}"}
    log(f"{c['title'] if c else cid}: ушло в приложение — {r.get('ok')} {r.get('msg') or ''} | {j['q'][:80]}")
    if r.get("ok"):
        JOBS.pop(cid, None)                                   # дальше вопрос виден в самой истории чата
    elif r.get("queued"):
        j.update(state="queued", tq=time.time())
        _follow(cid, j)
    else:
        j.update(state="error", err=r.get("msg"))


def _follow(cid: str, j: dict) -> None:
    """Вопрос ждёт в очереди приложения, пока чат закончит ответ: дошёл — убираем, чат свободен 30 с, а его нет — ошибка."""
    free = 0.0
    while JOBS.get(cid) is j:                                 # заменён новым вопросом — следить больше незачем
        c = _chat(cid)
        try:
            tu = turns(c) if c else []
        except OSError:
            tu = []
        if c and _landed(c, j["q"], j["t"] - 5, tu):
            if JOBS.get(cid) is j:
                JOBS.pop(cid, None)
            return
        if tu and tu[-1].get("done"):
            free = free or time.time()
            if time.time() - free > 30:
                log(f"{c['title']}: чат освободился, а вопроса из очереди нет | {j['q'][:80]}")
                j.update(state="error", err="чат освободился, а вопрос в нём не появился — проверьте поле ввода в приложении")
                return
        else:
            free = 0.0
        time.sleep(2)


def ask(cid: str, q: str, again: bool = False, aid: str = "") -> dict:
    q = (q or "").strip()[:MAX_Q]
    if not q:
        return {"ok": False, "msg": "пустой вопрос"}
    c = _chat(cid)
    if not c:
        return {"ok": False, "msg": "чат не найден"}
    if not again:                                            # двойное нажатие / «Ещё раз» после того, как вопрос дошёл
        ts = _landed(c, q, time.time() - DUP_WINDOW)
        log(f"{c['title']}: вопрос со страницы{' (дубль — не шлю)' if ts else ''} | {q[:80]}")
        if ts:
            ago = max(0, int(time.time() - ts))
            return {"ok": False, "dup": True, "ago": ago,
                    "msg": f"Этот вопрос уже ушёл в чат {ago // 60} мин {ago % 60} с назад."}
    with LOCK:
        if (JOBS.get(cid) or {}).get("state") in ("wait", "sending"):
            return {"ok": False, "msg": "предыдущий вопрос в этот чат ещё не ушёл"}
        JOBS[cid] = dict(state="wait", q=q, t=time.time(), **({"aid": aid} if aid else {}))
    threading.Thread(target=_sender, args=(cid,), daemon=True).start()
    return {"ok": True}


def force(cid: str) -> dict:
    j = JOBS.get(cid)
    if not j or j.get("state") != "wait":
        return {"ok": False, "msg": "нечего отправлять"}
    j["force"] = True
    return {"ok": True}


def cancel(cid: str) -> dict:
    j = JOBS.get(cid)
    if not j or j.get("state") == "sending":
        return {"ok": False, "msg": "уже отправляется"}
    if j.get("state") == "queued":
        return {"ok": False, "msg": "уже в очереди чата в приложении — убрать можно только там"}
    if j.get("state") == "error":
        JOBS.pop(cid, None)
    j["cancel"] = True
    return {"ok": True, "q": j.get("q", "")}


def thread(cid: str) -> dict:
    import claude_ui as ui
    c = _chat(cid)
    if not c:
        return {"turns": [], "job": None}
    j = JOBS.get(cid)
    tu = turns(c)                                             # один снимок истории и для проверки, и для ответа: иначе вопрос,
    if j and j.get("state") in ("sending", "error", "queued") and _landed(c, j["q"], j["t"] - 5, tu):   # дошедший между ними, — дважды
        if j.get("state") in ("error", "queued"):           # «не ушло», а он в чате — значит дошёл
            JOBS.pop(cid, None)
        j = None                                              # в переписке он уже есть — второй пузырь не рисуем
    return {"turns": tu, "job": {k: j[k] for k in ("state", "q", "t", "err", "aid") if k in j} if j else None,
            "idle": round(ui.idle_seconds()), "need": IDLE_NEED}


def api_chats() -> dict:
    import claude_ui as ui
    try:
        app = ui.app_open()
    except Exception:
        app = False
    return {"chats": [dict(id=c["id"], title=c["title"], last=c["last"]) for c in chats()], "app": app}
