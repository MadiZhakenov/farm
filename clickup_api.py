"""ClickUp для Клода — личным токеном, без коннектора.

Токен лежит только в output/_work/clickup.json (папка output/ в .gitignore), в чат и в лог не выводится.

  python clickup_api.py save                 токен из буфера обмена → файл (буфер потом очищается)
  python clickup_api.py me                   проверка: кто я, какое пространство
  python clickup_api.py boards [слово]       все доски/списки (виды) с id; слово — фильтр по названию
  python clickup_api.py board <view_id|слово>  запомнить доску по умолчанию (напр. «Мади»)
  python clickup_api.py todo [статус|all] [--view ID] [--full]   задачи доски (по умолчанию «to do»)
  python clickup_api.py task <id>            полное ТЗ: описание, поля, чек-листы, вложения, комментарии
  python clickup_api.py files <id> [папка]   скачать вложения задачи (по умолчанию downloads/clickup/<id>/)
  python clickup_api.py comment <id> <текст> комментарий в задачу      ← действие на сайте: только по слову юзера
  python clickup_api.py status <id> <статус> сменить статус: правки по сданному → "in progress", пересдал → готово
  python clickup_api.py link <id>           поле Link задачи (куда кладём ссылки на сданное)
  python clickup_api.py link <id> --auto [--dry] [--force]   пути NAS сданного проекта → в пустой Link (заполненный — только --force)

<id> — обычный id задачи (86c1abcd) или свой номер вида POST-2453.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "output" / "_work" / "clickup.json"
API = "https://api.clickup.com/api/v2/"


def cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cfg_save(d: dict) -> None:
    CFG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CFG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CFG)


def token() -> str:
    t = os.environ.get("CLICKUP_TOKEN") or cfg().get("token") or ""
    if not t:
        sys.exit("Нет токена ClickUp. Скопируй его (ClickUp → аватар → Settings → Apps → API Token) "
                 "и запусти: python clickup_api.py save")
    return t


def api(path: str, method: str = "GET", body: dict | None = None, tok: str | None = None, tries: int = 4):
    url = urllib.parse.quote(API + path.lstrip("/"), safe=":/?&=%[]+,@!$'()*;~#")   # кириллица в статусах → %D0..
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for i in range(tries):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": tok or token(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace")[:300]
            if e.code == 429 and i < tries - 1:          # лимит 100 запросов/мин — ждём сброса
                reset = float(e.headers.get("X-RateLimit-Reset") or 0)
                time.sleep(min(60, max(2, reset - time.time() + 1)))
                continue
            if e.code >= 500 and i < tries - 1:
                time.sleep(2 * (i + 1))
                continue
            raise SystemExit(f"ClickUp {e.code} на {method} {path.split('?')[0]}: {txt}")
        except urllib.error.URLError as e:
            if i < tries - 1:
                time.sleep(2 * (i + 1))
                continue
            raise SystemExit(f"ClickUp недоступен: {e.reason}")


def team_id() -> str:
    c = cfg()
    if c.get("team"):
        return c["team"]
    teams = api("team").get("teams", [])
    if not teams:
        sys.exit("У токена нет ни одного пространства ClickUp")
    c["team"] = teams[0]["id"]
    cfg_save(c)
    return c["team"]


def tid(x: str) -> str:
    """id задачи → путь запроса: свой номер (POST-2453) идёт с custom_task_ids."""
    x = x.strip().lstrip("#")
    if re.fullmatch(r"[A-Za-z]+-\d+", x):
        return f"{urllib.parse.quote(x)}?custom_task_ids=true&team_id={team_id()}"
    return urllib.parse.quote(x)


def q(path: str, extra: str) -> str:
    return path + ("&" if "?" in path else "?") + extra


LINK_FIELD = "11fdd93b-0311-4a60-95a9-9e82321e0ba0"     # поле «Link» списка «Монтаж»: пути NAS по строке, в конце \n


def field(t: dict, fid: str = LINK_FIELD):
    for f in t.get("custom_fields") or []:
        if f.get("id") == fid:
            return f.get("value")
    return None


def link_merge(old: str, paths: list[str]) -> str:
    """Как юзер заполняет Link: пути по одному в строке и \n в конце. Что уже есть — не трогаем, недостающее — дописываем.
    Строка с Google Drive (`\\\\NAS\\…\\X_IG_20 ( https://drive.google.com/… )`) заменяет ту же папку без ссылки. "" — менять нечего."""
    out = [x for x in (old or "").rstrip().split("\n") if x.strip()]
    key = lambda x: x.split(" (")[0].strip().lower()
    changed = False
    for x in paths:
        i = next((k for k, l in enumerate(out) if key(l) == key(x)), None)
        if i is None:
            out.append(x)
            changed = True
        elif "(" in x and "drive.google" not in out[i]:
            out[i] = x
            changed = True
    return "\n".join(out) + "\n" if changed else ""


def link_set(x: str, value: str) -> dict:
    path, _, qs = tid(x).partition("?")
    return api(f"task/{path}/field/{LINK_FIELD}" + (f"?{qs}" if qs else ""), "POST", {"value": value})


# ── команды ──────────────────────────────────────────────────────────────────────────────────────────────

def cmd_save() -> None:
    t = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                       capture_output=True, text=True, encoding="utf-8").stdout.strip()
    if not re.fullmatch(r"pk_[A-Za-z0-9_]{20,}", t):
        sys.exit("В буфере нет токена ClickUp (он начинается с pk_). Скопируй его в ClickUp → Settings → Apps → API Token.")
    me = api("user", tok=t).get("user", {})
    teams = api("team", tok=t).get("teams", [])
    c = cfg()
    c.update(token=t, user=me.get("username") or me.get("email") or "", team=teams[0]["id"] if teams else "")
    cfg_save(c)
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"], capture_output=True)
    print(f"✅ Сохранил токен ClickUp ({c['user']}), пространство: {teams[0]['name'] if teams else '—'}. Буфер очищен.")


def cmd_me() -> None:
    me = api("user").get("user", {})
    teams = api("team").get("teams", [])
    print(f"Пользователь: {me.get('username')} (id {me.get('id')})")
    for t in teams:
        print(f"Пространство: {t['name']} — id {t['id']}, людей {len(t.get('members', []))}")
    c = cfg()
    if c.get("view"):
        print(f"Доска по умолчанию: {c.get('view_name')} — {c['view']}")


def all_views() -> list[dict]:
    """Все виды (доски, списки, таблицы) пространства: [{id, name, type, where}]."""
    tm = team_id()
    out, seen = [], set()

    def add(resp: dict, where: str) -> None:
        vs = list(resp.get("views") or [])
        vs += [v for v in (resp.get("required_views") or {}).values() if isinstance(v, dict)]
        for v in vs:
            if v.get("id") and v["id"] not in seen:
                seen.add(v["id"])
                out.append({"id": v["id"], "name": v.get("name", ""), "type": v.get("type", ""), "where": where})

    add(api(f"team/{tm}/view"), "всё пространство")
    for sp in api(f"team/{tm}/space?archived=false").get("spaces", []):
        add(api(f"space/{sp['id']}/view"), sp["name"])
        for fo in api(f"space/{sp['id']}/folder?archived=false").get("folders", []):
            add(api(f"folder/{fo['id']}/view"), f"{sp['name']} / {fo['name']}")
            for li in fo.get("lists", []):
                add(api(f"list/{li['id']}/view"), f"{sp['name']} / {fo['name']} / {li['name']}")
        for li in api(f"space/{sp['id']}/list?archived=false").get("lists", []):
            add(api(f"list/{li['id']}/view"), f"{sp['name']} / {li['name']}")
    return out


def cmd_boards(word: str = "") -> list[dict]:
    vs = [v for v in all_views() if word.lower() in (v["name"] + " " + v["where"]).lower()]
    for v in vs:
        print(f"{v['id']:<22} {v['type']:<9} {v['name']}  ·  {v['where']}")
    if not vs:
        print("Ничего не нашёл" + (f" по слову «{word}»" if word else ""))
    return vs


def cmd_board(x: str) -> None:
    if re.fullmatch(r"[0-9a-z]+-\d+(-\d+)?", x):
        v = api(f"view/{x}").get("view", {})
        pick = {"id": x, "name": v.get("name", x)}
    else:
        vs = [v for v in all_views() if x.lower() in (v["name"] + " " + v["where"]).lower()]
        boards = [v for v in vs if v["type"] == "board"] or vs
        if not boards:
            sys.exit(f"Нет доски со словом «{x}» — посмотри список: python clickup_api.py boards")
        if len(boards) > 1:
            print("Нашёл несколько — беру первую, остальные:")
            for v in boards[1:]:
                print(f"  {v['id']}  {v['name']} · {v['where']}")
        pick = boards[0]
    c = cfg()
    c.update(view=pick["id"], view_name=pick["name"])
    cfg_save(c)
    print(f"✅ Доска по умолчанию: {pick['name']} — {pick['id']}")


def view_tasks(view: str) -> list[dict]:
    tasks = []
    for page in range(100):
        r = api(f"view/{view}/task?page={page}")
        tasks += r.get("tasks", [])
        if r.get("last_page") is not False or not r.get("tasks"):
            break
    return tasks


def short_desc(t: dict, n: int = 160) -> str:
    d = re.sub(r"\s+", " ", (t.get("text_content") or t.get("description") or "")).strip()
    return d[:n] + ("…" if len(d) > n else "")


def cmd_todo(args: list[str]) -> None:
    full = "--full" in args
    args = [a for a in args if a != "--full"]
    view = cfg().get("view")
    if "--view" in args:
        i = args.index("--view")
        view = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not view:
        sys.exit("Не выбрана доска: python clickup_api.py board Мади   (или boards — список всех)")
    st = " ".join(args).strip().lower() or "to do"
    tasks = view_tasks(view)
    if st != "all":
        tasks = [t for t in tasks if (t.get("status") or {}).get("status", "").lower() == st]
    print(f"{len(tasks)} задач" + ("" if st == "all" else f" в «{st}»"))
    for t in tasks:
        num = t.get("custom_id") or t["id"]
        who = ", ".join(a.get("username", "") for a in t.get("assignees", []))
        due = time.strftime("%d.%m", time.localtime(int(t["due_date"]) / 1000)) if t.get("due_date") else ""
        print(f"\n{num} — {t.get('name')}  [{(t.get('status') or {}).get('status', '')}]"
              + (f" · {who}" if who else "") + (f" · срок {due}" if due else ""))
        if full:
            print(task_text(api(q(f"task/{tid(num) if t.get('custom_id') else t['id']}",
                                  "include_markdown_description=true"))))
        else:
            d = short_desc(t)
            if d:
                print("  " + d)
            print("  " + t.get("url", ""))


def task_text(t: dict) -> str:
    L = [f"{t.get('custom_id') or t['id']} — {t.get('name')}",
         f"статус: {(t.get('status') or {}).get('status', '')} · список: {(t.get('list') or {}).get('name', '')}"
         f" · {t.get('url', '')}"]
    who = ", ".join(a.get("username", "") for a in t.get("assignees", []))
    if who:
        L.append(f"исполнители: {who}")
    if t.get("due_date"):
        L.append("срок: " + time.strftime("%d.%m.%Y %H:%M", time.localtime(int(t["due_date"]) / 1000)))
    if t.get("tags"):
        L.append("теги: " + ", ".join(x["name"] for x in t["tags"]))
    for f in t.get("custom_fields", []):
        v = f.get("value")
        if v in (None, "", []):
            continue
        if f.get("type") == "drop_down":
            opts = {o.get("orderindex"): o.get("name") for o in (f.get("type_config") or {}).get("options", [])}
            v = opts.get(v, v)
        L.append(f"{f.get('name')}: {v}")
    desc = (t.get("markdown_description") or t.get("description") or t.get("text_content") or "").strip()
    L += ["", desc or "(без описания)"]
    for ch in t.get("checklists", []):
        L.append(f"\n☑ {ch.get('name')}")
        for it in ch.get("items", []):
            L.append(f"  {'[x]' if it.get('resolved') else '[ ]'} {it.get('name')}")
    if t.get("attachments"):
        L.append("\nвложения:")
        for a in t["attachments"]:
            L.append(f"  {a.get('title')} — {a.get('url')}")
    if t.get("parent"):
        L.append(f"\nродительская задача: {t['parent']}")
    for s in t.get("subtasks", []) or []:
        L.append(f"  подзадача: {s.get('custom_id') or s.get('id')} — {s.get('name')}")
    return "\n".join(L)


def cmd_task(x: str) -> None:
    t = api(q(f"task/{tid(x)}", "include_markdown_description=true&include_subtasks=true"))
    print(task_text(t))
    cs = api(f"task/{t['id']}/comment").get("comments", [])
    if cs:
        print("\nкомментарии:")
        for c in reversed(cs):
            when = time.strftime("%d.%m %H:%M", time.localtime(int(c.get("date", 0)) / 1000))
            print(f"  [{when}] {(c.get('user') or {}).get('username', '')}: {c.get('comment_text', '').strip()}")


def cmd_files(x: str, dest: str = "") -> None:
    t = api(f"task/{tid(x)}")
    d = Path(dest) if dest else ROOT / "downloads" / "clickup" / (t.get("custom_id") or t["id"])
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for a in t.get("attachments", []):
        url = a.get("url")
        if not url:
            continue
        name = re.sub(r'[<>:"/\\|?*]+', "_", a.get("title") or Path(urllib.parse.urlsplit(url).path).name)
        f = d / name
        if f.exists() and f.stat().st_size == int(a.get("size") or -1):
            print(f"  уже есть: {f.name}")
            continue
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": token()}), timeout=120) as r, \
                open(f, "wb") as o:
            while chunk := r.read(1 << 20):
                o.write(chunk)
        n += 1
        print(f"  {f.name}  {f.stat().st_size // 1024} КБ")
    print(f"✅ {n} новых файлов → {d}")


def cmd_link(x: str, rest: list[str]) -> None:
    t = api(f"task/{tid(x)}")
    cur = field(t) or ""
    if "--auto" not in rest:
        print(cur.rstrip() or "(Link пустой)")
        return
    pid = re.sub(r"\D", "", t.get("custom_id") or x)
    r = urllib.request.urlopen("http://127.0.0.1:8767/api/delivered", timeout=60)
    ps = [p for p in json.loads(r.read()).get("projects", []) if p.get("id") == pid]
    paths = [l for p in ps for l in p.get("links", [])]
    if not paths:
        sys.exit(f"Проекта {pid} нет во вкладке «Сдано» — нечего вписывать")
    new = link_merge(cur, paths)
    if not new:
        print("Всё уже вписано:\n" + cur.rstrip())
        return
    print(("будет:\n" if "--dry" in rest else "") + new.rstrip())
    if cur.strip() and "--force" not in rest:
        print("⚠ Link уже заполнен вручную — не трогаю. Дописать всё равно: --force")
        return
    if "--dry" not in rest:
        link_set(x, new)
        print(f"✅ Link задачи {t.get('custom_id') or x} обновлён")


def cmd_comment(x: str, text: str) -> None:
    r = api(f"task/{tid(x)}/comment", "POST", {"comment_text": text, "notify_all": False})
    print(f"✅ Комментарий добавлен (id {r.get('id')})")


def status_set(x: str, st: str) -> dict:
    return api(f"task/{tid(x)}", "PUT", {"status": st})


def done_media(pid: str, lines: list[str]) -> list:
    """Медиа для сообщения «готово»: папка примера проекта (output/_примеры/<ID …>) или, если её нет, прямо из папок
    Link на NAS — одна карусель (каждый слайд один раз) + ролики поровну из каждой папки, всего ≤ 10."""
    import tg_notify as TG
    ex = [d for d in (ROOT / "output" / "_примеры").iterdir() if d.is_dir() and d.name.split(" ")[0] == pid]
    if ex:
        return TG.media_of(ex[0])
    car, vids = [], []
    for l in lines:
        d = Path(l.split(" ( ")[0].strip())
        try:
            fs = sorted(d.iterdir(), key=lambda f: TG.natural(f.name)) if d.is_dir() else []
        except OSError:
            continue
        jp = [f for f in fs if f.suffix.lower() in TG.IMG]
        mp = [f for f in fs if f.suffix.lower() in TG.VID and ".part" not in f.name]
        if jp and not car:
            m = re.match(r"sort_\d+_(.+)$", jp[0].stem)
            if m:
                car = sorted((f for f in jp if re.match(rf"sort_\d+_{re.escape(m.group(1))}$", f.stem)),
                             key=lambda f: int(f.stem.split("_")[1]))
            else:
                car = jp[:6]
        if mp:
            vids.append([mp[round(i * (len(mp) - 1) / 2)] for i in range(3)] if len(mp) >= 3 else mp)
    out = list(car)
    for i in range(3):                                      # ролики по очереди из каждой папки
        for g in vids:
            if i < len(g) and g[i] not in out:
                out.append(g[i])
    return out[:10]


def tg_done(x: str, force: bool = False) -> None:
    """Задача в «готово» → сообщение в Телеграм (юзер 21.12: «а чё мне не пришло в тг … пусть всегда приходит»,
    «а чё без контента … без медиа»): альбом (пример проекта или карусель + ролики из папок Link) + название, пути
    из Link и ссылка на задачу. Если по проекту бот уже прислал альбом примера — второй раз не шлём."""
    import html
    import tg_notify as TG
    t = api(f"task/{tid(x)}")
    cid = t.get("custom_id") or x
    pid = re.sub(r"\D", "", cid)
    jp = ROOT / "output" / "_work" / "tg_done_sent.json"
    done = json.loads(jp.read_text(encoding="utf-8")) if jp.exists() else {}
    known = any(k.split(" ")[0] == pid for k in (TG.sent() or {}))
    if cid in done and not known and not force:             # альбом в журнале → ниже: после правок уйдёт новый (24.12)
        print(f"Телеграм: по {cid} уже отправлено {done[cid]}")
        return
    if known and not force:
        revise = any(k.split(" ")[0] == pid and v.get("revise") for k, v in TG.sent().items())
        r = TG.resend(pid)                                  # правки по сданному → новый альбом сдачи (юзер 23.12)
        if r["state"] == "sent":
            print(f"Телеграм: по {cid} отправлен НОВЫЙ альбом сдачи с правками, прежний помечен старым")
        elif r["state"] == "recent":
            print(f"Телеграм: по {cid} НОВЫЙ альбом сдачи уже отправлен ({r['msg']}) — второй раз не шлю")
        elif r["state"] == "same":
            print(f"⚠ Телеграм: по {cid} были правки, но ролики в папке примера СТАРЫЕ — обнови output/_примеры/{pid} … и "
                  f"повтори: python tg_notify.py --resend {pid}" if revise else
                  f"Телеграм: по {cid} бот уже присылал альбом примера, ролики те же — не дублирую")
        else:
            print(f"⚠ Телеграм: альбом по {cid} не отправлен — {r['msg']}")
        return
    c = TG.conf() or {}
    if not c.get("chat_id"):
        print("Телеграм: бот не настроен — не отправлено")
        return
    ex = TG.example_of(pid)
    if ex and (ex / "подпись.txt").exists() and TG.media_of(ex):   # есть папка сдачи → её альбом с путями из подпись.txt,
        r = TG.send_project(ex)                                    # а не «готово (Link пустой)» (юзер 24.12, 2589)
        if r.get("ok"):
            done[cid] = time.strftime("%d.%m %H:%M")
            jp.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
            TG.log(f"ClickUp {cid}: готово — альбом сдачи {ex.name}")
            print(f"Телеграм: по {cid} отправлен альбом сдачи (пример + подпись.txt)" + (" — уже был" if r.get("dup") else ""))
        else:
            print(f"Телеграм: альбом сдачи по {cid} не отправлен — {r.get('msg')}")
        return
    lines = [l.strip() for l in (field(t) or "").splitlines() if l.strip()]
    body = "\n".join(f"<code>{html.escape(l.split(' ( ')[0])}</code>" + (f" ( {html.escape(l.split(' ( ', 1)[1])}"
                                                                         if " ( " in l else "") for l in lines)
    text = (f"✅ <b>{html.escape(cid)} {html.escape(t.get('name') or '')}</b> — готово\n\n" + (body or "(Link пустой)")
            + f"\n\n{html.escape(t.get('url') or '')}")
    media = done_media(pid, lines)
    if media:
        r = TG.send_album(media, text, cid)
        ok, err = r.get("ok"), r.get("msg")
    else:
        r = TG.call("sendMessage", {"chat_id": c["chat_id"], "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"})
        ok, err = r.get("ok"), r.get("description")
    if ok:
        done[cid] = time.strftime("%d.%m %H:%M")
        jp.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        TG.log(f"ClickUp {cid}: готово — отправлено, медиа {len(media)}")
        ex = TG.example_of(pid)
        if media and ex:                                    # иначе сервер дашборда пришлёт тот же альбом ещё раз (24.12)
            TG.record(ex, r)
        print(f"Телеграм: по {cid} отправлено, медиа {len(media)}")
    else:
        print(f"Телеграм: не отправлено — {err}")


def cmd_status(x: str, st: str) -> None:
    r = status_set(x, st)
    now = (r.get('status') or {}).get('status') or ""
    print(f"✅ {r.get('custom_id') or r.get('id')}: статус «{now}»")
    if now.lower() in ("готово", "done", "complete"):
        tg_done(x)
    elif now.lower() == "in progress":                       # уже сданный вернули на правки → на «готово» уйдёт новый альбом
        import tg_notify as TG
        pid = re.sub(r"\D", "", r.get("custom_id") or x)
        if pid and TG.mark_revision(pid):
            print("Телеграм: проект на правках — после «готово» уйдёт новый альбом сдачи (сначала обнови папку примера)")


def main(a: list[str]) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    c, rest = a[0], a[1:]
    if c == "save":
        cmd_save()
    elif c == "me":
        cmd_me()
    elif c == "boards":
        cmd_boards(" ".join(rest))
    elif c == "board" and rest:
        cmd_board(" ".join(rest))
    elif c == "todo":
        cmd_todo(rest)
    elif c == "task" and rest:
        cmd_task(rest[0])
    elif c == "files" and rest:
        cmd_files(rest[0], rest[1] if len(rest) > 1 else "")
    elif c == "link" and rest:
        cmd_link(rest[0], rest[1:])
    elif c == "comment" and len(rest) >= 2:
        cmd_comment(rest[0], " ".join(rest[1:]))
    elif c == "status" and len(rest) >= 2:
        cmd_status(rest[0], " ".join(rest[1:]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
