"""Вкладка «🧪 Тесты» дашборда (юзер 18.12): тесты перед полным количеством — смотреть ролики, 👍/👎 + коммент по
каждому, общий вердикт «Да, запускай / Нет, переделать» + коммент → отправить отзыв в выбранный чат Claude
(доставка — claude_tab.ask: в настоящий чат приложения, когда ПК свободен).

Где тесты: output/_work/<ID>/test/ — ролики (*.mp4) и карусели (sort_<слайд>_<n>_<ID>.jpg или подпапки со слайдами).
Название и пояснение: output/_work/<ID>/test/info.json {"title", "note", "chat"} → иначе из страниц review.html,
которые чаты делали раньше (<section class="card" data-id="ID"> … <h2>…</h2> … <div class="note">…</div>).
Оценки хранятся на сервере: output/_work/test_reviews.json (одинаково на телефоне и на ПК).
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output" / "_work"
STORE = WORK / "test_reviews.json"
VID = {".mp4", ".mov"}
IMG = {".jpg", ".jpeg", ".png", ".webp"}
LOCK = threading.Lock()
_cache: dict = {"t": 0.0, "sets": [], "titles": {}, "tt": 0.0}

_CARD = re.compile(r'<section class="card" data-id="([^"]+)">(.*?)</section>', re.S)
_H2 = re.compile(r'<h2>(?:<span class="id">[^<]*</span>)?\s*(.*?)</h2>', re.S)
_NOTE = re.compile(r'<div class="note">(.*?)</div>', re.S)
_TAG = re.compile(r"<[^>]+>")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub("", s))).strip()


def review_titles() -> dict[str, dict]:
    """Названия и пояснения тестов из старых review.html (свежая страница важнее)."""
    if time.time() - _cache["tt"] < 120:
        return _cache["titles"]
    pages = sorted(list(WORK.glob("review_*/review.html")) + list(WORK.glob("*/review/review.html")) +
                   list(WORK.glob("*/review.html")), key=lambda p: p.stat().st_mtime)
    out: dict[str, dict] = {}
    for p in pages:
        try:
            s = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for pid, body in _CARD.findall(s):
            h2, note = _H2.search(body), _NOTE.search(body)
            out[pid] = {"title": _clean(h2.group(1)) if h2 else "", "note": _clean(note.group(1)) if note else ""}
        # страница одного проекта (<ID>/review/review.html или review_<ID>/review.html) — заголовок <h1>
        own = p.parent.parent.name if p.parent.name == "review" else (re.fullmatch(r"review_(\d{3,5})", p.parent.name) or [None, None])[1]
        h1 = re.search(r"<h1>(.*?)</h1>", s, re.S)
        if own and h1 and not (out.get(own) or {}).get("title"):
            out[own] = {"title": re.sub(r"^POST-?\d+\s*", "", _clean(h1.group(1))), "note": ""}
    _cache.update(titles=out, tt=time.time())
    return out


def _info(d: Path) -> dict:
    try:
        return json.loads((d / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def phase(tid: str, its: list[dict] | None = None) -> str:
    """Тест выдан или чат ещё проверяет (юзер 21.12: «есть разница между "готово, но проверяю" и "полностью выдан тест"»).
    checking — в info.json "ready": false: чат ещё проверяет/переделывает → на сайте «⏳ проверяется», в Телеграм не шлём;
    ready    — "ready": true и файлы не новее отметки (python tests_tab.py ready <ID>) → в Телеграм сразу;
    auto     — отметки нет (старые чаты) или файлы новее неё → в Телеграм после 1 мин тишины папки."""
    d = WORK / tid / "test"
    info = _info(d)
    if info.get("ready") is False:
        return "checking"
    if info.get("ready") is True:
        newest = 0.0
        for it in its if its is not None else items(tid):
            for r in it["files"]:
                try:
                    newest = max(newest, (d / r).stat().st_mtime)
                except OSError:
                    pass
        if float(info.get("ready_t") or 0) >= newest - 1:
            return "ready"
    return "auto"


def set_phase(tid: str, ready: bool) -> dict:
    """python tests_tab.py checking <ID> — до первого файла теста или переделки; ready <ID> — всё проверил, выдаю."""
    d = WORK / tid / "test"
    d.mkdir(parents=True, exist_ok=True)
    info = _info(d)
    info["ready"] = ready
    if ready:
        info["ready_t"] = time.time()
    else:
        info.pop("ready_t", None)
    tmp = d / "info.json.tmp"
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / "info.json")
    return info


def items(tid: str) -> list[dict]:
    """Что смотреть в тесте: ролики по одному, карусели группами слайдов (ключ car:<группа>)."""
    d = WORK / tid / "test"
    if not d.is_dir():
        return []
    vids, cars = [], {}
    for f in sorted(d.rglob("*"), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.as_posix())]):
        if not f.is_file() or ".part" in f.name:
            continue
        rel = f.relative_to(d).as_posix()
        if any(x.startswith(("_", ".")) for x in rel.split("/")) or f.name.lower().startswith(("sheet", "qa_", "contact")):
            continue                                       # test/_old/, служебные листы QA — не показываем
        ext = f.suffix.lower()
        if ext in VID:
            vids.append({"key": rel, "files": [rel], "v": True})
        elif ext in IMG:
            if "/" in rel:
                g = rel.split("/")[0]
            else:
                m = re.match(r"sort_\d+_(\d+)_", f.name)
                g = f"карусель {m.group(1)}" if m else f.stem
            cars.setdefault(g, []).append(rel)
    out = vids + [{"key": "car:" + g, "files": fs, "v": False, "g": g} for g, fs in cars.items()]
    return out


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def review(tid: str) -> dict:
    with LOCK:
        return _load().get(tid) or {}


_scan: dict[str, tuple[float, dict]] = {}                 # ID → (время папки test, разобранное) — для старых тестов


def sets(delivered_ids: dict[str, float]) -> list[dict]:
    """Все папки тестов, свежие первыми. delivered_ids: ID → когда сдан (из _примеры)."""
    titles, store = review_titles(), _load()
    out, now = [], time.time()
    for d in WORK.glob("*/test"):
        tid = d.parent.name
        try:
            dm = d.stat().st_mtime
        except OSError:
            continue
        c = _scan.get(tid)
        if c and c[0] == dm and now - c[1]["mt"] > 3 * 86400:
            mt, its, info, ph = c[1]["mt"], c[1]["its"], c[1]["info"], c[1]["ph"]   # старые тесты не перечитываем (юзер 21.12: скорость)
        else:
            try:
                mt = max((f.stat().st_mtime for f in d.rglob("*") if f.is_file()), default=0)
            except OSError:
                continue
            its = items(tid) if mt else []
            info = _info(d)
            ph = phase(tid, its) if its else "auto"
            _scan[tid] = (dm, dict(mt=mt, its=its, info=info, ph=ph))
        if not mt or not its:
            continue
        t = titles.get(tid) or {}
        r = store.get(tid) or {}
        marks = r.get("items") or {}
        out.append(dict(
            id=tid, title=info.get("title") or t.get("title") or "", t=mt, first=its[0]["files"][0], phase=ph,
            n_vid=sum(1 for i in its if i["v"]), n_car=sum(1 for i in its if not i["v"]),
            verdict=r.get("verdict") or "", sent=(r.get("sent") or [])[-1:] or None,
            up=sum(1 for m in marks.values() if m.get("v") == "up"), down=sum(1 for m in marks.values() if m.get("v") == "down"),
            delivered=delivered_ids.get(re.match(r"\d+", tid).group(0) if re.match(r"\d+", tid) else tid, 0) > mt))
    out.sort(key=lambda s: -s["t"])
    return out


def mark(tid: str, key: str, v: str | None, c: str | None) -> dict:
    """Оценка ролика/карусели (key) или всего теста (key == "")."""
    if not (WORK / tid / "test").is_dir():
        return {"ok": False, "msg": "нет такого теста"}
    with LOCK:
        d = _load()
        r = d.setdefault(tid, {})
        if key:
            m = r.setdefault("items", {}).setdefault(key, {})
            if v is not None:
                m["v"] = v if v in ("up", "down") else ""
            if c is not None:
                m["c"] = c[:4000]
        else:
            if v is not None:
                r["verdict"] = v if v in ("yes", "no") else ""
            if c is not None:
                r["comment"] = c[:8000]
        r["t"] = time.time()
        _save(d)
    return {"ok": True}


def message(tid: str, title: str) -> str:
    """Текст отзыва для чата."""
    r = review(tid)
    marks = r.get("items") or {}
    its = items(tid)
    verdict = {"yes": "✅ ДА — запускай полное количество", "no": "❌ НЕТ — переделать тесты"}.get(r.get("verdict"), "без общего вердикта")
    lines = [f"Отзыв по тестам {tid}" + (f" ({title})" if title else "") + " — с дашборда, вкладка «Тесты».",
             f"Итог: {verdict}"]
    if (r.get("comment") or "").strip():
        lines.append(f"Комментарий: {r['comment'].strip()}")
    rows = []
    for i in its:
        m = marks.get(i["key"]) or {}
        if not (m.get("v") or (m.get("c") or "").strip()):
            continue
        name = i["key"][4:] if i["key"].startswith("car:") else i["key"]
        mark_s = {"up": "👍", "down": "👎"}.get(m.get("v"), "💬")
        rows.append(f"• {name} — {mark_s}" + (f" {m['c'].strip()}" if (m.get("c") or "").strip() else ""))
    if rows:
        up = sum(1 for m in marks.values() if m.get("v") == "up")
        down = sum(1 for m in marks.values() if m.get("v") == "down")
        lines.append(f"По роликам (👍 {up} · 👎 {down} из {len(its)}):")
        lines += rows
    lines.append(f"Папка тестов: output/_work/{tid}/test/")
    return "\n".join(lines)


def record_sent(tid: str, chat_id: str, chat_title: str, text: str) -> None:
    with LOCK:
        d = _load()
        r = d.setdefault(tid, {})
        r.setdefault("sent", []).append({"t": time.time(), "chat": chat_id, "title": chat_title, "text": text})
        _save(d)


def guess_chat(tid: str, chats: list[dict], turns) -> str | None:
    """Какой чат делал тесты: info.json → название чата с ID → свежий ход, где упоминается ID."""
    want = _info(WORK / tid / "test").get("chat")
    if want:
        c = next((c for c in chats if c["title"] == want or c["id"] == want), None)
        if c:
            return c["id"]
    num = re.match(r"\d+", tid)
    key = num.group(0) if num else tid
    c = next((c for c in chats if key in c["title"]), None)
    if c:
        return c["id"]
    best, best_t = None, ""
    for c in chats[:12]:
        try:
            for t in turns(c):
                if key in t.get("q", "") or key in t.get("a", ""):
                    if t.get("t", "") > best_t:
                        best, best_t = c["id"], t.get("t", "")
        except OSError:
            continue
    return best


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] in ("checking", "ready"):
        tid = sys.argv[2]
        set_phase(tid, sys.argv[1] == "ready")
        print(f"тесты {tid}: {'выданы — уйдут в Телеграм сразу' if sys.argv[1] == 'ready' else 'проверяются — на сайте «⏳ проверяется», в Телеграм не идут'}")
    else:
        print("python tests_tab.py checking <ID>   # кладу/переделываю тесты, ещё проверяю\n"
              "python tests_tab.py ready <ID>      # всё проверил — выдать (сайт + Телеграм сразу)")
