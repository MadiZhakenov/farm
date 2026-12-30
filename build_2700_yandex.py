"""POST-2700 Яндекс 1 · новые макеты (Егор без фона на цветной стене, телефон и текст отдельными слоями).

  python build_2700_yandex.py still <макет> <стена> <№ вопроса> [t1,t2,…]   — лист кадров в output/_work/2700/still
  python build_2700_yandex.py test                                         — тесты в output/_work/2700/test
  python build_2700_yandex.py batch [--n 250] [--part i/n]                 — партия
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import core.qos  # noqa: F401

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output/_work/2700"


def answers() -> list[dict]:
    import es_ya_cache as EC
    ans = json.loads(EC.ANS.read_text(encoding="utf-8"))
    return [a for a in ans if a.get("status") == "ok" and EC.path(a).exists()]


def make(look: str, wall: str, q: int, seed: int = 0):
    import y2700_eng as E
    import y2700_looks as L
    cx = E.Ctx(answers()[q], seed=seed)
    return L.LOOKS[look](cx, wall=wall, var=seed)


def cmd_still(a: list[str]) -> None:
    import torch
    from PIL import Image
    import y2700_eng as E
    look, wall, q = a[0], a[1], int(a[2])
    lk = make(look, wall, q)
    cx = lk.cx
    ts = [float(x) for x in a[3].split(",")] if len(a) > 3 else \
        [1.0, 3.0, 6.0, 10.2, 12.4, 14.2, 15.6, 17.0, 18.6, cx.tType + 1.6, cx.tFind + 0.5, cx.tBtn + 0.12, cx.tAns + 1.0, cx.tFull + 1.2,
         cx.tOut + 0.7, cx.tOut + 2.2]
    big = len(ts) <= 6
    tw, th = (540, 960) if big else (360, 640)
    cols = min(len(ts), 3 if big else 8)
    rows = (len(ts) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (30, 30, 30))
    t0 = time.time()
    with torch.no_grad():
        for n, t in enumerate(ts):
            sheet.paste(E.still(lk, t).resize((tw, th), Image.LANCZOS), ((n % cols) * tw, (n // cols) * th))
    cx.close()
    out = WORK / "still" / f"{look}_{wall}_{q}{'_z' if len(a) > 3 else ''}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=90)
    print(out, f"{time.time() - t0:.1f} с", "вопрос:", cx.a["q"], "| длина", round(cx.tEnd, 2))


def progress(stage: str, done: int, total: int) -> None:
    d = ROOT / "output/_work/_qa_progress"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{os.getpid()}.json").write_text(json.dumps({"stage": stage, "done": done, "total": total, "project": "2700 Яндекс 1"}, ensure_ascii=False),
                                           encoding="utf-8")


def qa(path: Path, expect: float, frames: int = 0) -> list[str]:
    """Размер, частота кадров, длительность, звук, громкость, чистые метаданные, пустые кадры."""
    import subprocess
    bad = []
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True,
                                  text=True, encoding="utf-8").stdout)
    v = next(x for x in j["streams"] if x["codec_type"] == "video")
    a = next((x for x in j["streams"] if x["codec_type"] == "audio"), None)
    if (v["width"], v["height"]) != (1080, 1920):
        bad.append(f"размер {v['width']}x{v['height']}")
    if v["avg_frame_rate"] != "30/1":
        bad.append(f"кадров/с {v['avg_frame_rate']}")
    if frames and int(v.get("nb_frames", 0)) != frames:
        bad.append(f"кадров {v.get('nb_frames')} вместо {frames}")
    dur = float(j["format"]["duration"])
    if abs(dur - expect) > 0.25:
        bad.append(f"длительность {dur:.2f} вместо {expect:.2f}")
    if not a or int(a["sample_rate"]) not in (44100, 48000):
        bad.append("звук")
    tags = {k.lower(): str(x) for k, x in j["format"].get("tags", {}).items()}
    extra = {k: x for k, x in tags.items() if k not in ("major_brand", "minor_version", "compatible_brands")}
    if extra:
        bad.append(f"метаданные {extra}")
    # одна распаковка на всё: на видеокарте сразу в маленький размер (в память идут кадры 160×284, а не 1080×1920) + громкость
    dec, vf = (["-c:v", "h264_cuvid", "-resize", "160x284"], "blackdetect=d=0.05:pix_th=0.06") if not REMOTE else \
        ([], "scale=160:284,blackdetect=d=0.05:pix_th=0.06")
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", *dec, "-i", str(path), "-map", "0:v", "-vf", vf, "-map", "0:a", "-af", "ebur128",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        bad.append("не открывается")
    r = r.stderr
    i = [ln for ln in r.splitlines() if ln.strip().startswith("I:")]
    lufs = float(i[-1].split()[1]) if i else -99
    if not -17.2 <= lufs <= -11.8:
        bad.append(f"громкость {lufs}")
    if "black_start" in r:
        bad.append("чёрные кадры")
    nf = [ln for ln in r.splitlines() if "frame=" in ln]
    print(f"  {path.name}: {dur:.2f} с, {lufs} LUFS, {path.stat().st_size / 1e6:.1f} МБ" + (" — ПРОБЛЕМЫ: " + "; ".join(bad) if bad else " — ок"), flush=True)
    return bad


REMOTE = os.environ.get("FARM_REMOTE") == "1" or str(ROOT).startswith("\\\\")
LOCAL = Path(os.environ.get("FARM_LOCAL_WORK") or WORK)
# Кадры K0…K1-1 зависят от вопроса (телефон: набор вопроса и ответ) — их собираем в каждом ролике. Начало (0…K0-1) и конец (K1…)
# у роликов одного вида (макет + цвет) одинаковые до пикселя: собираются и кодируются один раз, дальше подклеиваются без перекодирования.
K0, K1 = 446, 836
NOUT = 908                                                          # кадров в готовом ролике (34,83 с рекламы на ×1,15, 30 к/с)


def bake(look: str, wall: str) -> tuple[Path, Path]:
    import socket
    import torch
    import y2700_eng as E
    d = LOCAL / "bake" / ((os.environ.get("FARM_HOST") or socket.gethostname()) + ("_qsv2" if REMOTE else ""))   # свой кодировщик — свои куски
    d.mkdir(parents=True, exist_ok=True)
    pre, post = d / f"{look}_{wall}_0_{K0}.h264", d / f"{look}_{wall}_{K1}_end.h264"
    if pre.exists() and post.exists():
        return pre, post
    lk = make(look, wall, 0, 0)
    try:
        with torch.no_grad():
            for dst, f0, f1 in ((pre, 0, K0), (post, K1, lk.cx.n)):
                if not dst.exists():
                    tmp = dst.with_name(f"{dst.stem}.{os.getpid()}.tmp")
                    E.frames_to(lk, f0, f1, tmp)
                    os.replace(tmp, dst)                       # две копии собрали одно и то же — файл просто заменится таким же
    finally:
        lk.cx.close()
    return pre, post


def render_one(look: str, wall: str, q: int, out: Path, seed: int = 0, stage: str = "сборка", cat: bool = False, check: bool = True,
               defer: bool = False):
    import torch
    import y2700_eng as E
    t0 = time.time()
    pp = bake(look, wall) if cat else None
    t1 = time.time()
    lk = make(look, wall, q, seed)
    t2 = time.time()
    n = lk.cx.n
    try:
        with torch.no_grad():
            if cat:
                dur = E.render_cat(lk, out, LOCAL / "tmp", pp[0], pp[1], K0, K1, defer=defer)
                dur, fin = dur if defer else (dur, None)
            else:
                dur = E.render(lk, out, LOCAL / "tmp", prog=lambda f, n: None)
    finally:
        lk.cx.close()
    t3 = time.time()
    if not check:                                                   # проверку файла делает поток рядом: сборка следующего ролика не ждёт
        print(f"{out.name}: {t3 - t0:.1f} с (заготовка {t1 - t0:.1f} · подготовка {t2 - t1:.1f} · кадры и звук {t3 - t2:.1f}) · "
              f"{lk.cx.a['q'][:40]}", flush=True)
        return (dur, n, fin) if defer else (dur, n)
    bad = qa(out, dur, n)
    print(f"{out.name}: {time.time() - t0:.1f} с (заготовка {t1 - t0:.1f} · подготовка {t2 - t1:.1f} · кадры и звук {t3 - t2:.1f} · проверка "
          f"{time.time() - t3:.1f}) · {lk.cx.a['q'][:40]}", flush=True)
    return bad


TESTS = [("studio", "red", 5), ("studio", "yellow", 212), ("spot", "violet", 40), ("spot", "red", 80), ("poster", "sky", 120), ("poster", "red", 301),
         ("pop", "yellow", 150), ("pop", "mint", 260)]


def cmd_test(a: list[str]) -> None:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    only = set(a)
    bad = {}
    for n, (look, wall, q) in enumerate(TESTS, 1):
        if only and str(n) not in only:
            continue
        progress("тесты", n - 1, len(TESTS))
        f = out / f"t{n}_{look}_{wall}.mp4"
        b = render_one(look, wall, q, f, seed=n)
        if b:
            bad[f.name] = b
    progress("тесты", len(TESTS), len(TESTS))
    print("ПРОБЛЕМЫ:" if bad else "все тесты без проблем", bad or "")


BLOOKS = ["studio", "spot", "poster", "pop"]


def plan(total: int, looks: list[str]) -> list[dict]:
    """Весь набор заранее: соседние ролики — разный макет и разный цвет (4 × 7 = 28 видов по кругу), вопросы вперемешку,
    пара «вид + вопрос» не повторяется (28 и 442 → круг 6188 роликов); сид — своя музыка и место в ней."""
    import random
    import y2700_looks as L
    walls = list(L.WALLS)
    qs = list(range(len(answers())))
    random.Random(2700).shuffle(qs)
    return [dict(n=i + 1, look=looks[i % len(looks)], wall=walls[i % len(walls)], q=qs[i % len(qs)], seed=27000 + i) for i in range(total)]


def cmd_batch(a: list[str]) -> None:
    """batch <папка в output> <с какого номера плана, от 0> <сколько> [макеты через запятую] — можно несколько копий и машин сразу."""
    import shutil
    from concurrent.futures import ThreadPoolExecutor
    import torch
    from core.farm_node import Claims
    name, first, count = a[0], int(a[1]), int(a[2])
    looks = a[3].split(",") if len(a) > 3 else BLOOKS
    try:                                                            # сборка не уступает процессор фоновым задачам ПК (сайт, превью)
        import psutil
        psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
        if sys.platform == "win32":                                 # и у её ffmpeg/ffprobe: при занятом процессоре проверка ролика шла 12–16 с вместо 2 с
            import subprocess
            orig = subprocess.Popen.__init__

            def init(self, *a2, **k2):
                k2["creationflags"] = k2.get("creationflags", 0) | 0x8000
                orig(self, *a2, **k2)

            if not getattr(subprocess.Popen, "_y2700", False):
                subprocess.Popen.__init__, subprocess.Popen._y2700 = init, True
    except Exception:                                               # noqa: BLE001
        pass
    # Несколько роликов сразу — потоками одной копии: общий контекст видеокарты и общие готовые вырезы Егора (2 копии = 3,5 ГБ, 2 потока ≈ 2,4 ГБ)
    nthr = int(os.environ.get("Y2700_THREADS", "2")) if torch.cuda.is_available() else 1
    if torch.cuda.is_available():                                   # потолок видеопамяти копии: при переполнении — ошибка ролика, а не синий экран
        torch.cuda.set_per_process_memory_fraction(float(os.environ.get("Y2700_VRAM_MB", str(1800 + 600 * nthr))) / (torch.cuda.get_device_properties(0).total_memory / 2 ** 20))
    out = ROOT / "output" / name
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(name).name
    cl = Claims(WORK / "claims" / stem)
    tmpd = LOCAL / "tmp_batch"
    tmpd.mkdir(parents=True, exist_ok=True)
    jobs = plan(first + count, looks)[first:]
    ready = lambda: sum(1 for _ in out.glob("*.mp4"))
    t0, made, pool, pend = time.time(), [0], ThreadPoolExecutor(3), []

    def finish(tmp: Path, dest: Path, key: str, dur: float, n: int, fin=None) -> None:
        try:
            if fin:
                fin()                                               # склейка кусков + упаковка со звуком
            bad = qa(tmp, dur, n)
        except Exception as e:                                      # noqa: BLE001  (недописанный файл остановленной копии и т. п.)
            bad = [f"проверка не прошла: {e}"]
        if bad:
            print(f"БРАК {dest.name}: {bad}", flush=True)
            tmp.unlink(missing_ok=True)
            cl.drop(key)
            return
        shutil.move(str(tmp), str(dest))
        cl.done(key)
        made[0] += 1

    import threading
    lock = threading.Lock()

    def worker(it) -> None:
        while True:
            with lock:
                nxt = next(it, None)
            if nxt is None:
                return
            k, j = nxt
            key = f"{k:04d}"
            dest = out / f"{stem}_{key}.mp4"
            if dest.exists() or not cl.take(key):
                continue
            progress("сборка", ready(), count)
            tmp, r = tmpd / dest.name, None
            if tmp.exists() and tmp.stat().st_size > 3e6 and time.time() - tmp.stat().st_mtime > 30:
                pend.append(pool.submit(finish, tmp, dest, key, NOUT / 30, NOUT))    # остался от остановленной копии: проверить и принять
                continue
            for _ in range(2):
                try:
                    r = render_one(j["look"], j["wall"], j["q"], tmp, seed=j["seed"], cat=True, check=False, defer=True)
                    break
                except Exception as e:                               # noqa: BLE001
                    print(f"ошибка {dest.name}: {e}", flush=True)
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
            if r is None:
                tmp.unlink(missing_ok=True)
                cl.drop(key)
                continue
            pend.append(pool.submit(finish, tmp, dest, key, r[0], r[1], r[2]))

    for rnd in range(2):                                            # второй круг — то, что не прошло проверку или освободилось
        it = iter(list(enumerate(jobs, 1)))
        ths = [threading.Thread(target=worker, args=(it,)) for _ in range(nthr)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        for f in list(pend):
            f.result()
        pend.clear()
    progress("готово", ready(), count)
    print(f"копия готова: {made[0]} роликов за {time.time() - t0:.0f} с; в папке {ready()} из {count}", flush=True)


def main() -> None:
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    if a[0] == "chain":                                             # chain <папка> <с какого> <сколько> [<папка> <с какого> <сколько> …] — папки подряд
        for i in range(1, len(a) - 2, 3):
            cmd_batch(a[i:i + 3])
        return
    {"still": cmd_still, "test": cmd_test, "batch": cmd_batch}[a[0]](a[1:])


if __name__ == "__main__":
    main()
