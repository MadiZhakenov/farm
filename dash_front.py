"""Передний процесс дашборда (юзер 21.12: «все вкладки < 0,1 с под нагрузкой»).

Раньше всё жило в одном процессе: фоновые круги (NAS, превью, проекты, Телеграм, ClickUp, процессы) держали GIL,
и запрос страницы ждал их по 10–30 с, пока партия грузит процессор на 100 %. Теперь два процесса:
  - рабочий — `progress_server.py --worker` на 127.0.0.1:8769: все фоновые круги и все расчёты, как было;
  - передний (этот) — 8767 (без пароля) и 8768 (с паролем, наружу через Tailscale): отдаёт готовые ответы из памяти
    (gzip + ETag → 304), а свежими их держит сам в фоне: вкладку смотрят — данные обновляются каждые 1–15 с,
    не смотрят — раз в 5–30 мин. Что изменилось — сразу толкает в страницу (SSE /api/events), страница
    перерисовывается без ожидания своего опроса. Кнопки (POST) идут в рабочий напрямую, после них данные той же
    вкладки берутся заново.
  - страницы, примеры, превью и вход — передний отдаёт сам (это чтение файлов).
  - кэш переживает перезапуск (output/_work/_dash_front_cache.pkl): после старта вкладки открываются сразу.
  - рабочий упал — передний поднимает его заново и пока отдаёт последнее.
"""
from __future__ import annotations

import gzip
import hashlib
import http.client
import os
import pickle
import queue
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path

import psutil

WORKER = ["127.0.0.1", 8769]       # порт меняется на запасной, если прежний рабочий застрял мёртвым (29.12)
SPARE = (8769, 8770, 8771, 8772)
WATCH = 600                       # вкладку открывали за последние 10 мин — держим её данные свежими
EVERY = [("/api/log", 2.0), ("/api/push", 10.0), ("/api/decide/count", 5.0), ("/api/decide", 1.5), ("/api/checks", 2.0), ("/api/claude/thread", 1.0), ("/api/status", 1.5), ("/api/tests/one", 3.0), ("/api/tests", 2.0),
         ("/api/queue", 2.0), ("/api/delivered", 3.0), ("/api/claude/chats", 4.0), ("/api/projects/one", 15.0),
         ("/api/projects", 10.0), ("/api/tasks/one", 30.0), ("/api/tasks", 10.0), ("/api/examples", 60.0),
         ("/api/trends", 30.0)]
IDLE = [("/api/projects/one", 1800.0), ("/api/tests/one", 1800.0), ("/api/tasks/one", 1800.0),
        ("/api/examples", 3600.0), ("/api/claude/thread", 900.0)]
IDLE_DEFAULT = 300.0
DROP = 2 * 86400                  # ключ, который 2 дня никто не спрашивал (поиск, старый чат), — забываем

S = None                          # модуль progress_server (передаётся из его main)
CACHE: dict[str, "Ent"] = {}
LOCK = threading.Lock()
POOL = ThreadPoolExecutor(6, thread_name_prefix="fresh")
PREF = ThreadPoolExecutor(1, thread_name_prefix="prefetch")   # заранее — по одному, чтобы не грузить рабочий
SUBS: list[queue.Queue] = []
SUBS_LOCK = threading.Lock()
PERF: deque = deque(maxlen=400)   # (время, ключ, мс ответа)
STATE = {"dirty": False, "worker_ok": True, "worker_t": 0.0, "started": time.time(), "restarts": 0}


class Ent:
    __slots__ = ("key", "gz", "etag", "ctype", "t", "treq", "busy", "stale", "gen", "ms")

    def __init__(self, key: str):
        self.key, self.gz, self.etag, self.ctype = key, b"", "", "application/json; charset=utf-8"
        self.t = self.treq = self.ms = 0.0
        self.busy, self.stale, self.gen = False, False, 0


def _pick(table: list, key: str, default: float) -> float:
    for pre, v in table:
        if key.startswith(pre):
            return v
    return default


def norm_key(path: str) -> tuple[str, bool]:
    """/api/x?b=2&a=1&fresh=1 → ('/api/x?a=1&b=2', True). fresh — взять у рабочего сейчас, минуя кэш."""
    u = urllib.parse.urlsplit(path)
    qs = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in ("fresh", "_")]
    fresh = urllib.parse.parse_qs(u.query).get("fresh", [""])[0] == "1"
    q = urllib.parse.urlencode(sorted(qs), quote_via=urllib.parse.quote)
    return u.path + ("?" + q if q else ""), fresh


# ---------------------------------------------------------------------------------------------- рабочий процесс
def _worker_req(method: str, path: str, headers: dict, body=None, n: int = 0, timeout: float = 120):
    c = http.client.HTTPConnection(*WORKER, timeout=timeout)
    try:
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in headers.items():
            c.putheader(k, v)
        if method == "POST":
            c.putheader("Content-Length", str(n))
        c.endheaders()
        if body is not None:
            left = n
            while left > 0:
                b = body.read(min(1 << 20, left))
                if not b:
                    break
                c.send(b)
                left -= len(b)
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        c.close()


def refresh(key: str, bg: bool = True, fresh: bool = False) -> tuple[int, dict, bytes] | None:
    """Взять ключ у рабочего. Изменилось — запомнить и толкнуть в страницы. Не 200 — вернуть как есть, кэш не трогать."""
    with LOCK:
        e = CACHE.get(key)
        gen = e.gen if e else 0
    t0 = time.time()
    try:
        # fresh=1 — рабочему тоже: иначе он ответит из своей памяти (F5 на странице, «перечитать документ», 22.12)
        st, hd, body = _worker_req("GET", key + (("&" if "?" in key else "?") + "fresh=1" if fresh else ""), {"Host": "127.0.0.1", "Accept-Encoding": "gzip",
                                                **({"X-Bg": "1"} if bg else {})})
    except (OSError, http.client.HTTPException):
        STATE["worker_ok"] = False
        if e:
            e.busy = False
        return None
    STATE["worker_ok"], STATE["worker_t"] = True, time.time()
    if st != 200:
        if e:
            e.busy = False
        return st, hd, body
    raw = gzip.decompress(body) if hd.get("content-encoding") == "gzip" else body
    etag = '"' + hashlib.blake2b(raw, digest_size=10).hexdigest() + '"'
    changed = False
    with LOCK:
        e = CACHE.get(key)
        if e is None:
            e = CACHE[key] = Ent(key)
        if etag != e.etag:
            e.gz = body if hd.get("content-encoding") == "gzip" else gzip.compress(raw, 5, mtime=0)
            e.etag, changed = etag, True
            STATE["dirty"] = True
        e.ctype = hd.get("content-type") or e.ctype
        e.t, e.ms, e.busy = time.time(), (time.time() - t0) * 1000, False
        if e.gen == gen:
            e.stale = False
    if changed:
        notify(key)
    return st, hd, body


def kick(key: str, pool: ThreadPoolExecutor = POOL) -> None:
    with LOCK:
        e = CACHE.get(key)
        if e is None:
            e = CACHE[key] = Ent(key)
        if e.busy:
            return
        e.busy = True
    pool.submit(refresh, key)


def notify(key: str) -> None:
    with SUBS_LOCK:
        for q in list(SUBS):
            try:
                q.put_nowait(key)
            except queue.Full:
                pass


def refresher() -> None:
    """Свежесть: смотрят вкладку — раз в 1–15 с (по ключу), не смотрят — раз в 5–60 мин."""
    while True:
        now = time.time()
        with LOCK:
            items = list(CACHE.items())
        for key, e in items:
            if e.busy or not e.etag:
                continue
            if now - e.treq > DROP and now - e.t > DROP:
                with LOCK:
                    CACHE.pop(key, None)
                continue
            iv = _pick(EVERY, key, 5.0) if now - e.treq < WATCH else _pick(IDLE, key, IDLE_DEFAULT)
            if e.stale or now - e.t > iv:
                kick(key, POOL if now - e.treq < WATCH else PREF)
        time.sleep(0.5)


def prefetch() -> None:
    """Карточки проектов за 7 дней, все тесты и задачи — заранее: первое нажатие открывается сразу, без расчёта."""
    import json
    while True:
        miss = False
        try:
            want: list[str] = []
            for lst, mk in (("/api/projects", lambda d: [f"/api/projects/one?id={urllib.parse.quote(str(p['id']), safe='')}"
                                                       for p in d.get("projects", [])
                                                       if time.time() - (p.get("last") or 0) < 8 * 86400]),
                            ("/api/tests", lambda d: [f"/api/tests/one?id={urllib.parse.quote(str(s['id']), safe='')}"
                                                    for s in d.get("sets", [])]),
                            ("/api/claude/chats", lambda d: [f"/api/claude/thread?c={urllib.parse.quote(str(x['id']), safe='')}"
                                                           for x in d.get("chats", []) if x.get("id")]),
                            ("/api/delivered", lambda d: [f"/api/examples?d={urllib.parse.quote(str(p['dir']), safe='')}"
                                                        for p in d.get("projects", []) if p.get("samples") and p.get("dir")
                                                        and time.time() - (p.get("at") or 0) < 8 * 86400]),
                            ("/api/tasks", lambda d: [f"/api/tasks/one?id={urllib.parse.quote(str(t.get('cid') or t['id']), safe='')}"
                                                    for t in (d.get("tasks") if isinstance(d, dict) else d) or []
                                                    if isinstance(t, dict) and t.get("id")])):
                e = CACHE.get(lst)
                if e is None or not e.gz:
                    kick(lst, PREF)
                    miss = True
                    continue
                try:
                    want += mk(json.loads(gzip.decompress(e.gz)))
                except (ValueError, OSError, KeyError, TypeError):
                    pass
            for k in want:
                k = norm_key(k)[0]
                if k not in CACHE:
                    kick(k, PREF)
        except Exception as ex:  # noqa: BLE001
            print("prefetch:", type(ex).__name__, ex, flush=True)
        time.sleep(5 if miss else 60)


def keeper() -> None:
    """Рабочий жив? Нет — поднять. Кэш на диск раз в минуту (после перезапуска вкладки открываются сразу)."""
    last_save = 0.0
    while True:
        if _worker_stuck() or not _worker_alive():
            _start_worker()
        if STATE["dirty"] and time.time() - last_save > 60:
            save_cache()
            last_save = time.time()
        time.sleep(5)


def _dead_owner(port: int) -> bool:
    """Порт держит процесс, который уже завершён, но не отпущен Windows: поток ждёт ответа NAS (29.12, рабочего сняли, а
    порт 8769 и замок остались за ним — сайт час бы отдавал старое). Живого рабочего так не определить: два рядом нельзя."""
    if os.name != "nt":
        return False
    import ctypes
    try:
        pid = next((c.pid for c in psutil.net_connections("tcp4") if c.status == psutil.CONN_LISTEN and c.laddr.port == port), None)
    except (OSError, psutil.Error):
        return False
    if not pid:
        return False
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong(259)
    ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return bool(ok) and code.value != 259                  # 259 — ещё работает


def _worker_stuck() -> bool:
    """Нынешний порт застрял за мёртвым рабочим → перейти на первый свободный запасной."""
    if not _dead_owner(WORKER[1]):
        return False
    for p in SPARE:
        if p != WORKER[1] and not _dead_owner(p):
            print(f"рабочий на {WORKER[1]} застрял мёртвым — порт {p}", flush=True)
            WORKER[1] = p
            return True
    return False


def _worker_alive() -> bool:
    import socket
    try:
        socket.create_connection(tuple(WORKER), timeout=3).close()
        return True
    except OSError:
        return False


def _start_worker() -> None:
    py = S.ROOT / ".venv" / "Scripts" / ("pythonw.exe" if os.name == "nt" else "python")
    if not py.exists():
        py = Path(sys.executable)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([str(py), "-X", "utf8", "progress_server.py", "--worker", "--port", str(WORKER[1])], cwd=S.ROOT, creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    STATE["restarts"] += 1
    for _ in range(60):
        if _worker_alive():
            return
        time.sleep(0.5)


CACHE_FILE = None


def save_cache() -> None:
    with LOCK:
        data = {k: (e.gz, e.etag, e.ctype, e.t, e.treq) for k, e in CACHE.items() if e.etag}
        STATE["dirty"] = False
    tmp = CACHE_FILE.with_suffix(".tmp")
    try:
        with open(tmp, "wb") as f:
            pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(CACHE_FILE)
    except OSError:
        pass


def load_cache() -> None:
    try:
        with open(CACHE_FILE, "rb") as f:
            data = pickle.load(f)                         # свой файл, пишет только этот процесс
    except (OSError, pickle.PickleError, EOFError, ValueError):
        return
    for k, (gz, etag, ctype, t, treq) in data.items():
        e = Ent(k)
        e.gz, e.etag, e.ctype, e.t, e.treq = gz, etag, ctype, t, treq
        e.stale = False
        CACHE[k] = e


# ---------------------------------------------------------------------------------------------- ответы страницам
def _send(h, code: int, body: bytes, ctype: str, extra: tuple = ()) -> None:
    try:
        h.send_response(code)
        h.send_header("Content-Type", ctype)
        for k, v in extra:
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        if body:
            h.wfile.write(body)
    except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
        pass


def api_get(h) -> None:
    t0 = time.time()
    key, fresh = norm_key(h.path)
    with LOCK:
        e = CACHE.get(key)
        if e:
            e.treq = t0
    if fresh or e is None or not e.etag or e.stale:
        res = refresh(key, bg=False, fresh=fresh)
        if res is None and (e is None or not e.etag):
            return _send(h, 503, b'{"error": "worker"}', "application/json")
        if res is not None and res[0] != 200:
            st, hd, body = res
            ex = (("Content-Encoding", "gzip"),) if hd.get("content-encoding") == "gzip" else ()
            return _send(h, st, body, hd.get("content-type") or "application/json", ex)
        with LOCK:
            e = CACHE[key]
            e.treq = t0
    elif time.time() - e.t > _pick(EVERY, key, 5.0):
        kick(key)                                          # отдаём сейчас, свежее — следом (и толчком в страницу)
    tag = e.etag
    if (h.headers.get("If-None-Match") or "") == tag:
        _send(h, 304, b"", e.ctype, (("ETag", tag), ("Cache-Control", "no-cache")))
    elif "gzip" in (h.headers.get("Accept-Encoding") or ""):
        _send(h, 200, e.gz, e.ctype, (("Content-Encoding", "gzip"), ("Vary", "Accept-Encoding"), ("ETag", tag),
                                      ("Cache-Control", "no-cache")))
    else:
        _send(h, 200, gzip.decompress(e.gz), e.ctype, (("Vary", "Accept-Encoding"), ("ETag", tag),
                                                       ("Cache-Control", "no-cache")))
    PERF.append((t0, key.split("?")[0], (time.time() - t0) * 1000))


def events(h) -> None:
    """SSE: «изменилось /api/…» — страница сразу берёт свежее (без ожидания своего опроса)."""
    q: queue.Queue = queue.Queue(maxsize=200)
    with SUBS_LOCK:
        SUBS.append(q)
    try:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream; charset=utf-8")
        h.send_header("Cache-Control", "no-cache")
        h.send_header("X-Accel-Buffering", "no")
        h.end_headers()
        h.wfile.write(b"retry: 3000\n\n")
        h.wfile.flush()
        while True:
            try:
                k = q.get(timeout=15)
                h.wfile.write(f"data: {k}\n\n".encode("utf-8"))
            except queue.Empty:
                h.wfile.write(b": ping\n\n")
            h.wfile.flush()
    except (OSError, ValueError):
        pass
    finally:
        with SUBS_LOCK:
            if q in SUBS:
                SUBS.remove(q)


def perf() -> dict:
    """Самопроверка скорости: ответ страницам по вкладкам, возраст данных и время расчёта у рабочего."""
    now = time.time()
    fam: dict[str, list[float]] = {}
    for t, k, ms in list(PERF):
        if now - t < 600:
            fam.setdefault(k, []).append(ms)
    with LOCK:
        ents = list(CACHE.values())
    data: dict[str, dict] = {}
    for e in ents:
        if now - e.treq > WATCH:
            continue
        k = e.key.split("?")[0]
        d = data.setdefault(k, {"age": 0.0, "calc_ms": 0.0})
        d["age"] = max(d["age"], round(now - e.t, 1))
        d["calc_ms"] = max(d["calc_ms"], round(e.ms))
    out = {}
    for k in sorted(set(fam) | set(data)):
        v = sorted(fam.get(k, []))
        out[k] = dict(n=len(v), p50=round(v[len(v) // 2], 1) if v else None, max=round(v[-1], 1) if v else None,
                      **data.get(k, {}))
    return dict(now=now, worker_ok=STATE["worker_ok"], restarts=STATE["restarts"], keys=len(ents), subs=len(SUBS),
                up=round(now - STATE["started"]), api=out)


def api_post(h) -> None:
    n = int(h.headers.get("Content-Length") or 0)
    hd = {k: h.headers.get(k) for k in ("Host", "Origin", "X-Forwarded-Host", "X-Farm", "Content-Type",
                                        "Sec-Fetch-Site") if h.headers.get(k)}
    hd.setdefault("Host", "127.0.0.1")
    try:
        st, rh, body = _worker_req("POST", h.path, hd, h.rfile, n, timeout=900)
    except (OSError, http.client.HTTPException):
        return _send(h, 503, b'{"ok": false, "msg": "dashboard worker is restarting"}', "application/json")
    area = (h.path.split("?")[0].strip("/").split("/") + ["", ""])[1]
    if area:                                               # нажали кнопку — данные этой вкладки берём заново
        with LOCK:
            for k, e in CACHE.items():
                if k.startswith(f"/api/{area}") or (area == "tests" and k.startswith("/api/projects")):
                    e.stale, e.gen = True, e.gen + 1
        for k in [k for k, e in list(CACHE.items()) if e.stale and time.time() - e.treq < WATCH]:
            kick(k)
    _send(h, st, body, rh.get("content-type") or "application/json")


def front_get(h) -> None:
    path = urllib.parse.urlsplit(h.path).path
    if path == "/api/events":
        return events(h)
    if path == "/api/dash_perf":
        import json
        return _send(h, 200, json.dumps(perf(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8",
                     (("Cache-Control", "no-store"),))
    if path.startswith("/api/"):
        return api_get(h)
    return S.H.do_GET(h)                                   # страницы, примеры, превью, значки — файлы, рабочий не нужен


def run(mod) -> int:
    global S, CACHE_FILE
    S = mod
    CACHE_FILE = S.ROOT / "output" / "_work" / "_dash_front_cache.pkl"
    try:
        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS if os.name == "nt" else -10)
    except (OSError, psutil.Error):
        pass
    load_cache()
    if not _worker_alive():
        threading.Thread(target=_start_worker, daemon=True).start()

    class FH(S.H):
        disable_nagle_algorithm = True                     # заголовки и тело — без задержки Нагла

        def do_GET(self):
            front_get(self)

        def do_POST(self):
            api_post(self)

    class FHA(S.HA):
        disable_nagle_algorithm = True

        def inner_get(self):
            front_get(self)

        def inner_post(self):
            api_post(self)

    for fn in (refresher, prefetch, keeper):
        threading.Thread(target=fn, daemon=True).start()
    ThreadingHTTPServer.daemon_threads = True
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", S.PUBLIC_PORT), FHA).serve_forever, daemon=True).start()
    print(f"прогресс: http://localhost:{S.PORT} · с паролем: http://localhost:{S.PUBLIC_PORT} · рабочий: {WORKER[1]}",
          flush=True)
    try:
        ThreadingHTTPServer(("127.0.0.1", S.PORT), FH).serve_forever()
    finally:
        save_cache()
    return 0
