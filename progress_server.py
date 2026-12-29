#!/usr/bin/env python3
"""Прогресс генерации: локальная страница со всеми проектами, которые сейчас пишутся в output/.
  - «Сейчас идёт»: запущенные build_/redo_/make_-скрипты: цель (-n / --range / число в имени папки), сколько готово за этот запуск,
    скорость за последние 3 мин, сколько ждать;
  - «Папки за сутки»: все папки output/, куда писали за последние 24 ч, с прогрессом к числу в имени (…_100 → 100).
Единица — ролик (mp4), карусель (подпапка с картинками) или карусель из плоских слайдов (sort_<слайд>_<номер>_…).
  python progress_server.py          # http://localhost:8767 (без пароля, только с этого ПК)
                                     # http://localhost:8768 — то же с паролем: его выставляем наружу (Tailscale Funnel)
  python progress_server.py --set-password [пароль]   # свой или случайный пароль → output/_work/dashboard_password.txt
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

import check_tab
import claude_tab
import clickup_api
import decide_tab
import events_tab
import projects_tab
import tasks_tab
import tests_tab
import tg_notify
import trends_tab

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
PORT = 8767
WORKER_PORT = 8769                                  # рабочий процесс (--worker): фоновые круги и расчёты, только для 8767/8768
PUBLIC_PORT = 8768                                   # вход с паролем — единственный порт, который смотрит наружу
AUTH_FILE = OUT / "_work" / "dashboard_auth.json"     # хеш пароля + ключ подписи сессий
PASS_FILE = OUT / "_work" / "dashboard_password.txt"  # сам пароль — чтобы юзер мог его посмотреть
COOKIE, SESSION_DAYS = "farm_dash", 365
# «Добавить на главный экран»: браузер берёт эти файлы без входа (описание приложения запрашивается без cookie)
PUBLIC_FILES = {"/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
                "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png"),
                "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
                "/apple-touch-icon-precomposed.png": ("apple-touch-icon.png", "image/png"),
                "/favicon.ico": ("icon-192.png", "image/png"),
                "/nav.js": ("nav.js", "text/javascript; charset=utf-8"),   # меню ☰ вкладок, общее для всех страниц
                "/sw.js": ("sw.js", "text/javascript; charset=utf-8")}     # мгновенное открытие на телефоне (21.12)
APP_HEAD = """<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" type="image/png" href="/icon-192.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Прогресс">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<meta name="theme-color" content="#111317">"""

# ---------------------------------------------------------------- загрузка компьютера (раз в 2 с, история 10 мин)
SYS_EVERY, SYS_KEEP = 2.0, 300
SYS_HIST: deque = deque(maxlen=SYS_KEEP)
SYS_INFO: dict = {}


def gpu_now() -> dict:
    """nvidia-smi: загрузка видеокарты, блоки сборки (кодирования) и чтения (декодирования) видео, память, температура."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,utilization.encoder,utilization.decoder,"
                            "memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name, g, enc, dec, mu, mt, temp = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        SYS_INFO.update(gpu_name=name, vram_total=round(float(mt) / 1024, 1))
        return dict(gpu=float(g), enc=float(enc), dec=float(dec), vram=round(float(mu) / 1024, 2), temp=float(temp))
    except Exception:                                   # noqa: BLE001 — нет видеокарты/драйвера: просто без этих графиков
        return {}


_IG: dict = {}


def igpu_now() -> dict:
    """Встроенная графика ПК (Intel в процессоре, Quick Sync) — счётчики Windows «GPU Engine» по адаптеру, который не
    NVIDIA (NVIDIA — тот, у кого занята своя память). ig3d — расчёты/масштаб, igv — распаковка и кодирование видео."""
    try:
        if "p" not in _IG:
            from core.farm_node import _Pdh, _gpu_names

            class P(_Pdh):
                def _open(self):
                    super()._open()
                    h = self.ct.c_void_p()
                    if not self.pdh.PdhAddEnglishCounterW(self.q, self.ct.c_wchar_p(r"\GPU Adapter Memory(*)\Dedicated Usage"),
                                                          0, self.ct.byref(h)):
                        self.c["ded"] = h
                    self.pdh.PdhCollectQueryData(self.q)
            names = [n for n in _gpu_names() if "nvidia" not in n.lower()]
            if not names:
                _IG["p"] = None
            else:
                SYS_INFO["igpu_name"] = names[0]
                _IG["p"] = P()
            return {}
        p = _IG["p"]
        if p is None or "eng" not in p.c or "ded" not in p.c:
            return {}
        if time.time() - p.t_open > 30:                     # новые процессы — новые экземпляры счётчиков
            p.pdh.PdhCloseQuery(p.q)
            p._open()
            return _IG.get("last", {})
        p.pdh.PdhCollectQueryData(p.q)
        ded = {n.split("luid_")[1].split("_phys")[0]: v for n, v in p._array(p.c["ded"]) if "luid_" in n}
        if not ded:
            return _IG.get("last", {})
        nv = max(ded, key=ded.get)
        per: dict = {}
        for name, v in p._array(p.c["eng"]):                # pid_…_luid_…_phys_0_eng_3_engtype_VideoDecode
            m = name.split("_engtype_")
            if len(m) != 2 or "_luid_" not in name:
                continue
            luid = name.split("_luid_")[1].split("_phys")[0]
            if luid != nv:
                kind = "igv" if m[1].startswith("Video") else ("ig3d" if m[1].split("_")[0] in ("3D", "Compute") else None)
                if kind:
                    per[(luid, kind)] = per.get((luid, kind), 0.0) + v
        out = {"ig3d": 0.0, "igv": 0.0}
        for (_, kind), v in per.items():
            out[kind] = round(max(out[kind], min(100.0, v)), 1)
        _IG["last"] = out
        return out
    except Exception:                                   # noqa: BLE001 — нет счётчиков: просто без этой плитки
        return _IG.get("last", {})


def sampler() -> None:
    psutil.cpu_percent(interval=None)
    while True:
        time.sleep(SYS_EVERY)
        vm = psutil.virtual_memory()
        SYS_INFO["ram_total"] = round(vm.total / 2 ** 30, 1)
        g = gpu_now()
        if g and g["vram"] < 0.05 and SYS_HIST and "vram" in SYS_HIST[-1]:
            # драйвер иногда отдаёт все нули разом (память видеокарты 0 — так не бывает): берём прошлый замер
            g = {k: SYS_HIST[-1][k] for k in ("gpu", "enc", "dec", "vram", "temp")}
        SYS_HIST.append(dict(t=round(time.time(), 1), cpu=psutil.cpu_percent(interval=None),
                             ram=round((vm.total - vm.available) / 2 ** 30, 2)) | g | igpu_now())
        read_nodes()


# ---------------------------------------------------------------- другие машины (ноутбук из общей папки)
# core/farm_node.start_load_reporter пишет output/_work/_node_load/<МАШИНА>.json раз в 3 с; копим историю тут
NODE_HIST: dict = {}
NODE_INFO: dict = {}


def read_nodes() -> None:
    for f in (OUT / "_work" / "_node_load").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        host, s = d.get("host") or f.stem, d.get("now") or {}
        # «на связи» — по времени записи файла (часы ПК): часы ноутбука отстают на ~16 с → ложное «нет связи»
        try:
            seen = f.stat().st_mtime
        except OSError:
            seen = s.get("t", 0)
        NODE_INFO[host] = {k: v for k, v in d.items() if k != "now"} | dict(seen=seen)
        h = NODE_HIST.setdefault(host, deque(maxlen=SYS_KEEP))
        if s.get("t") and (not h or s["t"] > h[-1]["t"]):
            h.append(s)


def nodes() -> list[dict]:
    """Машины, что писали загрузку последние 10 мин (online — последние 15 с)."""
    now = time.time()
    res = []
    for host, info in sorted(NODE_INFO.items()):
        if now - info.get("seen", 0) > 600:
            continue
        res.append(dict(info, online=now - info.get("seen", 0) < 15, hist=list(NODE_HIST.get(host, []))))
    return res
VID = {".mp4", ".mov"}
IMG = {".jpg", ".jpeg", ".png", ".webp"}
SKIP = {"_work", "_old"}
_recent_cache: dict = {"t": 0.0, "dirs": []}


def _tmp_name(n: str) -> bool:
    """Недописанные/проверочные файлы сборщика (x.chk.mp4, x.part.mp4, x.chk.123.part.mp4) — не готовые ролики (21.12: 503/500)."""
    n = n.lower()
    return ".part." in n or ".chk." in n or ".tmp." in n


def walk(d: Path, depth: int = 3) -> list[tuple[Path, float]]:
    out = []
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    if depth > 0:
                        out += walk(Path(e.path), depth - 1)
                elif os.path.splitext(e.name)[1].lower() in VID | IMG and not _tmp_name(e.name):
                    out.append((Path(e.path), e.stat().st_mtime))
    except OSError:
        pass
    return out


def target_of(name: str) -> int | None:
    m = re.search(r"_(\d{2,4})(?:_[a-z0-9]+)?$", name)
    return int(m.group(1)) if m else None


def units(folder: Path, files: list[tuple[Path, float]]) -> dict:
    """Сколько единиц готово: ролики, карусели-подпапки или плоские слайды."""
    vids = [f for f in files if f[0].suffix.lower() in VID]
    imgs = [f for f in files if f[0].suffix.lower() in IMG]
    if vids:
        return dict(kind="видео", done=len(vids), per=1, files=len(vids))
    if not imgs:
        return dict(kind="—", done=0, per=1, files=0)
    groups: dict = {}
    for p, _ in imgs:
        groups.setdefault(p.parent, []).append(p)
    if len(groups) > 3 and all(g != folder for g in groups):
        per = max(len(v) for v in groups.values())
        full = sum(1 for v in groups.values() if len(v) >= per)
        return dict(kind="карусели", done=full, per=per, files=len(imgs))
    toks = [re.findall(r"\d+", p.stem) for p, _ in imgs]
    n = min(len(t) for t in toks)
    per, done = 1, float(len(imgs))
    if n:
        cnt = [len({t[k] for t in toks}) for k in range(n)]
        small = sorted(x for x in cnt if 1 < x <= 12)
        per = small[0] if small and len(imgs) > 12 else 1
        if per > 1:                                          # карусели по номеру (5–6 слайдов, 2677), не слайды / макс.
            i = cnt.index(per)
            done = float(len({tuple(t[:i] + t[i + 1:n]) for t in toks}))
    return dict(kind="карусели" if per > 1 else "картинки", done=done, per=per, files=len(imgs))


def recent_dirs() -> list[Path]:
    if time.time() - _recent_cache["t"] < 30:
        return _recent_cache["dirs"]
    lim = time.time() - 24 * 3600
    res = []
    for e in os.scandir(OUT):
        if not e.is_dir() or e.name in SKIP:
            continue
        if e.stat().st_mtime >= lim:                     # только время самой папки: обход вложенных — десятки секунд
            res.append(Path(e.path))
    _recent_cache.update(t=time.time(), dirs=res)
    return res


JOB_DIRS: dict = {}                                       # (pid, старт) → папки выдачи, куда писали её ffmpeg


def ffmpeg_out_dirs(pid: int) -> set:
    """Папки выдачи (output/<папка>), куда сейчас пишут ffmpeg-потомки процесса: последний аргумент ffmpeg = файл."""
    res = set()
    try:
        kids = psutil.Process(pid).children(recursive=True)
    except psutil.Error:
        return res
    outroot = ROOT / "output"
    for c in kids:
        try:
            if not (c.name() or "").lower().startswith("ffmpeg"):
                continue
            out = Path(c.cmdline()[-1])
        except (psutil.Error, IndexError):
            continue
        if out.suffix.lower() not in VID | IMG:
            continue
        if not out.is_absolute():
            out = ROOT / out
        try:
            rel = out.resolve().relative_to(outroot.resolve())
        except ValueError:
            continue
        if len(rel.parts) >= 2 and not rel.parts[0].startswith("_"):     # output/_work — рабочие файлы, не выдача
            res.add(outroot / rel.parts[0])
    return res


def jobs() -> list[dict]:
    seen: dict = {}
    for p in psutil.process_iter(["name"]):              # cmdline только у python: у всех процессов — ~25 с на Windows
        try:
            if "python" not in (p.info["name"] or "").lower():
                continue
            p.info["cmdline"], p.info["create_time"], p.info["pid"] = p.cmdline(), p.create_time(), p.pid
            cmd = p.info["cmdline"] or []
            scr = next((c for c in cmd if c.endswith(".py")), None)
            if not scr:
                continue
            base = Path(scr).name
            if base == Path(__file__).name or base.startswith("tuner_"):
                continue
            key = " ".join(cmd[cmd.index(scr):])
            if key not in seen or p.info["create_time"] < seen[key]["start"]:
                seen[key] = dict(script=base, args=cmd[cmd.index(scr) + 1:], start=p.info["create_time"], pid=p.info["pid"],
                                 build=bool(re.match(r"(build_|redo|make_|render_|qa_)", base)))
        except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError):
            continue
    out = []
    for j in seen.values():
        a = j["args"]
        cpu = tree_cpu(j["pid"])
        # прогресс из output/_work/_qa_progress/<pid>.json (qa_batch.tick): у проверок всегда, у сборок/пересборок —
        # если скрипт его пишет (иначе считаем файлы в папках)
        # .venv\Scripts\python.exe — лаунчер: настоящий python (он пишет <pid>.json) — его дочерний процесс
        pids = [j["pid"]]
        try:
            pids += [c.pid for c in psutil.Process(j["pid"]).children(recursive=True)]
        except psutil.Error:
            pass
        pf = next((f for f in (ROOT / "output" / "_work" / "_qa_progress" / f"{q}.json" for q in pids) if f.exists()),
                  ROOT / "output" / "_work" / "_qa_progress" / f"{j['pid']}.json")
        if j["script"].startswith("qa_") or pf.exists():
            st = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {"done": 0, "total": None, "stage": ""}
            el = max(time.time() - j["start"], 1) / 60
            rate = st["done"] / el
            remain = (st["total"] or 0) - st["done"]
            out.append(dict(script=j["script"], args=st.get("stage", ""), stage=st.get("stage", ""), started=j["start"],
                            dirs=[Path(x).name for x in a if not x.startswith("-")], done=st["done"], target=st["total"],
                            rate=round(rate, 1), eta_min=round(remain / rate, 1) if rate > 0 and st["total"] else None,
                            last=pf.stat().st_mtime if pf.exists() else None, cpu=cpu, pid=j["pid"]))
            continue
        if not j["build"]:                              # проверки, распознавание, вспомогательные — без счёта файлов
            out.append(dict(kind="other", script=j["script"], args=" ".join(Path(x).name if ("/" in x or "\\" in x) else x
                                                                             for x in a)[:160],
                            started=j["start"], cpu=cpu, pid=j["pid"], dirs=[], done=0, target=None, rate=0,
                            eta_min=None, last=None))
            continue
        get = lambda k: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else None   # noqa: E731
        outd = get("--out")
        n = get("-n")
        rng = get("--range")
        target = int(n) if n and n.isdigit() else None
        if rng and re.match(r"^\d+-\d+$", rng):
            lo, hi = map(int, rng.split("-"))
            target = hi - lo + 1
        key = (j["pid"], j["start"])
        JOB_DIRS.setdefault(key, set()).update(ffmpeg_out_dirs(j["pid"]))
        dirs = [ROOT / outd] if outd else sorted(JOB_DIRS[key])
        precise = bool(dirs)
        if not dirs:                                    # без --out и без замеченных ffmpeg: папки, куда писал этот запуск,
            taken = {d for k, v in JOB_DIRS.items() if k != key for d in v}      # кроме точно чужих
            for d in recent_dirs():
                if d not in taken and any(m >= j["start"] for _, m in walk(d, 2)):
                    dirs.append(d)
        written, mts = 0, []
        for d in dirs:
            fs = [f for f in walk(d) if f[1] >= j["start"]]
            u = units(d, fs)
            written += u["done"]
            mts += [m for _, m in fs]
            if target is None and outd:                  # цель из имени папки (…_100) — только если папка задана явно
                target = target_of(d.name)
        if target is None and precise and not outd and dirs and all(target_of(d.name) for d in dirs):
            target = sum(target_of(d.name) for d in dirs)  # папки точно этой сборки: TT_100 + YT_150 → 250
        now = time.time()
        rate = sum(1 for m in mts if m >= now - 180) / 3.0
        if rate == 0 and mts:
            span = (max(mts) - j["start"]) / 60
            rate = len(mts) / span if span > 0.2 else 0
        remain = max(0, (target or 0) - written)
        out.append(dict(script=j["script"], args=" ".join(a), started=j["start"], dirs=[d.name for d in dirs], done=written, target=target,
                        precise=precise, cpu=cpu, pid=j["pid"],
                        rate=round(rate, 1), eta_min=round(remain / rate, 1) if rate > 0 and target else None,
                        last=max(mts) if mts else None))
    py_tree = set()
    for j in seen.values():
        try:
            py_tree |= {c.pid for c in psutil.Process(j["pid"]).children(recursive=True)} | {j["pid"]}
        except psutil.Error:
            pass
    lone = []
    for q in psutil.process_iter(["name", "create_time"]):
        try:
            if (q.info["name"] or "").lower().startswith("ffmpeg") and q.pid not in py_tree:
                lone.append(q)
        except psutil.Error:
            continue
    if lone:
        out.append(dict(kind="other", script=f"ffmpeg без сборщика × {len(lone)}", args="запущены из командной строки/цепочек",
                        started=min(q.info["create_time"] for q in lone), cpu=sum(tree_cpu(q.pid) for q in lone),
                        pid=lone[0].pid, dirs=[], done=0, target=None, rate=0, eta_min=None, last=None))
    out += remote_jobs()
    out.sort(key=lambda x: x["started"])
    return out


def remote_jobs() -> list[dict]:
    """Сборки других машин (ноутбук запускает сборщики из общей папки, core/farm_node.Progress): файлы
    _qa_progress/<МАШИНА>-<pid>.json, которые обновлялись последние 90 с."""
    res = []
    now = time.time()
    for pf in (ROOT / "output" / "_work" / "_qa_progress").glob("*-*.json"):
        try:
            mt = pf.stat().st_mtime
            if now - mt > 90:
                continue
            st = json.loads(pf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        started = st.get("started") or mt
        done, total = st.get("done", 0), st.get("total")
        rate = done / (max(now - started, 1) / 60)
        res.append(dict(script=f"{st.get('host', '?')}: {st.get('script', '')}", args=st.get("stage", ""),
                        stage=st.get("stage", ""), started=started, dirs=[], done=done, target=total,
                        rate=round(rate, 1), eta_min=round(((total or 0) - done) / rate, 1) if rate > 0 and total else None,
                        last=mt, cpu=0.0, pid=0, host=st.get("host")))
    return res


CPU_PREV: dict = {}


def tree_cpu(pid: int) -> float:
    """Процессор дерева процесса (сам + дочерние ffmpeg) в % всей машины с прошлого опроса."""
    try:
        pr = psutil.Process(pid)
        procs = [pr] + pr.children(recursive=True)
        tot = 0.0
        for q in procs:
            try:
                ct = q.cpu_times()
                tot += ct.user + ct.system
            except psutil.Error:
                pass
    except psutil.Error:
        return 0.0
    now = time.time()
    prev = CPU_PREV.get(pid)
    CPU_PREV[pid] = (now, tot)
    if not prev or now - prev[0] < 0.5:
        return 0.0
    return round(max(0.0, (tot - prev[1]) / (now - prev[0]) / (psutil.cpu_count() or 1) * 100), 1)


FOLDER_OLD: dict = {}                                     # (папка, старт сборки) → имена файлов, что были до неё
FOLDER_HIST: dict = {}                                    # папка → [(время, готово)] — скорость по приросту


def folders(active: dict) -> list[dict]:
    """active: имя папки → время старта сборки, которая её сейчас пишет. Пересборка поверх (сборка заменяет файлы,
    которые уже были) — считаем только файлы этого запуска, с нуля, и помечаем redo. Досборка недостающих
    (новые имена) — считаем все файлы папки, как обычно."""
    res = []
    for d in recent_dirs():
        fs = walk(d)
        if not fs:
            continue
        st = active.get(d.name)
        redo = False
        if st is not None:
            old = FOLDER_OLD.setdefault((d.name, st), {f.name for f, m in fs if m < st})
            redo = any(m >= st and f.name in old for f, m in fs)
        u = units(d, [f for f in fs if f[1] >= st] if redo else fs)
        last = max(m for _, m in fs)
        now = time.time()
        # скорость (юзер 23.11: «показывать скорость каждого тут»): файлы за последние 2 мин; если папка свежая —
        # от первого файла; единицы — как в units (карусель = per файлов)
        per = max(1, u.get("per", 1))
        cur = [m for _, m in fs if (m >= st if redo else True)]
        n2 = sum(1 for m in cur if now - m <= 120)
        first = min(cur) if cur else now
        span = min(120.0, max(30.0, now - first))
        rate = round(n2 / per / (span / 60), 1) if n2 else 0.0
        # точнее — по приросту числа готовых между опросами (время файла = конец рендера, а проверка до переноса
        # в папку под нагрузкой идёт минуту и больше — по времени файлов скорость занижалась в 1,5–2 раза)
        h = FOLDER_HIST.setdefault(d.name, [])
        if not h or now - h[-1][0] >= 5:
            h.append((now, u["done"]))
        while h and now - h[0][0] > 180:
            h.pop(0)
        old_ = [x for x in h if now - x[0] >= 60]
        if old_:
            t_, d_ = old_[-1] if now - old_[-1][0] <= 150 else old_[0]
            rate = round(max(0.0, (u["done"] - d_) / ((now - t_) / 60)), 1)
        tgt = target_of(d.name)
        eta = round((tgt - u["done"]) / rate, 1) if rate > 0 and tgt and u["done"] < tgt else None
        res.append(dict(name=d.name, **u, target=tgt, last=last, redo=redo, rate=rate, eta_min=eta,
                        active=d.name in active or now - last < 120))
    res.sort(key=lambda x: -x["last"])
    return res


def status() -> dict:
    js = jobs()
    active: dict = {}
    for j in js:                                          # папка → самый поздний старт пишущей её сборки
        for n in j["dirs"]:
            active[n] = max(active.get(n, 0), j["started"])
    ff = sum(1 for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("ffmpeg"))
    cpu = SYS_HIST[-1]["cpu"] if SYS_HIST else 0.0
    return dict(now=time.time(), cpu=cpu, ffmpeg=ff, jobs=js, folders=folders(active),
                sys=dict(SYS_INFO, every=SYS_EVERY, hist=list(SYS_HIST)), nodes=nodes())


# Данные считаются заранее в одном потоке (status() идёт ~3 с): страница — и с телефона — получает готовое сразу.
# Пока страницу смотрят (запрос за последние 2 мин) — пересчёт без пауз, иначе раз в 30 с, чтобы первое открытие тоже было мгновенным.
STATUS_CACHE: dict = {"t": 0.0, "raw": b"", "gz": b"", "want": 0.0}
STATUS_LOCK = threading.Lock()


def _refresh_status() -> None:
    raw = json.dumps(status(), ensure_ascii=False).encode("utf-8")
    STATUS_CACHE.update(t=time.time(), raw=raw, gz=gzip.compress(raw, 5))


def status_loop() -> None:
    while True:
        now = time.time()
        watched = now - STATUS_CACHE["want"] < 120
        if watched or now - STATUS_CACHE["t"] > 300:
            with STATUS_LOCK:
                try:
                    _refresh_status()
                except Exception:                       # pythonw: печатать некуда, просто следующий круг
                    pass
        time.sleep(1.0 if watched else 2.0)


def status_cached(gz: bool, bg: bool = False) -> bytes:
    if not bg:
        STATUS_CACHE["want"] = time.time()
    if not STATUS_CACHE["raw"]:                         # самый первый запрос после старта
        with STATUS_LOCK:
            if not STATUS_CACHE["raw"]:
                _refresh_status()
    return STATUS_CACHE["gz"] if gz else STATUS_CACHE["raw"]


# ---------- вкладка «Очередь»: проекты, которые ждут вечернего запуска (юзер 11.12: «запуск проектов поменяй полностью
# на очередь ожидания, которую мы делаем, когда я на вечер оставляю»). Список — output/_work/wait_queue.json,
# запуск — wait_queue_run.py (по очереди сверху вниз: ПК + ноутбук → проверка → NAS → примеры). ----------
WQ = ROOT / "output" / "_work" / "wait_queue.json"
WQ_PID = ROOT / "output" / "_work" / "wait_queue.pid"
WQ_LOG = ROOT / "output" / "_work" / "wait_queue.log"
WQ_LOCK = threading.Lock()


def _wq() -> dict:
    try:
        return json.loads(WQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": []}


def _wq_save(q: dict) -> None:
    WQ.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")


def _wq_running() -> bool:
    try:
        p = psutil.Process(int(WQ_PID.read_text()))
        return p.is_running() and any("wait_queue_run" in a for a in p.cmdline())
    except (OSError, ValueError, psutil.Error):
        return False


def queue_list() -> dict:
    run = _wq_running()
    items, hidden = [], 0
    for it in _wq()["items"]:
        if it.get("status") == "сдан":                    # сданное не показываем (юзер 18.12) — оно во вкладке «Сдано»
            hidden += 1
            continue
        fs = it.get("folders", [])
        cnt = lambda d: sum(1 for f in (ROOT / "output" / d).glob("*.mp4") if "part" not in f.name) if (ROOT / "output" / d).is_dir() else 0
        alias = {new: old for old, new in it.get("pre_rename", [])}   # …_50_p2 ещё не переименована в …_200_p2 — считаем её
        done = sum(min(n, cnt(d) or cnt(alias.get(d, d))) for d, n in fs)
        st = it.get("status", "ждёт")
        if st == "идёт" and not run and not it.get("chat"):   # chat — делает чат сам, без кнопки «Запуск»
            st = "остановлена"
        items.append(dict(id=it["id"], title=it["title"], detail=it.get("detail", ""), left=it.get("left", ""),
                          blocked=it.get("blocked", ""), need=bool(it.get("need")), skip=bool(it.get("skip")), status=st, done=done,
                          total=sum(n for _, n in fs), links=it.get("links", []), at=it.get("at", "")))
    tail = WQ_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-6:] if WQ_LOG.exists() else []
    return dict(running=run, items=items, tail=tail, delivered=hidden)


def queue_start() -> dict:
    if _wq_running():
        return dict(ok=False, msg="очередь уже идёт")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    logf = open(ROOT / "output" / "_work" / "wait_queue_run.out", "a", encoding="utf-8")
    p = subprocess.Popen([str(ROOT / ".venv" / "Scripts" / "python.exe"), "-X", "utf8", "-u", str(ROOT / "wait_queue_run.py")],
                         cwd=ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT,
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0))
    WQ_PID.write_text(str(p.pid))
    return dict(ok=True, msg="очередь запущена")


def queue_edit(op: str, iid: str) -> dict:
    with WQ_LOCK:
        q = _wq()
        its = q["items"]
        k = next((i for i, x in enumerate(its) if x["id"] == iid), None)
        if k is None:
            return dict(ok=False, msg="нет такого")
        if op in ("up", "down"):                          # меняемся с ближайшим видимым — сданные скрыты со страницы
            step = -1 if op == "up" else 1
            j = k + step
            while 0 <= j < len(its) and its[j].get("status") == "сдан":
                j += step
            if 0 <= j < len(its):
                its[j], its[k] = its[k], its[j]
        elif op == "skip":
            its[k]["skip"] = not its[k].get("skip")
        _wq_save(q)
    return dict(ok=True, msg="ok")


# ---------- вкладка «Сдано» (юзер 18.12: «список полностью проверенных и отданных проектов… не хотелось копаться в чатах
# и в файлах, чтоб убедиться»). Отчёт о сдаче — output/_примеры/<ID название>/подпись.txt (1-я строка — что сдано, дальше
# ссылки на NAS). Сверка — сам NAS: сколько роликов/каруселей реально лежит в каждой папке против числа в её имени и нет ли
# пустых файлов. NAS считается в фоне (первый проход — минуты), кэш — output/_work/delivered_cache.json, дальше — только
# изменённые и свежие папки. ----------
NAS_ROOT = r"\\192.168.11.87\Madi"
EXAMPLES = OUT / "_примеры"
DLV_CACHE = OUT / "_work" / "delivered_cache.json"
DLV: dict = {"nas": {}, "scan_t": 0.0, "pass_done": False, "err": "", "rep_t": 0.0, "rep": []}
DLV_LOCK = threading.Lock()
UNC = re.compile(r"\\\\[^\\\s]+\\[^\s,;\"'«»]+")
GDRIVE = re.compile(r"\(\s*(https://drive\.google\.com/[^\s)]+)\s*\)")
# Instagram-сдачи — ВСЕГДА ещё и на Google Drive (юзер 21.12: «не пропускай гугл драйв инстаграм»): IG-папка без ссылки
# « ( https://drive.google.com/… )» в той же строке подпись.txt → проект не «сдан» (бот и ClickUp «готово» ждут).
IG_DIR = re.compile(r"_(IG|INSTA)(_|$)", re.I)
DRIVE_RULE_T = time.mktime((2026, 12, 21, 0, 0, 0, 0, 0, -1))        # правило — для сдач с 21.12


def nas_target(name: str) -> int | None:
    """Сколько должно лежать в папке — число в её имени: 2393_matreshka_TOPCHIK_500_p1 → 500, 2417_yandex_p1_700 → 700."""
    toks = re.findall(r"(?:^|_)(\d{2,5})(?=_|$)", re.sub(r"_p\d+$", "", name))
    if toks and re.match(r"\d{3,5}_", name):
        toks = toks[1:]                                   # первое число — ID проекта
    return int(toks[-1]) if toks else None


def nas_count(path: str) -> dict:
    """Ролики или карусели в папке NAS со всеми подпапками (_published, _reserved — команда раскладывает туда выложенное)
    + битые: ролик < 20 КБ, картинка < 2 КБ. Карусели: подпапка ≤ 12 картинок = одна карусель; плоская папка — слайдов
    в карусели = число в имени файла с 2–12 разными значениями (sort_5_45_2384.jpg → 8 слайдов)."""
    vids, bad, part, imgs, stack, new = 0, 0, 0, {}, [path], 0.0
    while stack:
        d = stack.pop()
        with os.scandir(d) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                    continue
                ext = os.path.splitext(e.name)[1].lower()
                new = max(new, e.stat().st_mtime)            # самый свежий файл (на Windows stat из списка папки — бесплатно)
                if ".part" in e.name.lower():               # недокопированный хвост копирования (2393: x.part.mp4)
                    part += ext in VID | IMG
                    continue
                if ext in VID:
                    vids += 1
                    bad += e.stat().st_size < 20_000
                elif ext in IMG:
                    imgs.setdefault(d, []).append(e.name)
                    bad += e.stat().st_size < 2_000
    if vids:
        return dict(kind="видео", done=vids, files=vids, bad=bad, part=part, new=new)
    done, multi = 0.0, False
    for names in imgs.values():
        if len(names) <= 12:
            done += 1
            multi |= len(names) > 1
            continue
        toks = [re.findall(r"\d+", os.path.splitext(n)[0]) for n in names]
        k = min(len(t) for t in toks)
        cnt = [len({t[i] for t in toks}) for i in range(k)]
        small = sorted(x for x in cnt if 1 < x <= 12)
        per = small[0] if small else 1
        multi |= per > 1
        if per > 1:                                          # карусели = разные номера без номера слайда, а не слайды / макс.
            i = cnt.index(per)                               # (2677: 5–6 слайдов, 5668 / 6 = 945 вместо 1000)
            done += len({tuple(t[:i] + t[i + 1:k]) for t in toks})
        else:
            done += len(names)
    n = sum(len(v) for v in imgs.values())
    return dict(kind=("карусели" if multi else "картинки") if n else "—", done=round(done), files=n, bad=bad, part=part, new=new)


def natural(s: str) -> list:
    """sort_2 раньше sort_10 (слайды карусели по порядку)."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def reports() -> list[dict]:
    """Отчёты о сдаче (output/_примеры/*/подпись.txt), кэш 20 с."""
    if time.time() - DLV["rep_t"] < 5:
        return DLV["rep"]
    res = []
    try:
        ds = [e for e in os.scandir(EXAMPLES) if e.is_dir()]
    except OSError:
        ds = []
    for e in ds:
        cap = os.path.join(e.path, "подпись.txt")
        try:
            with open(cap, encoding="utf-8-sig", errors="replace") as f:
                text = f.read()
            at = os.stat(cap).st_mtime
        except OSError:
            text, at = "", e.stat().st_mtime
        lines = [x.strip() for x in text.splitlines()]
        links, drive = [], {}
        for x in lines:
            g = GDRIVE.search(x)
            for u in UNC.findall(x):
                u = u.rstrip("\\/.")
                if u.lower() not in {l.lower() for l in links}:
                    links.append(u)
                if g:
                    drive[u.lower()] = g.group(1)
        m = re.match(r"\s*(\d{3,5})", e.name)
        media, samples = [], 0                            # примеры: ролики и картинки; подпапка с картинками = одна карусель
        try:
            for x in os.scandir(e.path):
                if x.is_dir():
                    sub = sorted((y.name for y in os.scandir(x.path) if os.path.splitext(y.name)[1].lower() in VID | IMG), key=natural)
                    media += [f"{x.name}/{y}" for y in sub]
                    samples += bool(sub)
                elif os.path.splitext(x.name)[1].lower() in VID | IMG:
                    media.append(x.name)
                    samples += 1
        except OSError:
            pass
        res.append(dict(dir=e.name, id=m.group(1) if m else "", title=next((x for x in lines if x), e.name),
                        links=links, drive=drive, at=at, samples=samples, media=sorted(media, key=natural),
                        lines=[l + (f" ( {drive[l.lower()]} )" if l.lower() in drive else "") for l in links]))
    DLV.update(rep_t=time.time(), rep=res)
    return res


def _dlv_save() -> None:
    with DLV_LOCK:
        body = json.dumps({"nas": DLV["nas"]}, ensure_ascii=False)
    tmp = DLV_CACHE.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, DLV_CACHE)


def _mtime(path: str) -> float | None:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def _count_or_none(path: str) -> dict | None:
    try:
        return nas_count(path)
    except OSError:
        return None


def _dlv_scan_once() -> None:
    """Обход папок NAS в 8 потоков (22.12: по одной 781 папка шла 20–60 с — F5 на «Сдано» ждал бы минуту)."""
    from concurrent.futures import ThreadPoolExecutor
    now = time.time()
    want: dict = {}                                       # путь (нижний регистр) → (путь, время папки | None, время отчёта)
    try:
        for e in os.scandir(NAS_ROOT):
            if e.is_dir() and not e.name.startswith(("#", "_", ".", "@")):
                want[e.path.lower()] = (e.path, e.stat().st_mtime, 0.0)
    except OSError as ex:
        DLV["err"] = f"NAS недоступен: {ex}"
        return
    for r in reports():
        for l in r["links"]:
            k = l.lower()
            old = want.get(k)
            want[k] = (old[0], old[1], r["at"]) if old else (l, "?", r["at"])
    ask = [k for k, v in want.items() if v[1] == "?"]     # папок нет в корне NAS (вложенные, удалённые) — спросить каждую
    with ThreadPoolExecutor(8) as ex:
        for k, mt in zip(ask, ex.map(_mtime, [want[k][0] for k in ask])):
            want[k] = (want[k][0], mt, want[k][2])
    DLV["err"] = ""
    force = DLV.pop("force", False)                       # страницу «Сдано» обновили (F5) — пересчитать папки сейчас
    todo = []
    for k, (path, mt, _) in sorted(want.items(), key=lambda kv: -max(kv[1][1] or 0, kv[1][2])):   # свежие — первыми
        c = DLV["nas"].get(k)
        if mt is None:
            with DLV_LOCK:
                DLV["nas"][k] = dict(path=path, exists=False, t=now)
            continue
        fresh = now - mt < 2 * 86400                      # подпапки каруселей не меняют время самой папки — свежие пересчёт раз в 10 мин
        again = 5 if force else 60 if now - DLV.get("want", 0) < 120 else 600   # вкладку «Сдано» смотрят — раз в минуту
        if c and c.get("exists") and c.get("mt") == mt and not (fresh and now - c.get("t", 0) > again):
            continue
        todo.append((k, path, mt, c or {}))
    with ThreadPoolExecutor(8) as ex:
        for n, ((k, path, mt, c), cnt) in enumerate(zip(todo, ex.map(_count_or_none, [x[1] for x in todo])), 1):
            if cnt is None:
                continue
            # peak — сколько было в папке на пике (при сдаче): команда потом забирает файлы, и «сейчас 0» — не недосдача
            peak = max(cnt["done"], c.get("peak", 0))
            with DLV_LOCK:
                DLV["nas"][k] = dict(path=path, exists=True, mt=mt, t=time.time(), peak=peak, first=c.get("first", now), **cnt)
            if n % 10 == 0:
                _dlv_save()
    with DLV_LOCK:
        for k in [k for k in DLV["nas"] if k not in want]:
            del DLV["nas"][k]
    DLV.update(scan_t=time.time(), pass_done=True)
    _dlv_save()


def dlv_publish() -> None:
    d = delivered(watch=False)
    DLV["ps"] = d["projects"]
    DLV["json"] = (time.time(), json.dumps(d, ensure_ascii=False).encode("utf-8"))


def check_loop() -> None:
    """Автопроверка сданного (юзер 29.12): проект появился во «Сдано» → проверка сама, в отдельном процессе (check_tab.py)."""
    while True:
        time.sleep(4)
        try:
            if DLV.get("pass_done") and DLV.get("ps") is not None and check_tab.loop_once(DLV["ps"]):
                dlv_publish()                              # закончилась — «Сдано», Телеграм и ClickUp не ждут круга NAS
        except Exception as ex:  # noqa: BLE001
            DLV["check_err"] = f"{type(ex).__name__}: {ex}"[:200]


def delivered_loop() -> None:
    try:
        DLV["nas"] = json.loads(DLV_CACHE.read_text(encoding="utf-8")).get("nas", {})
    except (OSError, ValueError):
        pass
    while True:
        try:
            _dlv_scan_once()
        except Exception as ex:                         # pythonw: печатать некуда — показываем на странице
            DLV["err"] = str(ex)[:200]
        try:                                              # готовый ответ для /api/delivered: страница не ждёт расчёта (21.12)
            dlv_publish()
        except Exception as ex:  # noqa: BLE001
            DLV["err"] = str(ex)[:200]
        t0 = time.time()                                  # вкладку «Сдано» смотрят — NAS проверяется каждые 10 с, иначе раз в 30 с
        while time.time() - t0 < 30 and not (time.time() - t0 >= 10 and time.time() - DLV.get("want", 0) < 120) \
                and not (DLV.get("force") and time.time() - t0 >= 2):
            time.sleep(0.5)


def _dlv_folder(path: str, c: dict | None, now: float, extra: bool = False, rep_at: float = 0.0) -> dict:
    name = path.rstrip("\\").split("\\")[-1]
    f = dict(name=name, path=path, target=nas_target(name), extra=extra)
    if (c is None or not c.get("exists")) and not (rep_at and now - rep_at > 36 * 3600):
        loc = ROOT / "output" / name                      # подпись уже лежит, а партия ещё собирается на ПК (21.12, 2521)
        if loc.is_dir():
            try:
                es = list(os.scandir(loc))
            except OSError:
                es = []
            n = sum(1 for e in es if e.name.endswith(".mp4") and not e.name.endswith((".chk.mp4", ".part.mp4"))) \
                or sum(1 for e in es if e.is_dir() or e.name.endswith((".jpg", ".png")))
            return dict(f, state="building", done=n, peak=n)
    if c is None:
        return dict(f, state="count")
    if not c.get("exists"):                               # старая сдача: команда потом убирает папки с NAS — это не недосдача
        return dict(f, state="gone" if rep_at and now - rep_at > 36 * 3600 else "missing")
    f.update(kind=c["kind"], done=c["done"], peak=c.get("peak", c["done"]), bad=c.get("bad", 0), part=c.get("part", 0), mt=c.get("mt") or 0)
    tgt, peak = f["target"], f["peak"]
    # «копируется», пока папка менялась недавно: всё по числу в имени и без .part — хватит 1 мин тишины, иначе 10 мин
    # (юзер 21.12: 2520 лежал 500 из 500, а вкладка ещё 10 мин писала «копируется» и бот молчал)
    full = bool(tgt) and c["done"] >= tgt and not f["part"] and not f["bad"]
    if now - max(f["mt"], c.get("new") or 0) < (60 if full else 600):
        st = "writing"
    elif f["bad"] or f["part"]:
        st = "bad"
    elif peak == 0:
        st = "taken"                                      # пусто с первого же подсчёта — файлы уже забрали с NAS
    elif tgt and peak < tgt:                              # впервые посчитана сильно позже сдачи — часть могли уже забрать
        st = "less" if rep_at and c.get("first", now) > rep_at + 3600 else "short"
    else:
        st = "ok"
    return dict(f, state=st)


def _dlv_chunks(fs: list[dict]) -> None:
    """Число в имени — на всю раскладку, а не на кусок: 2637_yandex_3000_p01…p30 по 100 = 3000 (юзер 29.12, «микро папки»).
    Куски одной раскладки вместе дают ровно это число → цель каждого — его доля, «не хватает» снимаем."""
    g: dict[str, list[dict]] = {}
    for f in fs:
        if re.search(r"_p\d+$", f["name"]) and f.get("target"):
            g.setdefault(re.sub(r"_p\d+$", "", f["name"]).lower(), []).append(f)
    for v in g.values():
        tgt = v[0]["target"]
        if len(v) < 2 or sum(f.get("peak") or 0 for f in v) != tgt or any((f.get("peak") or 0) >= tgt for f in v):
            continue
        for f in v:
            f["target"] = f["peak"]
            if f["state"] in ("short", "less"):
                f["state"] = "ok"


DLV_ORDER = ["missing", "bad", "checkbad", "short", "less", "writing", "building", "check", "count", "nodrive", "gone", "taken", "ok"]    # состояние проекта — худшее из его папок


def delivered(watch: bool = True) -> dict:
    if watch:                                             # вкладку смотрят (а не бот проверяет) — NAS чаще
        DLV["want"] = time.time()
    now = time.time()
    with DLV_LOCK:
        nas = dict(DLV["nas"])
    projects, used, by_id = [], set(), {}
    for r in sorted(reports(), key=lambda r: -r["at"]):
        fs = []
        for l in r["links"]:
            used.add(l.lower())
            f = _dlv_folder(l, nas.get(l.lower()), now, rep_at=r["at"])
            f["drive"] = r.get("drive", {}).get(l.lower(), "")
            if IG_DIR.search(f["name"]) and not f["drive"] and r["at"] >= DRIVE_RULE_T and f["state"] == "ok":
                f["state"] = "nodrive"
            fs.append(f)
        _dlv_chunks(fs)
        p = dict(r, folders=fs)
        p.pop("media", None)                              # файлы примеров — по кнопке (/api/examples), список легче
        projects.append(p)
        if r["id"]:
            by_id.setdefault(r["id"], p)                  # самый свежий отчёт этого ID
    others: dict = {}
    for k, c in nas.items():                              # папки NAS без ссылки в отчёте: тот же ID → «добор» к проекту
        if k in used or not c.get("exists"):
            continue
        name = c["path"].rstrip("\\").split("\\")[-1]
        m = re.match(r"(\d{3,5})_", name)
        rp = by_id.get(m.group(1)) if m else None
        f = _dlv_folder(c["path"], c, now, extra=True, rep_at=rp["at"] if rp else 0.0)
        if rp:
            rp["folders"].append(f)
        else:
            others.setdefault(m.group(1) if m else re.sub(r"_\d+(_p\d+)?$", "", name), []).append(f)
    for p in projects:
        sts = [f["state"] for f in p["folders"]]
        p["state"] = p["raw"] = min(sts, key=DLV_ORDER.index) if sts else "none"
        if p["state"] == "ok":                             # на NAS всё по числам → отдаём только после автопроверки (29.12)
            p["state"] = check_tab.gate(p)
    oth = [dict(id=g, folders=sorted(v, key=lambda f: f["name"]), at=max(f.get("mt", 0) for f in v)) for g, v in others.items()]
    oth.sort(key=lambda o: -o["at"])
    return dict(now=now, projects=projects, others=oth, counted=sum(1 for c in nas.values() if c.get("exists")),
                scan_t=DLV["scan_t"], pass_done=DLV["pass_done"], err=DLV["err"])


# ---- Телеграм-бот (юзер 19.12): проект сдан целиком (во вкладке «Сдано» — ok) → одно сообщение: альбом примеров
# и подпись.txt. Шлёт tg_notify.py; что отправлено — output/_work/tg_sent.json.
TG_FAIL: dict[str, tuple[int, float]] = {}
TG_INIT_SKIP = {"writing", "count", "check"}                       # при первом запуске старые сдачи не шлём, только идущие


def _ex_settled(d: str, quiet: float = 60) -> bool:
    """Папку примера дописали: ни она, ни файлы в ней не менялись quiet секунд."""
    try:
        ex = EXAMPLES / d
        ts = [ex.stat().st_mtime] + [x.stat().st_mtime for x in ex.rglob("*")]
    except OSError:
        return False
    return time.time() - max(ts) > quiet


def tg_check() -> None:
    c = tg_notify.conf()
    if not c or not DLV.get("pass_done"):
        return
    if not c.get("chat_id"):                              # токен положили, юзер нажал у бота /start → привязать
        r = tg_notify.link()
        if not r["ok"]:
            return
        tg_notify.log(r["msg"])
        tg_notify.call("sendMessage", data=dict(chat_id=tg_notify.conf()["chat_id"], text=(
            "✅ Бот привязан. Сюда приходит одно сообщение на каждый полностью сданный проект: примеры и подпись.txt.\n"
            "Ниже — последний сданный проект для проверки.")))
    now = time.time()
    ps = delivered(watch=False)["projects"]
    st = tg_notify.sent()
    if st is None:                                        # первый запуск: уже сданное — «отправлено», без потока сообщений
        st = {p["dir"]: dict(links=sorted(l.lower() for l in p["links"]), t=now, init=True)
              for p in ps if p["state"] not in TG_INIT_SKIP}
        last = max((p for p in ps if p["state"] == "ok" and p["links"]), key=lambda p: p["at"], default=None)
        if last and _ex_settled(last["dir"]):             # пример — последний сданный проект
            r = tg_notify.send_project(EXAMPLES / last["dir"])
            if r["ok"]:
                st[last["dir"]].update(mid=r.get("message_id"), init=False)
        tg_notify.save_sent(st)
        return
    for p in sorted(ps, key=lambda p: p["at"]):            # по порядку сдачи
        links = sorted(l.lower() for l in p["links"])
        prev = st.get(p["dir"])
        if p["state"] != "ok" or now - p["at"] > 3 * 86400 or not links:
            continue
        if prev and set(links) <= set(prev.get("links", [])):
            cap = tg_notify.caption(EXAMPLES / p["dir"])     # уже отправлен; подпись поменялась (ссылка Drive у IG) → правим
            if "cap" not in prev:
                prev["cap"] = cap
                tg_notify.save_sent(st)
            elif cap != prev["cap"] and prev.get("mid") and _ex_settled(p["dir"]):
                r = tg_notify.update_caption(prev["mid"], cap, prev["cap"], p["dir"])
                if r["ok"]:
                    prev["cap"] = cap
                    tg_notify.save_sent(st)
            continue                                      # новые папки (добор) — шлём ещё раз
        n, t = TG_FAIL.get(p["dir"], (0, 0.0))
        if n >= 5 or now - t < 300 * n or not _ex_settled(p["dir"]):
            continue
        r = tg_notify.send_project(EXAMPLES / p["dir"])
        if r["ok"]:
            st = tg_notify.sent() or st                   # пока слали, запись мог сделать другой процесс — не затираем
            st[p["dir"]] = {**st.get(p["dir"], {}), **dict(links=sorted(set(links) | set(st.get(p["dir"], {}).get("links", []))),
                                                           mid=r.get("message_id"), cap=tg_notify.caption(EXAMPLES / p["dir"]))}
            st[p["dir"]].setdefault("t", time.time())
            tg_notify.save_sent(st)
            TG_FAIL.pop(p["dir"], None)
        else:
            TG_FAIL[p["dir"]] = (n + 1, time.time())


TESTS_QUIET = 60                                          # папка тестов не менялась столько секунд → отправляем


def tg_tests_check() -> None:
    """Новые тесты во вкладке «🧪 Тесты» → в Телеграм (альбом + ссылка на вкладку; оценка — на сайте).
    Чат отметил «выдаю» (tests_tab.py ready <ID>) → сразу; «ещё проверяю» (checking) → не шлём; без отметки — после 1 мин
    тишины папки. Каждая переделка (новые файлы) — новым сообщением, даже если юзер уже ответил на сайте
    (юзер 21.12: переделка 2520 не пришла — он успел нажать «Да» раньше; «приходит через 2–3 минуты»; «чат ещё не договорил,
    а тест уже на сайте и в тг»)."""
    c = tg_notify.conf()
    if not c or not c.get("chat_id"):
        return
    st, now = tg_notify.tests_sent(), time.time()
    for s in sorted(tests_tab.sets({}), key=lambda s: s["t"]):
        tid = s["id"]
        ph = s.get("phase") or "auto"
        if ph == "checking" or now - s["t"] > 3 * 86400 or (ph != "ready" and now - s["t"] < TESTS_QUIET):
            continue
        sig = tg_notify.test_sig(tid)
        if (st.get(tid) or {}).get("sig") == sig:
            continue
        n, t = TG_FAIL.get("test:" + tid, (0, 0.0))
        if n >= 5 or now - t < 300 * n:
            continue
        r = tg_notify.send_test(tid)
        if r["ok"]:
            TG_FAIL.pop("test:" + tid, None)
            st = tg_notify.tests_sent()
        else:
            TG_FAIL["test:" + tid] = (n + 1, time.time())


# ---- ClickUp (юзер 21.12: «чтобы в будущем ты сам вставлял ссылки», «как тока сдано — кидай в столбец готово»): проект
# сдан целиком (во «Сдано» — ok) → пути NAS в поле «Link» задачи POST-<ID>, как юзер заполняет сам: по пути в строке, \n в
# конце. Пишем только в пустой Link или в свой же (добор — дописываем); вписанное юзером (Google Drive, другая папка) не
# трогаем. Потом статус «to do» / «in progress» → «готово», если в очереди по проекту ничего не ждёт (иначе ждём её). Что сделано — output/_work/clickup_links.json.
CU_LINKS = OUT / "_work" / "clickup_links.json"


def cu_link_check() -> None:
    if not clickup_api.cfg().get("token") or not DLV.get("pass_done"):
        return
    try:
        st = json.loads(CU_LINKS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = None
    now = time.time()
    ps = delivered(watch=False)["projects"]
    save = lambda: CU_LINKS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    if st is None:                                        # первый запуск: уже сданное не трогаем, только новые сдачи
        st = {p["id"]: dict(links=sorted(l.lower() for l in p["links"]), t=now, res="до подключения")
              for p in ps if p["state"] == "ok" and p.get("id")}
        save()
        return
    for p in sorted(ps, key=lambda p: p["at"]):
        pid, links = p.get("id") or "", sorted(l.lower() for l in p["links"])
        full = p.get("lines") or p["links"]                  # пути + « ( ссылка Google Drive )» у IG
        if p["state"] != "ok" or not links or not pid.isdigit() or now - p["at"] > 3 * 86400:
            continue
        prev = st.get(pid) or {}
        drv = sorted(x.lower() for x in full if "drive.google" in x)
        if set(links) <= set(prev.get("links", [])) and not prev.get("wait") and set(drv) <= set(prev.get("drive", [])):
            continue
        n, t = TG_FAIL.get("cu:" + pid, (0, 0.0))
        if n >= 5 or now - t < 300 * n:
            continue
        try:
            task = clickup_api.api(f"task/{clickup_api.tid('POST-' + pid)}", tries=2)
            cur = (clickup_api.field(task) or "").strip()
            mine = (st.get(pid) or {}).get("wrote", "").strip()
            new = clickup_api.link_merge(cur, full) if not cur or cur == mine else ""
            if new:
                clickup_api.link_set("POST-" + pid, new)
            res = "вписал" if new else ("уже было" if not clickup_api.link_merge(cur, full) else "заполнено вручную — не трогаю")
            wait = any(re.match(rf"{pid}(\D|$)", str(it["id"])) and not it.get("skip") for it in queue_list()["items"])
            now_st = ((task.get("status") or {}).get("status") or "").lower()
            if wait:
                res += " · в очереди ещё есть — «готово» после неё"
            elif now_st in ("to do", "in progress"):
                clickup_api.status_set("POST-" + pid, "готово")
                res += " · статус «готово»"
        except BaseException as e:                         # clickup_api падает через SystemExit
            if isinstance(e, KeyboardInterrupt):
                raise
            msg = str(e)
            nf = "not found" in msg.lower() or " 404 " in msg
            if not nf and "OAUTH_027" in msg:              # нет задачи с таким номером — ClickUp отвечает «Team not authorized»
                try:
                    clickup_api.api("user", tries=1)       # токен живой → значит, просто нет задачи
                    nf = True
                except BaseException:
                    pass
            if not nf:
                TG_FAIL["cu:" + pid] = (n + 1, time.time())
                tg_notify.log(f"ClickUp POST-{pid}: Link не записался — {msg[:200]}")
                continue
            res, new, wait = "нет задачи в ClickUp", "", False
        TG_FAIL.pop("cu:" + pid, None)
        st[pid] = dict(links=links, drive=drv, t=time.time(), res=res, wrote=new or prev.get("wrote", ""), wait=wait)
        save()
        if res != prev.get("res"):
            tg_notify.log(f"ClickUp POST-{pid}: Link — {res}")


def tg_loop() -> None:
    k = 0
    while True:
        time.sleep(15)                                    # тесты — каждые 15 с (юзер 21.12: «приходит через 2–3 минуты»)
        k += 1
        for f in (tg_tests_check,) + ((tg_check, cu_link_check) if k % 4 == 0 else ()):
            try:
                f()
            except Exception as ex:                       # pythonw: печатать некуда
                tg_notify.log(f"{f.__name__}: {ex}")


# ---- примеры на телефоне (юзер 18.12: «видосы не грузятся… сделай нормальный плеер»): лёгкие превью-картинки вместо
# шести видео сразу и подписанные ссылки — плеер iPhone (приложение с главного экрана) не шлёт cookie входа.
EX_THUMBS = OUT / "_work" / "_ex_thumbs"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)      # pythonw: без мелькающих окон консоли
MEDIA_DAYS = 8


def media_sig(path: str, exp: int) -> str:
    return hmac.new(auth_conf()["secret"].encode(), f"{path}|{exp}".encode(), "sha256").hexdigest()[:32]


def media_url(kind: str, d: str, name: str) -> str:
    path = f"/{kind}/{d}/{name}"
    exp = (int(time.time()) // 86400 + MEDIA_DAYS) * 86400           # меняется раз в сутки
    return urllib.parse.quote(path) + f"?k={exp}.{media_sig(path, exp)}"


def media_ok(raw: str) -> bool:
    u = urllib.parse.urlsplit(raw)
    exp, _, sig = urllib.parse.parse_qs(u.query).get("k", [""])[0].partition(".")
    if not exp.isdigit() or int(exp) < time.time():
        return False
    return hmac.compare_digest(sig, media_sig(urllib.parse.unquote(u.path), int(exp)))


def ex_file(rel: str) -> Path | None:
    try:
        f = (EXAMPLES / rel).resolve()
        if f.is_file() and f.is_relative_to(EXAMPLES.resolve()) and f.suffix.lower() in VID | IMG:
            return f
    except (OSError, ValueError):
        pass
    return None


def tv_file(rel: str) -> Path | None:
    """Файл теста: <ID>/<путь внутри output/_work/<ID>/test/>."""
    tid, _, rest = rel.partition("/")
    if not tid or not rest or tid in (".", ".."):
        return None
    try:
        base = (OUT / "_work" / tid / "test").resolve()
        f = (base / rest).resolve()
        if f.is_file() and f.is_relative_to(base) and f.suffix.lower() in VID | IMG:
            return f
    except (OSError, ValueError):
        pass
    return None


TV_WARM: set[str] = set()


def tests_warm(tid: str) -> None:
    """Превью и лёгкие копии одного теста — в фоне, как только тест открыли (или он свежий)."""
    if tid in TV_WARM:
        return
    TV_WARM.add(tid)
    try:
        fs = [f for it in tests_tab.items(tid) for r in it["files"] if (f := tv_file(f"{tid}/{r}"))]
        for f in fs:
            ex_thumb(f)
        for f in fs:
            if f.suffix.lower() in VID:
                with LITE_LOCK:
                    ex_lite(f, make=True)
    finally:
        TV_WARM.discard(tid)


def delivered_ids() -> dict[str, float]:
    out: dict[str, float] = {}
    for r in reports():
        m = re.match(r"\s*(\d{3,5})", r["dir"])
        if m:
            out[m.group(1)] = max(out.get(m.group(1), 0), r["at"])
    return out


TEST_CHAT: dict[str, tuple[float, str | None]] = {}
_TSETS: dict = {"t": 0.0, "v": []}


# ---- голосовые во вкладке «🤖 Клод» (юзер 19.12): запись с телефона/ПК → Whisper на видеокарте этого ПК (voice_asr.py,
# отдельный процесс на 127.0.0.1:8771, сам выходит через 10 мин без голосовых) → текст уходит в чат как обычный вопрос.
VOICE_DIR = OUT / "_work" / "_voice"
VOICE_URL = "http://127.0.0.1:8771"
_VOICE_LOCK = threading.Lock()


def _voice_ping() -> bool:
    try:
        with urllib.request.urlopen(VOICE_URL + "/ping", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def voice_start() -> None:
    """Распознавалка не запущена → запустить и дождаться модели (~10–15 с). Зовётся уже при нажатии 🎤: модель грузится,
    пока юзер говорит."""
    with _VOICE_LOCK:
        if _voice_ping():
            return
        subprocess.Popen([str(ROOT / ".venv" / "Scripts" / "pythonw.exe"), "-X", "utf8", str(ROOT / "voice_asr.py")],
                         cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=NO_WIN | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        t0 = time.time()
        while time.time() - t0 < 150 and not _voice_ping():
            time.sleep(0.5)


def voice_text(data: bytes, ctype: str) -> dict:
    """Аудио из браузера → текст. Файл записи остаётся в output/_work/_voice/."""
    if len(data) < 500:
        return {"ok": False, "msg": "запись пустая"}
    ext = ".m4a" if ("mp4" in ctype or "aac" in ctype) else ".ogg" if "ogg" in ctype else ".webm"
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    f = VOICE_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}{ext}"
    f.write_bytes(data)
    voice_start()
    try:
        rq = urllib.request.Request(VOICE_URL + "/asr", data=json.dumps({"path": str(f)}).encode("utf-8"),
                                    headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=600) as r:
            res = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as ex:
        return {"ok": False, "msg": f"распознавание не ответило ({type(ex).__name__}) — попробуй ещё раз через минуту"}
    res["file"] = f.name
    claude_tab.log(f"голосовое {f.name}: {res.get('dur')} с → «{(res.get('text') or '')[:80]}» за {res.get('sec')} с")
    return res


# ---- вложения во вкладке «🤖 Клод» (юзер 19.12): фото/видео/файл с телефона → output/_work/_uploads/<день>/<время>_<имя>;
# в чат уходит путь к файлу (Клод открывает его сам), у видео — ещё лист 8 кадров, кадры по секундам и речь текстом.
UP_DIR = OUT / "_work" / "_uploads"
UP_MAX = 1024 ** 3
UP_PATH = re.compile(r"[A-Za-z]:\\[^\n]*?\\_uploads\\(\d{8})\\([^\\\n]+?\.\w{2,5})(?=\s|$)")


def up_file(rel: str) -> Path | None:
    try:
        f = (UP_DIR / rel).resolve()
        if f.is_file() and f.is_relative_to(UP_DIR.resolve()) and f.suffix.lower() in VID | IMG | {".m4v", ".webm"}:
            return f
    except (OSError, ValueError):
        pass
    return None


def _probe(f: Path) -> tuple[float, bool]:
    """Длительность и есть ли звук."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(f)],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WIN)
        d = json.loads(r.stdout or "{}")
        return float((d.get("format") or {}).get("duration") or 0), any(x.get("codec_type") == "audio" for x in d.get("streams") or [])
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0, False


def _video_prep(f: Path) -> dict:
    """Видео → что Клод может посмотреть: лист 8 кадров «…_кадры.jpg» (обзор) и папка «…_кадры/» — кадр каждую секунду
    (до 90, 720 px, с временем в имени), чтобы разобрать запись экрана по шагам."""
    dur, audio = _probe(f)
    res: dict = {"dur": round(dur, 1), "audio": audio}
    if dur <= 0:
        return res
    sheet = f.with_name(f.stem + "_кадры.jpg")
    fold = f.with_name(f.stem + "_кадры")
    fold.mkdir(exist_ok=True)
    step = max(1.0, dur / 90)
    try:
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(f), "-vf", f"fps={8 / dur:.5f},scale=360:-2,tile=4x2",
                        "-frames:v", "1", "-q:v", "4", str(sheet)], capture_output=True, timeout=180, creationflags=NO_WIN)
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(f), "-vf", f"fps=1/{step:.4f},scale='min(720,iw)':-2",
                        "-q:v", "3", str(fold / "%03d.jpg")], capture_output=True, timeout=300, creationflags=NO_WIN)
    except (OSError, subprocess.SubprocessError):
        pass
    for k, x in enumerate(sorted(fold.glob("[0-9][0-9][0-9].jpg"))):   # 001.jpg → 0m05s.jpg: время кадра в ролике
        t = int(k * step + step / 2)
        try:
            x.rename(fold / f"{t // 60}m{t % 60:02d}s.jpg")
        except OSError:
            pass
    if sheet.exists() and sheet.stat().st_size:
        res["sheet"] = str(sheet)
    if any(fold.iterdir()):
        res["frames"] = str(fold)
    return res


def _video_speech(f: Path) -> None:
    """Речь в видео → «…_речь.txt» рядом (в фоне, той же распознавалкой, что голосовые)."""
    out = f.with_name(f.stem + "_речь.txt")
    try:
        voice_start()
        rq = urllib.request.Request(VOICE_URL + "/asr", data=json.dumps({"path": str(f)}).encode("utf-8"),
                                    headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=900) as r:
            res = json.loads(r.read().decode("utf-8"))
        out.write_text((res.get("text") or "").strip() or "(речи не слышно)", encoding="utf-8")
    except (OSError, ValueError) as ex:
        out.write_text(f"(не распознал: {type(ex).__name__})", encoding="utf-8")


def upload_save(rfile, n: int, name: str) -> dict:
    """Файл из браузера (тело запроса целиком) → папка вложений. Пишется кусками — большое видео не держим в памяти."""
    if n <= 0:
        return {"ok": False, "msg": "пустой файл"}
    if n > UP_MAX:
        return {"ok": False, "msg": "файл больше 1 ГБ — не беру"}
    base = re.sub(r"[^\w.\-]+", "_", Path(name or "file").name).strip("._") or "file"
    stem, ext = os.path.splitext(base)
    day = UP_DIR / time.strftime("%Y%m%d")
    day.mkdir(parents=True, exist_ok=True)
    f = day / f"{time.strftime('%H%M%S')}_{secrets.token_hex(2)}_{stem[-60:]}{ext[:6].lower()}"
    left = n
    tmp = f.with_name(f.name + ".part")
    with open(tmp, "wb") as fh:
        while left > 0:
            b = rfile.read(min(1 << 20, left))
            if not b:
                break
            fh.write(b)
            left -= len(b)
    if left:
        tmp.unlink(missing_ok=True)
        return {"ok": False, "msg": "загрузка оборвалась"}
    tmp.replace(f)
    kind = "vid" if f.suffix.lower() in VID | {".m4v", ".webm"} else "img" if f.suffix.lower() in IMG else "file"
    res = {"ok": True, "path": str(f), "name": name, "size": n, "kind": kind}
    if kind == "vid":
        res.update(_video_prep(f))
        if res.get("audio"):
            res["speech"] = str(f.with_name(f.stem + "_речь.txt"))
            threading.Thread(target=_video_speech, args=(f,), daemon=True).start()
    if kind in ("vid", "img"):
        res["th"] = media_url("upthumb", f.parent.name, f.name)
    claude_tab.log(f"вложение {f.name}: {n // 1024} КБ")
    return res


def thread_with_att(c: str) -> dict:
    """Переписка для страницы + превью вложений: пути к _uploads в тексте вопроса → картинки."""
    d = claude_tab.thread(c)
    for t in d.get("turns", []) + ([d["job"]] if d.get("job") else []):
        att = []
        for day, name in UP_PATH.findall(t.get("q") or ""):
            if name.endswith(("_кадры.jpg", "_речь.txt")):
                continue
            f = up_file(f"{day}/{name}")
            if f:
                att.append(dict(n=name.split("_", 2)[-1], v=f.suffix.lower() in VID | {".m4v", ".webm"},
                                th=media_url("upthumb", day, name), src=media_url("up", day, name)))
            elif (UP_DIR / day / name).is_file():                 # pdf, документ — без превью, только имя
                att.append(dict(n=name.split("_", 2)[-1]))
        if att:
            t["att"] = att
    return d


# ---- вкладка «📁 Проекты» (юзер 19.12): все проекты списком, по нажатию — полное ТЗ и всё по проекту (projects_tab.py)
_PROJ: dict = {"t": 0.0, "v": {}}
_PROJ_LOCK = threading.Lock()


def _projects_build() -> None:
    v = projects_tab.build(delivered(watch=False), tests_sets(), queue_list())
    _PROJ.update(t=time.time(), v=v)


def projects_all() -> dict[str, dict]:
    """Список проектов собирается заранее в фоне (projects_loop, раз в 30 с) — страница не ждёт пересчёта (юзер 21.12:
    «чтобы быстрее загружалось»; пересчёт всех проектов под нагрузкой шёл 16 с на каждое открытие)."""
    if not _PROJ["v"]:
        with _PROJ_LOCK:
            if not _PROJ["v"]:
                _projects_build()
    return _PROJ["v"]


def projects_loop() -> None:
    """Вкладку смотрели последние 10 мин — пересчёт раз в минуту, иначе раз в 10 мин (расчёт ~3 с, под партией дольше:
    чаще — сервер сам себе мешает)."""
    while True:
        try:
            with _PROJ_LOCK:
                _projects_build()
        except Exception as ex:  # noqa: BLE001
            print("projects_loop:", type(ex).__name__, ex, flush=True)
        t0 = time.time()
        while time.time() - t0 < 600 and not (time.time() - t0 >= 60 and time.time() - _PROJ.get("want", 0) < 600):
            time.sleep(2)


def projects_api(q: str, bg: bool = False) -> dict:
    if not bg:
        _PROJ["want"] = time.time()
    ps = projects_all()
    lst = sorted(ps.values(), key=lambda p: -p["last"])
    out = dict(projects=lst, msgs=len(projects_tab.msgs()))
    if q.strip():
        out["hit"] = projects_tab.search(ps, q)
    return out


def project_one(pid: str, fresh: bool = False) -> dict:
    ps = projects_all()
    if pid not in ps:
        return {"id": pid, "missing": True}
    out = projects_tab.detail(pid, ps, delivered(watch=False), tests_sets(), queue_list(), tests_tab._load(), fresh)
    out["cu"] = tasks_tab.cu_of(pid, fresh)                # поле Link задачи POST-<ID> в ClickUp
    return out


def tests_sets() -> list[dict]:
    """Список тестов, кэш 2 с — страница спрашивает часто."""
    if time.time() - _TSETS["t"] > 2:
        _TSETS.update(t=time.time(), v=tests_tab.sets(delivered_ids()))
    return [dict(x) for x in _TSETS["v"]]


def test_one(tid: str) -> dict:
    its = tests_tab.items(tid)
    if not its:
        return {"error": "нет такого теста"}
    threading.Thread(target=tests_warm, args=(tid,), daemon=True).start()
    info = tests_tab._info(OUT / "_work" / tid / "test")
    t = tests_tab.review_titles().get(tid) or {}
    rv = tests_tab.review(tid)
    chats = claude_tab.chats()
    sent = rv.get("sent") or []
    if sent and any(c["id"] == sent[-1]["chat"] for c in chats):
        guess = sent[-1]["chat"]
    else:
        g = TEST_CHAT.get(tid)
        if not g or time.time() - g[0] > 300:
            g = (time.time(), tests_tab.guess_chat(tid, chats, claude_tab.turns))
            TEST_CHAT[tid] = g
        guess = g[1]
    out_items = []
    for it in its:
        fs = []
        for r in it["files"]:
            f = tv_file(f"{tid}/{r}")
            v = bool(f) and f.suffix.lower() in VID
            fs.append(dict(n=r, v=v, th=media_url("tvthumb", tid, r),
                           src=media_url("tvlite" if v and ex_lite(f) else "tv", tid, r), hd=media_url("tv", tid, r)))
        out_items.append(dict(key=it["key"], v=it["v"], g=it.get("g", ""), files=fs))
    job = claude_tab.JOBS.get(guess) if guess else None
    return dict(id=tid, title=info.get("title") or t.get("title") or "", note=info.get("note") or t.get("note") or "",
                phase=tests_tab.phase(tid), items=out_items, review={k: rv.get(k) for k in ("items", "verdict", "comment", "sent")}, chat=guess,
                chats=[{"id": c["id"], "title": c["title"]} for c in chats],
                job={"state": job.get("state"), "err": job.get("err")} if job else None)


def decide_post(act: str, req: dict) -> dict:
    k, i = str(req.get("key") or ""), str(req.get("id") or "")
    if act == "act":
        return decide_tab.act(k, str(req.get("v") or ""), str(req.get("c") or ""), req.get("sel"), req.get("own"), str(req.get("chat") or ""))
    if act == "hide":
        return decide_tab.hide(k, req.get("on") is not False)
    f = {"undo": decide_tab.undo, "force": decide_tab.force, "retry": decide_tab.retry}.get(act)
    return f(i) if f else {"ok": False, "msg": "?"}


def test_send(tid: str, cid: str) -> dict:
    c = next((c for c in claude_tab.chats() if c["id"] == cid), None)
    if not c:
        return {"ok": False, "msg": "выберите чат"}
    info = tests_tab._info(OUT / "_work" / tid / "test")
    title = info.get("title") or (tests_tab.review_titles().get(tid) or {}).get("title") or ""
    text = tests_tab.message(tid, title)
    res = claude_tab.ask(cid, text)
    if res.get("ok"):
        tests_tab.record_sent(tid, cid, c["title"], text)
    return res


def _put(tmp: Path, t: Path) -> Path | None:
    """Готовый файл на место; если его уже сделал другой процесс (и он сейчас отдаётся) — берём тот."""
    try:
        os.replace(tmp, t)
    except OSError:
        tmp.unlink(missing_ok=True)
    return t if t.exists() else None


def ex_thumb(f: Path) -> Path | None:
    """Превью 360 px (кадр на 0,8 с / уменьшенный слайд), кэш output/_work/_ex_thumbs."""
    try:
        key = hashlib.sha1(f"{f}|{f.stat().st_mtime_ns}".encode()).hexdigest()[:24]
    except OSError:
        return None
    t = EX_THUMBS / f"{key}.jpg"
    if t.exists():
        return t
    EX_THUMBS.mkdir(parents=True, exist_ok=True)
    tmp = EX_THUMBS / f"{key}.{threading.get_ident()}.tmp.jpg"
    for ss in (["-ss", "0.8"], []) if f.suffix.lower() in VID else ([],):
        try:
            subprocess.run([FFMPEG, "-v", "error", "-y", *ss, "-i", str(f), "-frames:v", "1", "-vf", "scale=360:-2",
                            "-q:v", "5", str(tmp)], timeout=30, capture_output=True, creationflags=NO_WIN)
        except (OSError, subprocess.SubprocessError):
            return None
        if tmp.exists() and tmp.stat().st_size > 0:
            return _put(tmp, t)
    return None


EX_LITE = OUT / "_work" / "_ex_lite"
LITE_LOCK = threading.Lock()


def ex_lite(f: Path, make: bool = False) -> Path | None:
    """Лёгкая копия ролика для телефона: 720 px по ширине, NVENC 1,8 Мбит/с, moov в начале (в ~2,5 раза меньше)."""
    try:
        key = hashlib.sha1(f"{f}|{f.stat().st_mtime_ns}".encode()).hexdigest()[:24]
    except OSError:
        return None
    t = EX_LITE / f"{key}.mp4"
    if t.exists() or not make:
        return t if t.exists() else None
    EX_LITE.mkdir(parents=True, exist_ok=True)
    tmp = EX_LITE / f"{key}.{threading.get_ident()}.tmp.mp4"
    # декод процессором: запуск декодера CUDA стоит ~8 с на файл, а 7-секундный ролик целиком декодируется за ~0,5 с
    cmd = [FFMPEG, "-v", "error", "-y", "-i", str(f), "-vf", "scale='min(720,iw)':-2",
           "-c:v", "h264_nvenc", "-preset", "p4", "-b:v", "1.8M", "-maxrate", "2.5M", "-bufsize", "4M",
           "-profile:v", "high", "-g", "60", "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, timeout=600, capture_output=True, creationflags=NO_WIN)
    except (OSError, subprocess.SubprocessError):
        pass
    if tmp.exists() and tmp.stat().st_size > 10_000 and tmp.stat().st_size < f.stat().st_size:
        return _put(tmp, t)
    tmp.unlink(missing_ok=True)
    return None


def warm_examples(workers: int = 4) -> None:
    """Превью + лёгкие копии всех примеров (свежие сдачи первыми). Запуск: python progress_server.py --warm"""
    from concurrent.futures import ThreadPoolExecutor
    jobs = [f for r in sorted(reports(), key=lambda r: -r["at"]) for m in r["media"]
            if (f := ex_file(f"{r['dir']}/{m}"))]
    vids = [f for f in jobs if f.suffix.lower() in VID]
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(ex_thumb, jobs))
        print(f"превью: {len(jobs)} за {time.time() - t0:.0f} с", flush=True)
        done = 0
        for _ in ex.map(lambda f: ex_lite(f, make=True), vids):
            done += 1
            if done % 50 == 0 or done == len(vids):
                print(f"лёгкие копии: {done}/{len(vids)} за {time.time() - t0:.0f} с", flush=True)


def examples_of(d: str) -> list[dict]:
    r = next((x for x in reports() if x["dir"] == d), None)
    if not r:
        return []
    out = []
    for m in r["media"]:
        v = os.path.splitext(m)[1].lower() in VID
        f = ex_file(f"{d}/{m}") if v else None
        out.append(dict(n=m, v=v, g=m.split("/")[0] if "/" in m else "", th=media_url("exthumb", d, m),
                        src=media_url("exlite" if f and ex_lite(f) else "ex", d, m), hd=media_url("ex", d, m)))
    return out


def thumbs_loop() -> None:
    """Прогрев превью: свежие тесты (3 дня) и сдачи первыми — открытие примеров сразу показывает картинки."""
    time.sleep(20)
    while True:
        for st in tests_tab.sets({}):
            if time.time() - st["t"] < 3 * 86400:
                tests_warm(st["id"])
        for r in sorted(reports(), key=lambda r: -r["at"]):
            for m in r["media"]:
                f = ex_file(f"{r['dir']}/{m}")
                if f:
                    ex_thumb(f)
                    if f.suffix.lower() in VID:
                        with LITE_LOCK:
                            ex_lite(f, make=True)
        time.sleep(600)


MEDIA_PREFIX = ("/ex/", "/exthumb/", "/exlite/", "/tv/", "/tvthumb/", "/tvlite/", "/up/", "/upthumb/", "/trv/")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path.startswith(("/api/claude/", "/api/tests/", "/api/decide/", "/api/push/")):
            # чужой сайт в браузере не пошлёт свой заголовок без разрешения сервера → вопрос в Claude только со своей страницы
            o = self.headers.get("Origin")
            if self.headers.get("X-Farm") != "1" or (o and urllib.parse.urlsplit(o).netloc not in
                                                     {self.headers.get("Host"), self.headers.get("X-Forwarded-Host")}):
                self.send_response(403)
                self.end_headers()
                return
            n = int(self.headers.get("Content-Length") or 0)
            if self.path.startswith("/api/claude/upload"):      # вложение: тело — сам файл, имя — в ?name=
                nm = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("name", ["file"])[0]
                res, req, area, act = upload_save(self.rfile, n, nm), {}, "", ""
            elif self.path.startswith("/api/claude/voicewarm"):   # нажали 🎤 — модель грузится, пока идёт запись
                threading.Thread(target=voice_start, daemon=True).start()
                res, req, area, act = {"ok": True}, {}, "", ""
            elif self.path.startswith("/api/claude/voice"):    # тело — сама запись (webm/m4a), не JSON
                res = (voice_text(self.rfile.read(n), self.headers.get("Content-Type") or "") if n <= 40_000_000
                       else {"ok": False, "msg": "запись слишком длинная"})
                req, area, act = {}, "", ""
            else:
                try:
                    req = json.loads(self.rfile.read(min(n, 100_000)).decode("utf-8", "replace") or "{}")
                except ValueError:
                    req = {}
                area, act = self.path.strip("/").split("/")[1:3]
            cid = str(req.get("c") or "")
            if not area:
                pass
            elif area == "decide":                         # вкладка «👉 Решения» (decide_tab.py)
                res = decide_post(act, req)
            elif area == "push":                           # уведомления на телефон (events_tab.py, webpush.py)
                res = events_tab.post(act, req)
            elif area == "tests":
                tid = str(req.get("id") or "")
                res = (tests_tab.mark(tid, str(req.get("key") or ""), req.get("v"), req.get("c")) if act == "mark"
                       else test_send(tid, str(req.get("chat") or "")) if act == "send" else {"ok": False, "msg": "?"})
            else:
                res = (claude_tab.ask(cid, str(req.get("q") or ""), bool(req.get("again"))) if act == "ask" else claude_tab.force(cid) if act == "force"
                       else claude_tab.cancel(cid) if act == "cancel"
                       else claude_tab.answer(cid, str(req.get("id") or ""), req.get("sel"), req.get("own")) if act == "answer"
                       else {"ok": False, "msg": "?"})
            body = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/api/queue/"):
            parts = self.path.strip("/").split("/")          # api/queue/start | api/queue/<up|down|skip>/<id>
            res = queue_start() if parts[2] == "start" else queue_edit(parts[2], parts[3] if len(parts) > 3 else "")
            body = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def send_example(self) -> None:
        """/ex/<папка примеров>/<файл>: ролик или слайд из output/_примеры, с докачкой (Range) — без неё телефон видео не играет."""
        kind = self.path.split("/")[1]                       # ex | exthumb | exlite — примеры; tv | tvthumb | tvlite — тесты
        rel = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path[len(kind) + 2:])
        f = (ex_file(rel) if kind.startswith("ex") else up_file(rel) if kind.startswith("up")
             else trends_tab.media_file(rel) if kind == "trv" else tv_file(rel))      # trv — ролики вкладки «📈 Тренды»
        if f and kind.endswith("thumb"):
            f = ex_thumb(f)
        elif f and kind.endswith("lite"):
            f = ex_lite(f) or f
        if not f:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        size = f.stat().st_size
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        try:
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start, end = int(m.group(1)), min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
                else:
                    start = max(0, size - int(m.group(2)))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", {".mp4": "video/mp4", ".mov": "video/quicktime", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                                              ".png": "image/png", ".webp": "image/webp", ".m4v": "video/mp4",
                                              ".webm": "video/webm"}[f.suffix.lower()])
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            with open(f, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    b = fh.read(min(1 << 20, left))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass                                        # перемотали или закрыли — браузер оборвал запрос

    def do_GET(self):
        if self.path.startswith(MEDIA_PREFIX):
            return self.send_example()
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "")   # телефон по мобильной сети: в 5–8 раз меньше
        zipped = False
        pub = PUBLIC_FILES.get(urllib.parse.urlsplit(self.path).path)
        if pub:                                         # значок и описание для «На главный экран» — открыты всем
            body, ctype = (ROOT / "assets" / "dashboard" / pub[0]).read_bytes(), pub[1]
            try:
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass
            return
        bg = self.headers.get("X-Bg") == "1"             # передний процесс держит кэш свежим — это не «смотрят»
        if self.path.startswith("/api/status"):
            body, zipped = status_cached(gz, bg), gz
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/queue"):
            body = json.dumps(queue_list(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/examples"):
            d = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("d", [""])[0]
            body = json.dumps(examples_of(d), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/claude/chats"):
            body = json.dumps(claude_tab.api_chats(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/claude/thread"):
            c = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("c", [""])[0]
            body = json.dumps(thread_with_att(c), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/log"):            # вкладка «🔔 События»: журнал всего, что произошло (events_tab.py)
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                before = float(qs.get("before", ["0"])[0])
            except ValueError:
                before = 0.0
            body = json.dumps(events_tab.data(qs.get("k", [""])[0], qs.get("q", [""])[0][:200], before), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/push"):
            body = json.dumps(events_tab.push_info(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/events") or self.path.startswith("/api/page/events"):
            body = (ROOT / "events.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/api/decide/count"):
            body = json.dumps(decide_tab.count(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/decide"):         # вкладка «👉 Решения»: всё, что ждёт юзера
            body = json.dumps(decide_tab.feed(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/checks"):         # вкладка «🔎 Проверки»: журнал автопроверки сдачи (check_tab.py)
            body = json.dumps(check_tab.data(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/decide") or self.path.startswith("/api/page/decide"):   # /api/page/… — см. progress_dashboard.html
            body = (ROOT / "decide.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/checks") or self.path.startswith("/api/page/checks"):
            body = (ROOT / "checks.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/api/tests/one"):
            tid = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("id", [""])[0]
            body = json.dumps(test_one(tid), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/tests"):
            sets = tests_sets()
            for st in sets:
                st["th"] = media_url("tvthumb", st["id"], st.pop("first"))
            body = json.dumps({"sets": sets}, ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/projects/one"):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            body = json.dumps(project_one(qs.get("id", [""])[0], qs.get("fresh", [""])[0] == "1"), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/projects"):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("q", [""])[0]
            body = json.dumps(projects_api(q, bg), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/tasks/one"):      # вкладка «📋 Задачи»: задача ClickUp целиком (tasks_tab.py)
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            body = json.dumps(tasks_tab.one(qs.get("id", [""])[0], qs.get("fresh", [""])[0] == "1"), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/api/tasks"):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)      # fresh=1 — страницу обновили, F5 (22.12)
            body = json.dumps(tasks_tab.tasks(force=qs.get("fresh", [""])[0] == "1"), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/tasks"):
            body = (ROOT / "tasks.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/api/trends"):         # вкладка «📈 Тренды»: дайджест трекера трендов (trends_tab.py)
            day = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("day", [""])[0]
            body = json.dumps(trends_tab.data(day, media_url), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/trends"):
            body = (ROOT / "trends.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/projects"):
            body = (ROOT / "projects.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/tests"):
            body = (ROOT / "tests.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/claude"):
            body = (ROOT / "claude.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/api/delivered"):
            if not bg:
                DLV["want"] = time.time()
            if urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("fresh", [""])[0] == "1":
                DLV["force"] = True                       # ответ — сразу, свежий пересчёт NAS придёт следом толчком
            js = DLV.get("json")
            body = js[1] if js and time.time() - js[0] < 90 else json.dumps(delivered(watch=not bg), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path.startswith("/done"):
            body = (ROOT / "delivered.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        elif self.path.startswith("/launch") or self.path.startswith("/queue"):
            body = (ROOT / "launch.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        else:
            body = (ROOT / "progress_dashboard.html").read_bytes()
            ctype = "text/html; charset=utf-8"
        if gz and not zipped:
            body, zipped = gzip.compress(body, 5), True
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass                                        # вкладку закрыли/обновили посреди ответа — не страшно


# ---------------------------------------------------------------- вход по паролю (порт PUBLIC_PORT)
def set_password(pw: str | None = None) -> dict:
    """Новый пароль (по умолчанию случайный) и новый ключ сессий — все старые входы сбрасываются."""
    pw = pw or secrets.token_urlsafe(12)
    salt = secrets.token_bytes(16)
    conf = {"salt": salt.hex(), "iter": 300_000, "secret": secrets.token_hex(32),
            "hash": hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 300_000).hex()}
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTH_FILE.write_text(json.dumps(conf), encoding="utf-8")
    PASS_FILE.write_text(pw + "\n", encoding="utf-8")
    return conf


def auth_conf() -> dict:
    return json.loads(AUTH_FILE.read_text(encoding="utf-8")) if AUTH_FILE.exists() else set_password()


def password_ok(pw: str) -> bool:
    c = auth_conf()
    got = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(c["salt"]), c["iter"]).hex()
    return hmac.compare_digest(got, c["hash"])


def session_value() -> str:
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    return exp + "." + hmac.new(auth_conf()["secret"].encode(), exp.encode(), "sha256").hexdigest()


def session_ok(v: str) -> bool:
    exp, _, sig = v.partition(".")
    if not exp.isdigit() or int(exp) < time.time():
        return False
    return hmac.compare_digest(sig, hmac.new(auth_conf()["secret"].encode(), exp.encode(), "sha256").hexdigest())


FAILS: dict[str, deque] = {}                            # адрес → время неудачных попыток
FAIL_MAX, FAIL_WINDOW = 10, 600

LOGIN_HTML = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Вход · прогресс</title>
%HEAD%<style>
:root{--bg:#f6f7f9;--card:#fff;--text:#16181d;--muted:#6b7280;--line:#e5e7eb;--acc:#2f6fec;--err:#d03b3b}
@media (prefers-color-scheme:dark){:root{--bg:#111317;--card:#1a1d23;--text:#e8eaee;--muted:#9aa1ad;--line:#2a2e36;--acc:#5b8cff}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--text);
 font:16px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;padding:16px;box-sizing:border-box}
form{width:100%;max-width:340px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px 20px}
h1{font-size:20px;margin:0 0 4px}p{color:var(--muted);font-size:14px;margin:0 0 16px}
input{width:100%;box-sizing:border-box;font-size:17px;padding:12px 14px;border:1px solid var(--line);border-radius:10px;
 background:var(--bg);color:var(--text)}
button{width:100%;margin-top:12px;font-size:17px;padding:12px;border:0;border-radius:10px;background:var(--acc);color:#fff}
.e{color:var(--err);font-size:14px;margin:10px 0 0;min-height:1em}
</style></head><body><form method="post" action="/login">
<h1>Прогресс генерации</h1><p>Введите пароль, чтобы открыть дашборд.</p>
<input type="password" name="password" autocomplete="current-password" autofocus required>
<button type="submit">Войти</button><div class="e">%ERR%</div></form></body></html>"""


class HA(H):
    """Вход снаружи: страницы и данные — только после пароля (сессия на год); кнопки очереди — только со своей страницы."""

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def inner_get(self):                                # после входа; передний процесс (dash_front) отдаёт своё
        H.do_GET(self)

    def inner_post(self):
        H.do_POST(self)

    def _ip(self) -> str:
        # слушаем только 127.0.0.1 → снаружи приходят через свой прокси (Tailscale), он дописывает адрес В КОНЕЦ;
        # первые адреса присылает сам клиент — им не верим, иначе обход лимита попыток
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[-1].strip()

    def _authed(self) -> bool:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and session_ok(v):
                return True
        return False

    def _same_origin(self) -> bool:
        o = self.headers.get("Origin")
        if o:                                           # прокси может подменить Host — тогда настоящий в X-Forwarded-Host
            return urllib.parse.urlsplit(o).netloc in {self.headers.get("Host"), self.headers.get("X-Forwarded-Host")}
        return self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"

    def _reply(self, code: int, body: bytes = b"", ctype: str = "text/html; charset=utf-8", extra: tuple = ()):
        try:
            self.send_response(code)
            for k, v in extra:
                self.send_header(k, v)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _locked(self) -> bool:
        q = FAILS.setdefault(self._ip(), deque())
        while q and q[0] < time.time() - FAIL_WINDOW:
            q.popleft()
        return len(q) >= FAIL_MAX

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login":
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            err = {"1": "Неверный пароль.", "2": "Слишком много попыток — подождите 10 минут."}.get(q.get("e", [""])[0], "")
            return self._reply(200, LOGIN_HTML.replace("%ERR%", err).replace("%HEAD%", APP_HEAD).encode("utf-8"))
        if path in PUBLIC_FILES:
            return self.inner_get()
        if path == "/logout":
            return self._reply(303, extra=(("Location", "/login"), ("Set-Cookie", f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict")))
        if path.startswith(MEDIA_PREFIX) and media_ok(self.path):
            return self.inner_get()
        if not self._authed():
            if path.startswith("/api/"):
                return self._reply(401, b'{"error": "login"}', "application/json")
            return self._reply(303, extra=(("Location", "/login"),))
        self.inner_get()

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login":
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            pw = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace")).get("password", [""])[0]
            if self._locked():
                return self._reply(303, extra=(("Location", "/login?e=2"),))
            if password_ok(pw):
                cookie = f"{COOKIE}={session_value()}; Max-Age={SESSION_DAYS * 86400}; Path=/; HttpOnly; Secure; SameSite=Strict"
                return self._reply(303, extra=(("Location", "/"), ("Set-Cookie", cookie)))
            FAILS[self._ip()].append(time.time())
            time.sleep(1)
            return self._reply(303, extra=(("Location", "/login?e=1"),))
        if not self._authed() or not self._same_origin():
            return self._reply(403, b'{"error": "forbidden"}', "application/json")
        self.inner_post()


WORKER_LOCK = None


def worker_port() -> int:
    """--port N: запасной порт, когда прежний рабочий завершён, но Windows его не отпускает (29.12: завис на обращении к NAS)."""
    return int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else WORKER_PORT


def worker_lock() -> bool:
    """Рабочий процесс — только один. 24.12: рабочий 3 с не отвечал под нагрузкой, передний поднял второй рядом, и оба слали
    альбомы в Телеграм (Windows пускает двоих на один порт). Замок снимает сама Windows, когда процесс завершился."""
    global WORKER_LOCK
    if os.name != "nt":
        return True
    import msvcrt
    pt = worker_port()
    f = open(OUT / "_work" / ("_dash_worker.lock" if pt == WORKER_PORT else f"_dash_worker_{pt}.lock"), "a+b")
    f.seek(1024)                                           # за концом файла: читать файл замок не мешает
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        return False
    WORKER_LOCK = f
    return True


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--set-password" in sys.argv:                 # --set-password [свой_пароль]; без значения — случайный
        i = sys.argv.index("--set-password")
        set_password(sys.argv[i + 1] if i + 1 < len(sys.argv) else None)
        print(f"новый пароль записан в {PASS_FILE}")
        return 0
    if "--warm" in sys.argv:                         # превью и лёгкие копии всех примеров разом
        warm_examples()
        return 0
    auth_conf()
    try:                                                  # партия грузит процессор на 100 % — страницы всё равно отвечают сразу (21.12)
        psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS if os.name == "nt" else -5)
    except (OSError, psutil.Error):
        pass
    worker = "--worker" in sys.argv
    if not worker and "--single" not in sys.argv:          # 21.12: два процесса — передний отдаёт готовое, рабочий считает
        import dash_front
        return dash_front.run(sys.modules[__name__])
    if worker and not worker_lock():
        return 0                                          # рабочий уже есть
    threading.Thread(target=sampler, daemon=True).start()
    threading.Thread(target=status_loop, daemon=True).start()
    threading.Thread(target=delivered_loop, daemon=True).start()
    threading.Thread(target=thumbs_loop, daemon=True).start()
    threading.Thread(target=tg_loop, daemon=True).start()
    threading.Thread(target=projects_tab.scan_loop, daemon=True).start()
    threading.Thread(target=projects_loop, daemon=True).start()
    threading.Thread(target=tasks_tab.loop, daemon=True).start()
    threading.Thread(target=check_loop, daemon=True).start()
    decide_tab.init(sys.modules[__name__])
    events_tab.init(sys.modules[__name__])
    if worker:                                            # только для переднего процесса, наружу не смотрит
        ThreadingHTTPServer.daemon_threads = True
        ThreadingHTTPServer(("127.0.0.1", worker_port()), H).serve_forever()
        return 0
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PUBLIC_PORT), HA).serve_forever, daemon=True).start()
    print(f"прогресс: http://localhost:{PORT} · с паролем (для доступа снаружи): http://localhost:{PUBLIC_PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
