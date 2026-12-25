#!/usr/bin/env python3
"""Окно «Схожесть роликов · 0–1 %» (tools/uniq_check.html) + Python за ним.

Вкладка «Новая версия ролика»: страница отправляет сюда 1 или несколько роликов (у каждого свои версии,
схожесть — только внутри своего ролика; версии всех роликов идут одной очередью на видеокарте), здесь делаются версии нашим способом —
распаковка + зум (crop/resize) в распаковщике видеокарты, лёгкий eq в памяти, NVENC, звук копией, метаданные
вычищены (gpu_ffmpeg.CLEAN). Каждая версия сразу проверяется тем же методом, что check_uniq_allframes
(real_hash всего кадра, ближайший кадр другого ролика ≤ 40 бит, общие кадры / кадры короче) против оригинала
и уже принятых версий; выше нормы — переделывается с другим зумом/местом кадра.

Запуск — ярлык на рабочем столе: pythonw uniq_tool_server.py (если уже запущен — просто открывает окно).
"""
from __future__ import annotations

import itertools
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
if sys.platform == "win32":                     # запуск ярлыком (pythonw): ffmpeg/nvidia-smi без мигающих чёрных окон
    _Popen = subprocess.Popen

    class _NoWindow(_Popen):
        def __init__(self, *a, **k):
            k.setdefault("creationflags", 0x08000000)          # CREATE_NO_WINDOW
            super().__init__(*a, **k)
    subprocess.Popen = _NoWindow
os.environ.setdefault("UF_HWDEC", "4")

PORT = 8796
PAGE = ROOT / "tools" / "uniq_check.html"
WORK = ROOT / "output" / "_work" / "uniq_tool"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PROFILE = Path.home() / ".uniq_check_chrome"
URL = f"http://127.0.0.1:{PORT}/"
ZMIN, ZMAX = 1.20, 1.35                     # зум видео ≤ 1,35 (правило проекта); 1,2 — уже 0 % с оригиналом
IDLE_EXIT = 45 * 60                          # без окна и работы 45 мин — сервер сам выключается

JOBS: dict[str, dict] = {}
BATCHES: dict[str, Path] = {}                # несколько роликов за раз: одна общая папка на пачку
LOCK = threading.Lock()
CNT = itertools.count(1)
NWORK = 4                                    # версий одновременно (на все ролики сразу); ffmpeg ещё ждёт gpu_slot
TASKQ: "queue.Queue[tuple[dict, dict]]" = queue.Queue()   # версии всех роликов по порядку загрузки
PREP = threading.Semaphore(2)                # отпечатки оригиналов — не больше 2 сразу
_WSTARTED: list[bool] = [False]
# ноутбук (docs/TWO_MACHINES.md): собирает часть версий Quick Sync'ом, проверку делает ПК
RQ = WORK / "_remote"
RWORK = int(os.environ.get("UNIQ_REMOTE_PAR", "2"))                 # версий сразу на ноутбуке
REMOTE_HOSTS = os.environ.get("UNIQ_REMOTE_HOSTS", "ttshop")        # пусто или 0 — без ноутбука
REMOTE = {"asked": 0.0, "bad_until": 0.0}
LAST_SEEN = [time.time()]


def log(*a):
    try:
        with open(WORK / "server.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError:
        pass


# ---------- видео ----------
def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate",
                          "-show_entries", "format=duration", "-of", "json", str(path)], capture_output=True, text=True).stdout
    d = json.loads(out or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        raise ValueError("в файле нет видео")
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    return {"codec": v["codec_name"], "w": int(v["width"]), "h": int(v["height"]), "fps": float(num) / float(den or 1),
            "dur": float(d.get("format", {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams", []))}


def tiktok_outro(src: Path, info: dict) -> float | None:
    """Конечная заставка TikTok (тёмный фон + логотип, ≥ 0,7 с в самом конце) → время, с которого резать; нет — None.
    Её у всех версий не изменить зумом (почти однотонный кадр) — она одна давала «55 % с оригиналом»; и по ней TikTok
    узнаёт скачанный ролик. Юзер 25.12: «в конце кадр тт вырежь — сначала»."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-map", "0:v:0", "-vf", "scale=72:128,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8)
    n = len(a) // (72 * 128)
    if n < 30:
        return None
    dark = (a[:n * 72 * 128].reshape(n, 128, 72) < 45).mean(axis=(1, 2))
    k = n
    while k > 0 and dark[k - 1] >= 0.85:
        k -= 1
    fps = info.get("fps") or 30
    if n - k < 0.7 * fps or k < 1.5 * fps:
        return None
    return k / fps


def cut_outro(src: Path, info: dict, cut: float, dest: Path) -> None:
    """Ролик без конечной заставки: кадры до cut (точно по кадру), звук обрезан там же; качество почти без потерь."""
    from core import gpu_ffmpeg as G
    nfr = int(round(cut * (info.get("fps") or 30)))
    enc = [a if a != "27" else "16" for a in G.NVENC]                    # -cq 27 → 16: это исходник для версий
    cmd = (["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-frames:v", str(nfr),
            "-t", f"{cut:.3f}"] + enc + ["-c:a", "aac", "-b:a", "192k"] + G.CLEAN + [str(dest)])
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not dest.exists():
        raise RuntimeError("ffmpeg (заставка): " + (r.stderr or "")[-300:])


def even(x: float) -> int:
    return int(round(x / 2)) * 2


def out_size(w: int, h: int) -> tuple[int, int]:
    k = min(1.0, 1920 / max(w, h))            # больше 1080p — уменьшаем до 1080p (правило проекта)
    return even(w * k), even(h * k)


def keep_box(w: int, h: int, relax: float = 1.0) -> tuple[float, float, float, float]:
    """Сколько можно срезать с каждого края (доля), чтобы текст в безопасной зоне остался целиком (docs/SAFE_ZONES.md):
    9:16 — x 140–940 из 1080, y 200–1540 из 1920; другие форматы — по 10 % с каждой стороны."""
    if h / max(w, 1) > 1.6:
        l, r, t, b = 140 / 1080, 140 / 1080, 200 / 1920, 380 / 1920
    else:
        l = r = t = b = 0.10
    return l * relax, r * relax, t * relax, b * relax


def pick_params(prev: list[dict], strong: bool, w: int = 1080, h: int = 1920, relax: float = 1.0) -> dict:
    """Зум + место кадра так, чтобы безопасная зона не обрезалась; новая версия — подальше от прежних."""
    l, r, t, b = keep_box(w, h, relax)
    best, best_d = None, -1.0
    for _ in range(400):
        z = random.uniform(1.27 if strong else ZMIN, ZMAX)
        m = 1 - 1 / z                                      # какая доля ширины/высоты срезается всего
        fx0, fx1 = max(0.0, 1 - r / m), min(1.0, l / m)
        fy0, fy1 = max(0.0, 1 - b / m), min(1.0, t / m)
        if fx0 > fx1 or fy0 > fy1:
            continue
        p = {"z": z, "fx": random.uniform(fx0, fx1), "fy": random.uniform(fy0, fy1),
             "br": random.uniform(-0.03, 0.03), "ct": random.uniform(0.95, 1.08), "sat": random.uniform(0.9, 1.15)}
        # расстояние в долях кадра: сдвиг окна + разница масштаба
        d = min((abs(q["fx"] * (1 - 1 / q["z"]) - p["fx"] * m) + abs(q["fy"] * (1 - 1 / q["z"]) - p["fy"] * m)
                 + 1.5 * abs(q["z"] - z) for q in prev), default=9.0)
        if d > best_d:
            best, best_d = p, d
    if best is None:                                       # формат, где зум ≥ 1,2 обязательно режет края
        best = {"z": ZMIN, "fx": 0.5, "fy": 0.5, "br": 0.0, "ct": 1.03, "sat": 1.05}
    return best


def desc(p: dict) -> str:
    sg = lambda v: ("+" if v >= 0 else "−") + f"{abs(v):.0f} %"
    return (f"зум {p['z']:.2f} · кадр {round(p['fx'] * 100)}/{round(p['fy'] * 100)} % · ярк. {sg(p['br'] * 100)} · "
            f"контр. {sg((p['ct'] - 1) * 100)} · цвет {sg((p['sat'] - 1) * 100)}")


def render(src: Path, info: dict, p: dict, dest: Path) -> None:
    from core import gpu_ffmpeg as G
    from core.gpu_slots import gpu_slot
    w, h = info["w"], info["h"]
    cw, ch = even(w / p["z"]), even(h / p["z"])
    x, y = even((w - cw) * p["fx"]), even((h - ch) * p["fy"])
    x, y = min(x, w - cw), min(y, h - ch)
    ow, oh = out_size(w, h)
    vf = f"eq=brightness={p['br']:.3f}:contrast={p['ct']:.3f}:saturation={p['sat']:.3f}"
    if info["fps"] > 30.5:
        vf += ",fps=30"
    try:
        inp = G.gpu_input(src, crop=(x, y, cw, ch), resize=(ow, oh))       # зум прямо в распаковщике видеокарты
    except ValueError:                                                     # кодек без cuvid — распаковка процессором
        inp = ["-i", str(src)]
        vf = f"crop={cw}:{ch}:{x}:{y},scale={ow}:{oh}:flags=bicubic," + vf
    enc = list(G.NVENC)
    if "-bsf:v" in enc:                                  # + убрать SEI (подписи кодировщика, если есть)
        enc[enc.index("-bsf:v") + 1] += ",filter_units=remove_types=6"
    else:
        enc += ["-bsf:v", "filter_units=remove_types=6"]
    cmd = (["ffmpeg", "-v", "error", "-y"] + inp + ["-map", "0:v:0", "-map", "0:a:0?", "-vf", vf] + enc
           + ["-c:a", "copy"] + G.CLEAN + ["-map_chapters", "-1", "-empty_hdlr_name", "1", str(dest)])
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not dest.exists() or dest.stat().st_size < 1000:
        raise RuntimeError("ffmpeg: " + (r.stderr or "")[-400:])


def hashes(path: Path, h: int):
    from core.uniq_fast import real_hash
    return real_hash(path, (0, h))


def pair_sims(R: list, thr: float = 40) -> dict:
    """Как check_uniq_allframes: для каждого кадра — ближайший кадр ДРУГОГО ролика (обычный и зеркальный)."""
    import numpy as np
    import torch
    from core.uniq_fast import DEV
    vid = np.concatenate([np.full(len(hh), i) for i, (hh, _) in enumerate(R)])
    A = torch.tensor(np.concatenate([hh for hh, _ in R]), dtype=torch.half, device=DEV)
    M = torch.tensor(np.concatenate([m for _, m in R]), dtype=torch.half, device=DEV)
    V = torch.tensor(vid, device=DEV)
    sa, sm = A.sum(1), M.sum(1)
    near = torch.full((len(A),), 999.0, device=DEV, dtype=torch.half)
    near_v = torch.full((len(A),), -1, dtype=torch.long, device=DEV)
    RC, CC = 1024, 32768
    for s in range(0, len(A), RC):
        q, qs, qv = A[s:s + RC], sa[s:s + RC, None], V[s:s + RC, None]
        for c in range(0, len(A), CC):
            for X, sx in ((A, sa), (M, sm)):
                d = torch.addmm(qs + sx[None, c:c + CC], q, X[c:c + CC].T, alpha=-2)
                d.masked_fill_(qv == V[None, c:c + CC], 999)
                mn, ix = d.min(1)
                upd = mn < near[s:s + RC]
                near[s:s + RC] = torch.where(upd, mn, near[s:s + RC])
                near_v[s:s + RC] = torch.where(upd, V[c + ix], near_v[s:s + RC])
    near, near_v = near.float().cpu().numpy(), near_v.cpu().numpy()
    per = np.bincount(vid, minlength=len(R))
    cnt: dict[tuple[int, int], int] = {}
    for i in np.nonzero(near <= thr)[0]:
        k = (int(min(vid[i], near_v[i])), int(max(vid[i], near_v[i])))
        cnt[k] = cnt.get(k, 0) + 1
    del A, M, V, sa, sm
    if DEV == "cuda":
        torch.cuda.empty_cache()
    return {k: float(c / min(per[k[0]], per[k[1]])) for k, c in cnt.items()}


def remote_alive() -> dict | None:
    """Помощник на ноутбуке пишет <машина>.alive раз в 3 с — свежий файл = ноутбук на связи и ждёт задания."""
    now = time.time()
    for f in RQ.glob("*.alive"):
        try:
            age = now - f.stat().st_mtime                   # время ПК (часы ноутбука отстают — по ним нельзя)
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if age < 15:
            return d
    return None


def remote_on() -> bool:
    return REMOTE_HOSTS not in ("", "0", "none") and time.time() >= REMOTE["bad_until"]


def ensure_remote() -> None:
    """Позвать ноутбук: задание farm_worker'у на ttshop (farm_jobs.py), если помощник ещё не запущен."""
    if not remote_on() or remote_alive() or time.time() - REMOTE["asked"] < 180:
        return
    REMOTE["asked"] = time.time()
    py = Path(sys.executable)
    py = py.with_name("python.exe") if py.with_name("python.exe").exists() else py
    try:
        r = subprocess.run([str(py), str(ROOT / "farm_jobs.py"), "run", "--hosts", REMOTE_HOSTS, "uniq_tool_remote.py"],
                           capture_output=True, text=True, timeout=30, cwd=str(ROOT))
        log("позвал ноутбук", REMOTE_HOSTS, ((r.stdout or "") + (r.stderr or "")).strip()[-200:])
    except Exception as e:                                   # noqa: BLE001
        log("ноутбук не позвать", repr(e))


def _own(claim: Path) -> bool:
    try:
        os.close(os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except OSError:
        return False


def remote_render(job: dict, it: dict, dest: Path) -> bool:
    """Версию собирает ноутбук. False — не взял за 20 с, пропал или не смог: тогда соберёт ПК."""
    RQ.mkdir(parents=True, exist_ok=True)
    tid = f"{job['id']}_{it['k']:02d}_{it['tries']}"
    task, claim, done = RQ / f"{tid}.task", RQ / f"{tid}.claim", RQ / f"{tid}.done"
    body = {"src": job["src"].relative_to(ROOT).as_posix(), "dest": dest.relative_to(ROOT).as_posix(),
            "info": job["info"], "p": it["p"]}
    tmp = RQ / f"{tid}.tmp"
    tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, task)
    t0, lost = time.time(), None
    try:
        while True:
            if done.exists():
                try:
                    d = json.loads(done.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    time.sleep(0.2)
                    continue
                if d.get("ok") and dest.exists():
                    it["host"] = d.get("host", "ноутбук")
                    return True
                log("ноутбук не собрал", it["name"], str(d.get("err", ""))[-300:])
                REMOTE["bad_until"] = time.time() + 300      # 5 мин всё на ПК
                return False
            alive = remote_alive()
            if not claim.exists():
                if (time.time() - t0 > 20 or not alive) and _own(claim):
                    return False                             # никто не взял — собирает ПК
            elif not alive:
                lost = lost or time.time()
                if time.time() - lost > 60:
                    log("ноутбук пропал с заданием", it["name"])
                    return False
            else:
                lost = None
            time.sleep(0.3)
    finally:
        for f in (task, claim, done):
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass


_PLOCK = threading.Lock()


def progress_file() -> None:
    """Дашборд 8767: сколько версий готово по всем роликам, что сейчас в работе."""
    with _PLOCK:
        _progress_file()


def _progress_file() -> None:
    pf = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
    try:
        act = [j for j in list(JOBS.values()) if not j.get("done")]
        if act and all(x.get("mb") or x.get("failed") for j in act for x in list(j["items"])) \
                and all(len(j["items"]) >= j["n"] for j in act):
            act = []                                         # всё собрано — не оставлять «1 из 1» на дашборде
        if not act:
            pf.unlink(missing_ok=True)
            return
        total = sum(max(j["n"], len(j["items"])) for j in act)
        done = sum(1 for j in act for x in list(j["items"]) if x.get("mb") or x.get("failed"))
        name = act[0]["name"] if len(act) == 1 else f"{len(act)} роликов"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps({"stage": f"новые версии {name}", "done": done, "total": total},
                                 ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def one(job: dict, it: dict, remote: bool = False) -> None:
    """Одна версия ролика: сборка → отпечатки → сверка ТОЛЬКО с оригиналом этого ролика и его принятыми версиями."""
    src, info, orig, items = job["src"], job["info"], job["orig"], job["items"]
    lim, thr, acc, chk = job["lim"] / 100, job["thr"], job["acc"], job["chk"]
    while True:
        it["tries"] += 1
        with chk:
            prev = [x["p"] for x in items if x is not it and x.get("p") and not x.get("failed")]
            it["p"] = pick_params(prev, it["tries"] > 1, info["w"], info["h"])
        it["desc"] = desc(it["p"])
        it["st"] = ("делаю" if it["tries"] == 1 else f"переделываю ({it['tries']})") + (" на ноутбуке" if remote else "")
        dest = job["dir"] / it["name"]
        t = time.time()
        it.pop("host", None)
        if not (remote and remote_on() and remote_render(job, it, dest)):
            it["st"] = it["st"].replace(" на ноутбуке", "")
            render(src, info, it["p"], dest)
        t1 = time.time()
        it["st"] = "проверяю"
        hv = hashes(dest, out_size(info["w"], info["h"])[1])
        log(f"{it['name']}: сборка {t1 - t:.1f} с ({it.get('host', 'ПК')}), отпечатки {time.time() - t1:.1f} с")
        with chk:
            R = [orig] + [a[1] for a in acc] + [hv]
            sims = pair_sims(R, thr)
            me = len(R) - 1
            it["simOrig"] = float(sims.get((0, me), 0.0))
            it["simOther"] = float(max([sims.get((j, me), 0.0) for j in range(1, me)], default=0.0))
            ok = bool(it["simOrig"] <= lim + 1e-12 and it["simOther"] <= lim + 1e-12)
            same_len = bool(info["fps"] > 30.5 or abs(len(hv[0]) - len(orig[0])) <= 1)
            if (ok and same_len) or it["tries"] >= 4:
                it["ok"] = ok and same_len
                it["frames"] = [len(orig[0]), len(hv[0])]
                it["mb"] = dest.stat().st_size / 1048576
                it["st"] = "готово" if it["ok"] else ("выше нормы" if not ok else "не совпало число кадров")
                if it["ok"]:
                    acc.append((it, hv))
                return
            dest.unlink(missing_ok=True)


def run_item(job: dict, it: dict, remote: bool = False) -> None:
    try:
        one(job, it, remote)
    except Exception as e:                                   # noqa: BLE001
        log("ошибка", it["name"], repr(e))
        it["st"], it["failed"] = "ошибка: " + str(e)[:200], True
    finally:
        if all(x.get("mb") or x.get("failed") for x in job["items"]):
            job["all"].set()
        progress_file()
        TASKQ.task_done()


def rworker() -> None:
    """Берёт версии из той же очереди, но только пока ноутбук на связи."""
    while True:
        if not remote_on() or not remote_alive():
            time.sleep(1)
            continue
        try:
            job, it = TASKQ.get(timeout=1)
        except queue.Empty:
            continue
        run_item(job, it, remote=True)


_VR = [0.0, 0]


def pc_gpu_full() -> bool:
    """Видеопамять ПК занята (чужая партия) — gpu_slot всё равно не пустит сборку; раз в 1 с, nvidia-smi."""
    if time.time() - _VR[0] > 1.0:
        try:
            from core.gpu_slots import vram_used_mb
            _VR[1] = vram_used_mb()
        except Exception:                                    # noqa: BLE001
            _VR[1] = 0
        _VR[0] = time.time()
    from core.gpu_slots import VRAM_MAX_MB
    return _VR[1] > VRAM_MAX_MB


def gworker() -> None:
    while True:
        if remote_on() and remote_alive() and pc_gpu_full():
            time.sleep(1)                                    # видеокарта ПК занята — версии берёт ноутбук
            continue
        try:
            job, it = TASKQ.get(timeout=1)
        except queue.Empty:
            continue
        run_item(job, it)


def ensure_workers() -> None:
    with LOCK:
        if not _WSTARTED[0]:
            for _ in range(NWORK):
                threading.Thread(target=gworker, daemon=True).start()
            for _ in range(RWORK):
                threading.Thread(target=rworker, daemon=True).start()
            _WSTARTED[0] = True


def run_job(job: dict) -> None:
    src, n = job["src"], job["n"]
    try:
        job["stage"] = "в очереди…"
        threading.Thread(target=ensure_remote, daemon=True).start()   # пока считаются отпечатки — ноутбук просыпается
        with PREP:
            info = probe(src)
            cut = tiktok_outro(src, info)
            if cut:                                          # сначала — без заставки TikTok в конце, версии — из него
                job["stage"] = "вырезаю заставку TikTok в конце…"
                t = src.with_name("_без_заставки_tiktok.mp4")
                cut_outro(src, info, cut, t)
                job["outro"] = round(info["dur"] - cut, 1)
                log(f"{job['id']}: заставка TikTok в конце {job['outro']} с — вырезана")
                job["src"] = src = t
                info = probe(src)
            job["info"] = info
            if not WARM.is_set():
                job["stage"] = "запускаю видеокарту…"
                WARM.wait(120)
            job["stage"] = "отпечатки оригинала…"
            t = time.time()
            job["orig"] = hashes(src, info["h"])
            log(f"{job['id']}: отпечатки оригинала {time.time() - t:.1f} с, кадров {len(job['orig'][0])}")
        base = re.sub(r"[^\w\-. ]+", "_", Path(job["name"]).stem)[:80] or "video"
        job["acc"], job["chk"], job["all"] = [], threading.Lock(), threading.Event()
        items = job["items"]
        for k in range(n):
            items.append({"k": k + 1, "name": f"{base}_v{k + 1}.mp4", "st": "ждёт", "tries": 0})
        job["stage"] = "делаю версии…"
        ensure_workers()
        for it in items:
            TASKQ.put((job, it))
        progress_file()
        job["all"].wait()
        okn = sum(1 for x in items if x.get("ok"))
        job["stage"] = (f"Готово: {okn} из {n} версий в норме (≤ {job['lim']:g} % с оригиналом и между собой) · "
                        f"{time.time() - job['t0']:.0f} с" + (f" · заставка TikTok в конце ({job['outro']:g} с) вырезана"
                                                              if job.get("outro") else ""))
    except Exception as e:                                   # noqa: BLE001
        log("ошибка задачи", repr(e))
        job["stage"] = "Ошибка: " + str(e)[:300]
    finally:
        job["done"] = True
        progress_file()


# ---------- сервер ----------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=lambda v: v.item() if hasattr(v, "item") else str(v)).encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_GET(self):
        LAST_SEEN[0] = time.time()
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path in ("/", "/index.html"):
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/ping":
            r = remote_alive() if remote_on() else None
            return self._json({"ok": True, "app": "uniq_tool", "remote": r and r.get("host")})
        if u.path == "/api/job":
            job = JOBS.get(q.get("id", ""))
            if not job:
                return self._json({"error": "нет такой задачи"}, 404)
            items = [{k: v for k, v in it.items() if k != "p"} for it in job["items"]]
            return self._json({"stage": job["stage"], "done": job.get("done", False), "items": items,
                               "dir": str(job["dir"]), "sec": round(time.time() - job["t0"])})
        if u.path == "/api/zip":                             # «Скачать все» для пачки: один zip без сжатия
            bd = BATCHES.get(q.get("batch", ""))
            if not bd:
                return self._json({"error": "нет такой пачки"}, 404)
            return self._zip(bd)
        if u.path == "/api/file":
            job = JOBS.get(q.get("id", ""))
            name = Path(q.get("name", "")).name
            f = job["dir"] / name if job else None
            if not f or not f.is_file():
                return self._json({"error": "нет файла"}, 404)
            return self._file(f, q.get("dl") == "1")
        self._json({"error": "нет такой страницы"}, 404)

    def _zip(self, bd: Path):
        import zipfile
        files = sorted(f for f in bd.rglob("*.mp4") if not f.name.startswith("_"))
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(bd.name + ".zip"))
        self.end_headers()
        self.close_connection = True
        try:
            with zipfile.ZipFile(self.wfile, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
                for f in files:
                    zf.write(f, f.relative_to(bd).as_posix())
        except (ConnectionError, OSError):
            pass

    def _file(self, f: Path, attach: bool):
        size = f.stat().st_size
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "") or "")
        a, b = 0, size - 1
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                a = int(rng.group(1))
                b = int(rng.group(2)) if rng.group(2) else size - 1
            else:
                a = max(0, size - int(rng.group(2)))
        b = min(b, size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Access-Control-Allow-Origin", "*")
        if rng:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        if attach:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(f.name))
        self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionError, OSError):
                    return
                left -= len(chunk)

    def do_POST(self):
        LAST_SEEN[0] = time.time()
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/api/version":
            name = Path(q.get("name") or "video.mp4").name
            n = max(1, min(50, int(q.get("n") or 1)))
            jid = time.strftime("%Y%m%d_%H%M%S") + f"_{next(CNT):03d}"
            stem = re.sub(r"[^\w\-]+", "_", Path(name).stem)[:40] or "video"
            bid = re.sub(r"[^\w\-]+", "", q.get("batch") or "")[:40]
            with LOCK:
                if bid:                                      # пачка: все ролики в одной папке, у каждого своя подпапка
                    bd = BATCHES.get(bid)
                    if bd is None:
                        bd = WORK / (time.strftime("%Y%m%d_%H%M%S") + "_пачка")
                        k = 2
                        while bd.exists():
                            bd = WORK / (time.strftime("%Y%m%d_%H%M%S") + f"_пачка_{k}")
                            k += 1
                        BATCHES[bid] = bd
                    d, k = bd / stem, 2
                    while d.exists():
                        d, k = bd / f"{stem}_{k}", k + 1
                else:
                    d = WORK / f"{jid}_{stem}"
                d.mkdir(parents=True, exist_ok=True)
            src = d / ("_оригинал" + (Path(name).suffix.lower() or ".mp4"))
            left = int(self.headers.get("Content-Length") or 0)
            with open(src, "wb") as fh:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    fh.write(chunk)
                    left -= len(chunk)
            job = {"id": jid, "name": name, "src": src, "dir": d, "n": n, "lim": float(q.get("lim") or 1),
                   "thr": float(q.get("thr") or 40), "items": [], "stage": "принят", "t0": time.time()}
            JOBS[jid] = job
            log("задача", jid, name, n)
            threading.Thread(target=run_job, args=(job,), daemon=True).start()
            return self._json({"id": jid})
        if u.path == "/api/open":
            job = JOBS.get(q.get("id", ""))
            d = BATCHES.get(q.get("batch", "")) or (job["dir"] if job else None)
            if d:
                os.startfile(d)                              # noqa: S606 — своя папка с результатом
            return self._json({"ok": bool(d)})
        self._json({"error": "нет такой страницы"}, 404)


WARM = threading.Event()


def warm() -> None:
    """Заранее: torch + видеокарта + модули сборки — первая версия не ждёт их загрузки (~10–40 с)."""
    t = time.time()
    try:
        import torch
        from core import gpu_ffmpeg  # noqa: F401
        from core import gpu_slots  # noqa: F401
        from core.uniq_fast import DEV
        if DEV == "cuda":
            (torch.ones(256, 256, device=DEV, dtype=torch.half) @ torch.ones(256, 256, device=DEV, dtype=torch.half)).sum().item()
    except Exception as e:                                   # noqa: BLE001
        log("прогрев", repr(e))
    WARM.set()
    log(f"прогрев {time.time() - t:.1f} с")


def open_window() -> None:
    if CHROME.exists():
        subprocess.Popen([str(CHROME), f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                          f"--app={URL}"], close_fds=True)
    else:
        import webbrowser
        webbrowser.open(URL)


def already_running() -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(URL + "api/ping", timeout=1.5) as r:
            return json.loads(r.read()).get("app") == "uniq_tool"
    except Exception:                                        # noqa: BLE001
        return False


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    if already_running():
        if "--no-window" not in sys.argv:
            open_window()
        return 0
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    log("старт", URL)
    if "--no-window" not in sys.argv:
        threading.Timer(0.3, open_window).start()

    def idle() -> None:
        while True:
            time.sleep(60)
            busy = any(not j.get("done") for j in JOBS.values())
            if not busy and time.time() - LAST_SEEN[0] > IDLE_EXIT:
                log("выключаюсь: окно закрыто")
                srv.shutdown()
                return
    threading.Thread(target=idle, daemon=True).start()
    threading.Thread(target=warm, daemon=True).start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
