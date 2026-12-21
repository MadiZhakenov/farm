"""Яндекс «ES YA»: быстрая партия 1000 (20 концепций × 50) из es_ya_v3.

Что ускоряет (против по-одному es_ya_v3.render_one):
  - исходник распакован ОДИН раз в общий файл кадров (src_rgb.u8, память страниц общая на все процессы) — без ffmpeg-распаковки
    на каждый ролик и без сбоев NVDEC под нагрузкой (зелёные кадры 16.12);
  - RGB → YUV420 на видеокарте, в NVENC идёт 3,1 МБ на кадр вместо 6,2 МБ и без перевода цвета на процессоре;
  - запись в ffmpeg в отдельном потоке (расчёт следующего кадра идёт, пока пишется предыдущий);
  - один процесс собирает много роликов подряд (CUDA, корпус телефона, шрифты, спрайты — прогреты);
  - заявки <ролик>.claim — несколько процессов (и вторая машина) берут общую очередь без дублей.

  python es_ya_fast.py plan [N_per_concept]          → output/_work/es_ya/batch/jobs.json
  python es_ya_fast.py worker <id>                     → собирает из общей очереди
  python es_ya_fast.py run <procs>                     → запускает procs рабочих (по выходу — сводка)
  python es_ya_fast.py one <concept> <sel> <out.mp4>   → один ролик быстрым путём (замер)
"""
from __future__ import annotations

import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch

import es_ya_core as core
import es_ya_v3 as V
from es_ya_kit import DEV, FPS, H, W

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output/_work/es_ya"
from core.farm_node import local_dir  # noqa: E402
SRC_CACHE = local_dir(WORK) / "src_rgb.u8"       # на ноутбуке — его диск (по сети 6 МБ на кадр не прочитать)
BATCH = WORK / "batch"
OUT_DIR = ROOT / "output/es_ya_yandex_500"          # 16.12 юзер: «попросили 500, а не 1000»
NFR = 900


# ---------- исходник: один раз в общий файл кадров ----------
def build_src_cache():
    if SRC_CACHE.exists() and SRC_CACHE.stat().st_size == NFR * H * W * 3:
        return
    SRC_CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SRC_CACHE.with_suffix(f".{os.getpid()}.tmp")
    with open(tmp, "wb") as f:
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "8", "-i", str(core.SRC), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             stdout=subprocess.PIPE)
        n = 0
        while True:
            b = p.stdout.read(H * W * 3)
            if len(b) < H * W * 3:
                break
            f.write(b)
            n += 1
        p.wait()
    assert n == NFR, n
    os.replace(tmp, SRC_CACHE)


class MemReader:
    """Как core.Reader, но кадры из общего файла (индекс кадра — тот же, что дала бы точная перемотка ffmpeg)."""
    _mm = None
    _pin = None

    def __init__(self, t0: float, t1: float = 0.0):
        if MemReader._mm is None:
            MemReader._mm = np.memmap(SRC_CACHE, np.uint8, "r", shape=(NFR, H, W, 3))
            MemReader._pin = torch.empty((H, W, 3), dtype=torch.uint8)
            if DEV.type == "cuda":
                MemReader._pin = MemReader._pin.pin_memory()
        self.t0 = t0
        self.base = int(math.ceil(t0 * core.SRC_FPS - 1e-6))
        self.idx, self.frame = -1, None

    def at(self, t: float) -> torch.Tensor:
        idx = min(NFR - 1, self.base + max(0, int(round((t - self.t0) * core.SRC_FPS))))
        if idx != self.idx:
            MemReader._pin.numpy()[:] = MemReader._mm[idx]
            self.frame = MemReader._pin.to(DEV, non_blocking=False)
            self.idx = idx
        return self.frame

    def close(self):
        pass


core.Reader = MemReader


# ---------- RGB → YUV420 (BT.601, как у swscale по умолчанию) на видеокарте ----------
_M = torch.tensor([[65.481, 128.553, 24.966], [-37.797, -74.203, 112.0], [112.0, -93.786, -18.214]], device=DEV) / 255.0


def to_yuv(fr: torch.Tensor) -> torch.Tensor:
    x = fr.float().clamp(0, 255)
    yuv = torch.einsum("hwc,kc->khw", x, _M)
    y = (yuv[0] + 16).round().clamp(0, 255).byte()
    uv = torch.nn.functional.avg_pool2d(yuv[1:][None], 2)[0] + 128
    uv = uv.round().clamp(0, 255).byte()
    return torch.cat([y.reshape(-1), uv[0].reshape(-1), uv[1].reshape(-1)])


class Writer:
    """ffmpeg NVENC (вход yuv420p) → сырой H.264 (без звука; куски склеиваются побайтно) + поток записи."""

    def __init__(self, out: Path):
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS),
                                   "-i", "-", "-c:v", "h264_nvenc", "-preset", os.environ.get("ESYA_PRESET", "p2"), "-bf", "0",
                                   "-rc", "vbr", "-cq", "21", "-maxrate", "12M", "-bufsize", "24M", "-forced-idr", "1",
                                   "-f", "h264", str(out)], stdin=subprocess.PIPE)
        self.q: queue.Queue = queue.Queue(maxsize=6)
        self.n = 0
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        while True:
            b = self.q.get()
            if b is None:
                break
            self.p.stdin.write(b)

    def put(self, fr: torch.Tensor):
        self.q.put(memoryview(to_yuv(fr).cpu().numpy()))
        self.n += 1

    def put_np(self, arr: np.ndarray):
        self.put(torch.from_numpy(np.ascontiguousarray(arr)).to(DEV))

    def close(self):
        self.q.put(None)
        self.th.join()
        self.p.stdin.close()
        return self.p.wait()


_DEV_CACHE = {}
SEG = BATCH / "seg"            # общие куски начала (0–20,6 с) по концепции: одинаковые кадры — один раз на все ролики
N0 = int(math.ceil(20.6 * FPS - 1e-6))           # кадров основы до набора вопроса (до 20,6 с всё от вопроса не зависит)
PROBE = [0.5, 1.5, 2.6, 3.5, 5.0, 7.0, 9.0, 10.5, 11.6, 12.2, 13.7, 15.5, 17.5, 19.0, 20.5]


def _frame(t, P, st, rd, dev, hooks, blur_cache):
    s = core.frame_spec(t, P, st)
    bg = s["bg"]
    src = rd.at(bg)
    fr = src.half()
    if s.get("blur", 0) > 0:
        key = (bg >= 32.0, round(bg * core.SRC_FPS))
        if key not in blur_cache:
            blur_cache.clear()
            blur_cache[key] = core.blur(src) * 0.62
        fr = fr * (1 - s["blur"]) + blur_cache[key] * s["blur"]
    if s.get("phone") is not None:
        fr = dev.paste(fr, s["phone"], s["top"], s.get("vy", 0), scale=s.get("scale", 1.0))
    return hooks.overlay(t, fr, P)


def _probe_key(P, st, rd, dev, hooks, name) -> str:
    """Отпечаток начала ролика: те же кадры в контрольных точках → начало одинаковое, берём готовый кусок."""
    import hashlib
    h = hashlib.sha1(f"{name}|{P.scale}|{P.top}|{hooks.pre_s(P)}|{json.dumps(hooks.r.get('pre'), ensure_ascii=False, sort_keys=True, default=str)}".encode())
    bc = {}
    for t in PROBE:
        h.update(to_yuv(_frame(t, P, st, rd, dev, hooks, bc)).cpu().numpy().tobytes())
    for b in hooks.blocks:                                  # блоки с состоянием (кэш спрайтов) — сбросить не нужно, кадры чистые
        pass
    return h.hexdigest()[:20]


def _put_gen(wr, gen, n_need):
    last, k = None, 0
    for fr in gen:
        if k >= n_need:
            break
        last = fr if isinstance(fr, torch.Tensor) else torch.from_numpy(np.ascontiguousarray(fr)).to(DEV)
        wr.put(last)
        k += 1
    while k < n_need and last is not None:
        wr.put(last)
        k += 1


def render_fast(a: dict, st: dict, out: Path, hooks, seed: int = 0, name: str = "", bg=None):
    """Тот же кадр, что core.render (frame_spec + телефон + слои рецепта), быстрее; начало (до 20,6 с) — общий кусок концепции."""
    P = core.Plan(typing_s=len(st["plan"]) / FPS, **(hooks.plan_kw() if hasattr(hooks, "plan_kw") else {}))
    dev = _DEV_CACHE.get("d")
    if dev is None:
        dev = _DEV_CACHE["d"] = core.Device()
    import es_ya_home as HM
    keep = {hash(HM.home_png())} | {hash(v) for v in HM.safari_pngs().values()} | {hash(st["input"][0])}
    dev.cache = {k: v for k, v in dev.cache.items() if (k if isinstance(k, int) else k[0]) in keep}   # видеопамять: только общие экраны
    rd = MemReader(0.0)
    wav = out.with_suffix(".wav")
    pre_s, post_s = hooks.pre_s(P), hooks.post_s(P)
    P.off = pre_s
    n_pre = int(round(pre_s * FPS))
    n_all = int(P.t_end * FPS)
    parts = []
    f0 = 0
    if name and os.environ.get("ESYA_NOSEG") != "1":
        key = _probe_key(P, st, rd, dev, hooks, name)
        SEG.mkdir(parents=True, exist_ok=True)
        seg = SEG / f"{key}.h264"
        lock = SEG / f"{key}.lock"
        if not seg.exists():
            try:
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.close(fd)
                tmp = SEG / f"{key}.{os.getpid()}.h264"
                wr = Writer(tmp)
                if n_pre:
                    _put_gen(wr, hooks.pre_frames(P), n_pre)
                bc = {}
                for f in range(N0):
                    wr.put(_frame(f / FPS, P, st, rd, dev, hooks, bc))
                if wr.close() != 0:
                    raise RuntimeError("ffmpeg кусок")
                os.replace(tmp, seg)
            except FileExistsError:
                pass                                       # кусок собирает соседний процесс — этот ролик целиком
        if seg.exists():
            parts.append(seg)
            f0 = N0
    body = out.with_name(out.stem + ".body.h264")
    wr = Writer(body)
    if not parts and n_pre:
        _put_gen(wr, hooks.pre_frames(P), n_pre)
    bc = {}
    for f in range(f0, n_all):
        wr.put(_frame(f / FPS, P, st, rd, dev, hooks, bc))
    if post_s > 0:
        _put_gen(wr, hooks.post_frames(P), int(round(post_s * FPS)))
    if wr.close() != 0:
        raise RuntimeError("ffmpeg тело")
    parts.append(body)

    def finish():                                        # звук + склейка — в фоне, пока считаются кадры следующего ролика
        core.build_audio(P, st, hooks.music, wav, extra=hooks.extra_sfx(P), seed=seed, off=pre_s, tail=post_s, music_db=hooks.music_db)
        vid = out.with_name(out.stem + ".v.mp4")         # сырой H.264 без отметок времени: сперва в mp4, потом звук (иначе звук теряется)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-fflags", "+genpts", "-r", str(FPS), "-f", "h264",
                            "-i", "concat:" + "|".join(str(x) for x in parts), "-c:v", "copy", str(vid)], capture_output=True)
        if r.returncode == 0:
            r = mux_audio(vid, wav, out)
        for x in (body, vid, wav):                       # файл бывает занят антивирусом — готовый ролик из-за этого не выкидываем
            _rm(x)
        if r.returncode != 0:
            raise RuntimeError("склейка: " + r.stderr.decode(errors="ignore")[-300:])
        return out
    return bg(finish) if bg else finish()


def _rm(p: Path, tries: int = 20):
    for _ in range(tries):
        try:
            p.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.25)


def mux_audio(vid: Path, wav: Path, out: Path):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vid), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                           "-c:a", "aac", "-b:a", "192k", "-ar", str(core.SR), "-map_metadata", "-1", "-movflags", "+faststart",
                           "-fflags", "+bitexact", "-flags:a", "+bitexact", "-metadata:s:v:0", "encoder=",   # без «encoder=Lavf…»
                           "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0", "handler_name=",
                           "-shortest", str(out)], capture_output=True)


def check(out: Path, expect_s: float) -> str | None:
    """Быстрая проверка готового без распаковки: число кадров видео и длина звука (полная покадровая — выборочно после партии)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets,duration",
                        "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.split()
    v = [x for x in r if x.startswith("video")]
    au = [x for x in r if x.startswith("audio")]
    if not v:
        return "нет видео"
    nfr = int(v[0].split(",")[-1])
    if abs(nfr / FPS - expect_s) > 0.15:
        return f"кадров {nfr} вместо {expect_s * FPS:.0f}"
    if not au or abs(float(au[0].split(",")[1]) - expect_s) > 0.3:
        return f"нет звука или он короче: {au}"
    return None


def one(name, sel, out: Path, var=0) -> float:
    import es_ya_cache
    a = V.load(sel)
    st = es_ya_cache.states(a)
    R = V.make_recipe(name, a, var)
    t0 = time.time()
    render_fast(a, st, out, R, seed=var, name=name)
    return time.time() - t0


# ---------- план 1000 ----------
THEMES = {
    "newyear": ["Новый год", "Праздники и поздравления"],
    "role": list(V.ROLE),
    "curious": ["Наука простыми словами", "Просто спросить", "Кино, книги, досуг", "Слова и языки"],
    "parents": ["Ужин из того, что есть", "Дом и уборка", "Телефон и техника", "Растения и дача", "Праздники и поздравления"],
    "naive": ["Просто спросить", "Наука простыми словами", "Слова и языки", "Телефон и техника"],
}


def plan(n=50):
    bank = V.bank()
    rnd = random.Random(2026)
    use = {i: 0 for i in range(len(bank))}
    jobs = []
    for ci, name in enumerate(V.CONCEPTS):
        th = THEMES.get(name)
        cand = [i for i, a in enumerate(bank) if not th or a.get("theme") in th]
        if len(cand) < n:
            cand += [i for i in range(len(bank)) if i not in cand]
        rnd.shuffle(cand)
        cand.sort(key=lambda i: use[i])                # сначала вопросы, которые ещё мало где были
        for k, i in enumerate(cand[:n]):
            use[i] += 1
            jobs.append({"concept": name, "sel": str(i), "var": k, "out": str(OUT_DIR / f"es_ya_{ci + 1:02d}_{name}_{k + 1:02d}.mp4")})
    BATCH.mkdir(parents=True, exist_ok=True)
    (BATCH / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(jobs), "роликов,", sum(1 for v in use.values() if v), "разных вопросов, макс. повторов вопроса", max(use.values()))


def plan_more(total: int, folder: str):
    """Добор (юзер 16.12: «200 штук, по 10–12 на концепцию, новые, а не то, что было»): в каждой концепции — вопросы, которых
    в этой концепции ещё не было (сначала те, что не были нигде), и новые номера вариаций (другой случайный рисунок рецепта)."""
    bank = V.bank()
    old = []
    for f in [BATCH / "jobs.json"]:                    # сданные 500 (планы 1000 не сданы — их сочетания можно)
        try:
            old += json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    seen = {(j["concept"], j["sel"]) for j in old}
    use = {i: 0 for i in range(len(bank))}
    for j in old:
        use[int(j["sel"])] = use.get(int(j["sel"]), 0) + 1
    names = list(V.CONCEPTS)
    base, extra = divmod(total, len(names))
    rnd = random.Random(1612)
    out_dir = ROOT / "output" / folder
    jobs = []
    for ci, name in enumerate(names):
        n = base + (1 if ci < extra else 0)
        th = THEMES.get(name)
        cand = [i for i, a in enumerate(bank) if (not th or a.get("theme") in th) and (name, str(i)) not in seen]
        if len(cand) < n:
            cand += [i for i in range(len(bank)) if (name, str(i)) not in seen and i not in cand]
        rnd.shuffle(cand)
        cand.sort(key=lambda i: use[i])
        for k, i in enumerate(cand[:n]):
            use[i] += 1
            jobs.append({"concept": name, "sel": str(i), "var": 100 + k,
                         "out": str(out_dir / f"es_ya_{ci + 1:02d}_{name}_{28 + k:02d}.mp4")})
    jf = BATCH / f"jobs_{folder}.json"
    jf.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(jobs), "роликов →", jf.name, "| вопросов не было нигде:", sum(1 for j in jobs if not any(o["sel"] == j["sel"] for o in old)))


def claim(out: Path) -> bool:
    c = out.with_suffix(".claim")
    try:
        fd = os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()}".encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def progress(done, total, stage, wid):
    p = ROOT / "output/_work/_qa_progress"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{os.getpid()}.json").write_text(json.dumps({"name": f"ES YA 1000 — рабочий {wid}", "stage": stage, "done": done, "total": total,
                                                       "ts": time.time()}, ensure_ascii=False), encoding="utf-8")


def worker(wid: str, jobs_file: Path | None = None):
    import es_ya_cache
    torch.set_num_threads(2)                             # без этого процессы душат друг друга потоками (numpy/torch ×20 на каждый)
    jobs = json.loads((jobs_file or BATCH / "jobs.json").read_text(encoding="utf-8"))
    for j in jobs:                                       # пути ПК → общая папка на ноутбуке (…\output\… от корня проекта)
        pp = Path(j["out"]).parts
        if "output" in pp:
            j["out"] = str(ROOT.joinpath(*pp[pp.index("output"):]))
    for j in jobs:
        Path(j["out"]).parent.mkdir(parents=True, exist_ok=True)
    log = open(BATCH / f"worker_{wid}.log", "a", encoding="utf-8")
    done = 0
    jobs.sort(key=lambda j: (j["var"], j["concept"]))   # по кругу по концепциям: общий кусок начала готов к следующему ролику концепции
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(1)
    pend = None
    state = {"done": 0}

    def after(fin, out, tmp, expect, t0):
        try:
            fin()
            bad = check(tmp, expect)
            if bad:
                raise RuntimeError(bad)
            os.replace(tmp, out)
            state["done"] += 1
            print(f"{time.strftime('%H:%M:%S')} {out.name} {time.time() - t0:.1f} с", file=log, flush=True)
            progress(state["done"], len(jobs), "сборка", wid)
        except Exception as e:
            print(f"{time.strftime('%H:%M:%S')} {out.name} ОШИБКА: {e}", file=log, flush=True)
            tmp.unlink(missing_ok=True)
            out.with_suffix(".claim").unlink(missing_ok=True)        # останется на добор

    for j in jobs:
        out = Path(j["out"])
        if out.exists() or not claim(out):
            continue
        tmp = out.with_name(out.stem + ".part.mp4")
        t0 = time.time()
        try:
            a = V.load(j["sel"])
            st = es_ya_cache.states(a)
            R = V.make_recipe(j["concept"], a, j["var"])
            P = core.Plan(typing_s=len(st["plan"]) / FPS, **R.plan_kw())
            expect = round((R.pre_s(P) + P.t_end + R.post_s(P)) * FPS) / FPS
            fin = render_fast(a, st, tmp, R, seed=j["var"], name=j["concept"], bg=lambda f: f)
        except Exception as e:
            print(f"{time.strftime('%H:%M:%S')} {out.name} ОШИБКА кадров: {e}", file=log, flush=True)
            out.with_suffix(".claim").unlink(missing_ok=True)
            continue
        if pend is not None:
            pend.result()
        pend = ex.submit(after, fin, out, tmp, expect, t0)
        if DEV.type == "cuda":
            torch.cuda.empty_cache()
    if pend is not None:
        pend.result()
    done = state["done"]
    progress(done, len(jobs), "готово", wid)


def run(procs: int, jobs_file: Path | None = None):
    build_src_cache()
    extra = [str(jobs_file)] if jobs_file else []
    ps = []
    for i in range(procs):
        env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2")
        ps.append(subprocess.Popen([sys.executable, "-X", "utf8", __file__, "worker", f"pc{i}"] + extra, cwd=ROOT, env=env))
        time.sleep(1.5)                                  # не все сразу (пик видеопамяти при старте)
    t0 = time.time()
    for p in ps:
        p.wait()
    od = Path(json.loads(jobs_file.read_text(encoding="utf-8"))[0]["out"]).parent if jobs_file else OUT_DIR
    n = len(list(od.glob("es_ya_*.mp4"))) - len(list(od.glob("*.part.mp4")))
    print(f"готово {n} за {(time.time() - t0) / 60:.1f} мин")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "cache":
        build_src_cache()
    elif cmd == "plan":
        plan(int(sys.argv[2]) if len(sys.argv) > 2 else 50)
    elif cmd == "worker":
        build_src_cache()
        worker(sys.argv[2], Path(sys.argv[3]) if len(sys.argv) > 3 else None)
    elif cmd == "run":                                   # run <procs> [jobs.json]
        run(int(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
    elif cmd == "plan_more":                             # plan_more <N> <папка> — новые сочетания, не как в прошлых партиях
        plan_more(int(sys.argv[2]), sys.argv[3])
    elif cmd == "tests":                                 # 20 тестов (по одному на концепцию) быстрым путём
        names = sys.argv[3].split(",") if len(sys.argv) > 3 else list(V.CONCEPTS)
        jf = BATCH / "tests_jobs.json"
        BATCH.mkdir(parents=True, exist_ok=True)
        jf.write_text(json.dumps([{"concept": n, "sel": V.CONCEPTS[n][1], "var": 0,
                                   "out": str(V.OUT / f"{list(V.CONCEPTS).index(n) + 1:02d}_{n}{'_b' if (V.OUT / f'{list(V.CONCEPTS).index(n) + 1:02d}_{n}.mp4').exists() else ''}.mp4")}
                                  for n in names],
                                 ensure_ascii=False), encoding="utf-8")
        t0 = time.time()
        run(int(sys.argv[2]), jf)
        print(f"тесты: {len(names)} за {time.time() - t0:.0f} с", flush=True)
    elif cmd == "one":
        build_src_cache()
        out = Path(sys.argv[4])
        dt = one(sys.argv[2], sys.argv[3], out)
        print(f"{out.name}: {dt:.1f} с; проверка: {check(out, 0) or 'ok'}")
