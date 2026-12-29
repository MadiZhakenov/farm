"""Ночь 28→29.12: POST-2637 «Яндекс 1» (3000 + 2000 + 500, «разбивать по микро папкам» → папки по 100) и
POST-2636 «Яндекс 2» (2000 + 2000 + 50 IG). Обёртки A / C / F (как у клиента после «упростим»), новый звук и быстрый
путь — yandex_fast.py. 2637 — реклама ES YA (комик), ×1.15 как в 2587/2601; 2636 — 9 реклам Поиска/Алисы, как 2607.

  python build_yandex_night.py 2637 voc                голос ES YA без музыки для всех реклам (ПК, один раз)
  python build_yandex_night.py 2637 plan               output/_work/2637/jobs.json
  python build_yandex_night.py 2637 test 6             6 роликов в output/_work/2637/qa/
  python build_yandex_night.py 2637 worker pc --threads 8   (ноутбук: worker lt --threads 4 — через farm_jobs)
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import yandex_fast as Y  # noqa: E402
from core.farm_node import HOST, local_dir  # noqa: E402

PID = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("2637", "2636", "2675") else "2637"
WORK = ROOT / "output/_work" / PID
JOBS = WORK / "jobs.json"
CLAIM = WORK / "claims"
TMP = local_dir(WORK / "tmp")
LOG = WORK / "batch.log"
BASECACHE = WORK / "base_bad.json"
VOC = WORK / "voc"
SLIME = ROOT / "downloads/2417/slime_px"
SLIMES = [("mix_a.mp4", 0, 18), ("mix_b.mp4", 0, 18), ("ejHLysj6Mlw.mp4", 26, 36), ("mix_a.mp4", 9, 18),
          ("mix_b.mp4", 9, 18), ("gq1dACGWzV8.mp4", 0, 15)]
F_BG = [(20, 12, 32), (8, 22, 20), (28, 20, 8), (12, 12, 24), (26, 10, 20), (16, 16, 16)]
A_FACES = [("gA_6", 0.55, "f"), ("gA_4", 0.6, "f"), ("gB_1", 0.6, "m"), ("gB_2", 0.5, "m")]

if PID == "2637":
    SPEED = 1.15
    PARTS = [("3000", 3000), ("2000", 2000), ("500", 500)]
    MICRO = 100
    TITLE = "POST-2637 Яндекс 1 · обёртки реклам ES YA (комик) A / C / F, ×1.15, свой звук: голос + своя музыка · 3000 + 2000 + 500 (папки по 100)"
    import build_2601_yandex as B1
    CAP_F, CAP_M, F_TITLES = B1.CAP_F, B1.CAP_M, B1.F_TITLES
elif PID == "2675":
    # POST-2675 «Яндекс 2»: те же 9 реклам и обёртки, что 2636, но голос пересобран (Seed-VC, другие голоса) и
    # «разделить по папкам, на каждое видео 1к» → папка на каждую рекламу по 1000
    SPEED = 1.0
    import build_2607_yandex as B7
    PARTS = [(k, 1000) for k in B7.AD]
    MICRO = 0
    TITLE = "POST-2675 Яндекс 2 · 9 реклам Поиска / Алисы, новый голос (смена голоса) + своя музыка, обёртки A / C / F · 9 × 1000"
else:
    SPEED = 1.0
    PARTS = [("2000a", 2000), ("2000b", 2000), ("ig", 50)]
    MICRO = 0
    TITLE = "POST-2636 Яндекс 2 · обёртки реклам Поиска / Алисы AI A / C / F, свой звук: голос + своя музыка · 2000 + 2000 + 50 IG"
    import build_2607_yandex as B7
TOTAL = sum(n for _, n in PARTS)


def folder(part: str, k: int) -> str:
    """k — номер ролика в части (с 1)."""
    if PID == "2637":
        return f"2637_yandex_{part}_p{(k - 1) // MICRO + 1:02d}"
    if PID == "2675":
        return f"2675_yandex_{part}_1000"
    return {"2000a": "2636_yandex_2000_p1", "2000b": "2636_yandex_2000_p2", "ig": "2636_yandex_IG_50"}[part]


def fname(part: str, k: int) -> str:
    if PID == "2637":
        return f"2637_yandex_{part}_{k:04d}.mp4"
    if PID == "2675":
        return f"2675_yandex_{part}_{k:04d}.mp4"
    return {"2000a": f"2636_yandex_2000_p1_{k:04d}.mp4", "2000b": f"2636_yandex_2000_p2_{k:04d}.mp4",
            "ig": f"2636_yandex_IG_50_{k:04d}.mp4"}[part]


def out_dirs() -> list[Path]:
    seen = []
    for part, n in PARTS:
        for k in range(1, n + 1):
            d = ROOT / "output" / folder(part, k)
            if d not in seen:
                seen.append(d)
    return seen


def log(s: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} [{HOST}:{os.getpid()}] {s}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------------- реклама и голос ----------------
def ads() -> list[str]:
    if PID == "2637":
        a = sorted((ROOT / "output/_work/2550/ads500").glob("*.mp4")) + sorted((ROOT / "output/_work/2452/base").glob("*.mp4"))
        a = [p for p in a if "_bigsubs_" not in p.name]                     # в bigsubs текст выходил за кадр (2550)
    else:
        a = [ROOT / "output/_work/2561/ads" / f"{n}.mp4" for n in B7.AD]
    return [str(p.relative_to(ROOT)) for p in a]


def voc_path(ad: str) -> Path:
    p = Path(ad)
    if PID == "2636":
        return ROOT / "output/_work/2607/clean" / f"{p.stem}.voc2.wav"
    if PID == "2675":                                  # Y2675_VOC=voc_tts — озвучка по тексту (способ 2)
        return WORK / os.environ.get("Y2675_VOC", "voc") / f"{p.stem}.wav"
    return VOC / f"{p.parent.name}__{p.stem}.flac"


def _esya_spec(ad: str) -> dict:
    p = Path(ad)
    if p.parent.name == "ads500":
        src = ROOT / "output/_work/es_ya/batch/jobs.json"
    else:
        src = ROOT / "output/_work/2452/base_jobs.json"
    js = {Path(j["out"]).name: j for j in json.loads(src.read_text(encoding="utf-8"))}
    return js[p.name]


def make_voc(ad: str) -> str:
    """Голос + звуки рекламы ES YA (свуш/тап/клик) без музыки — та же сборка звука, что и в самой рекламе (лаг 0, 0,98)."""
    out = voc_path(ad)
    if out.exists():
        return "есть"
    os.chdir(ROOT)
    import es_ya_core as core
    import es_ya_v3 as V
    import es_ya_cache
    from es_ya_kit import FPS
    import soundfile as sf
    j = _esya_spec(ad)
    a = V.load(j["sel"])
    st = es_ya_cache.states(a)
    R = V.make_recipe(j["concept"], a, j["var"])
    P = core.Plan(typing_s=len(st["plan"]) / FPS, **(R.plan_kw() if hasattr(R, "plan_kw") else {}))
    pre_s, post_s = R.pre_s(P), R.post_s(P)
    P.off = pre_s
    wav = out.with_suffix(f".{os.getpid()}.wav")
    core.build_audio(P, st, None, wav, extra=R.extra_sfx(P), seed=j["var"], off=pre_s, tail=post_s, music_db=-99)
    x, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    tmp = out.with_suffix(f".{os.getpid()}.flac")
    sf.write(str(tmp), x, sr, subtype="PCM_16")
    os.replace(tmp, out)
    wav.unlink(missing_ok=True)
    return "ok"


def voc_all() -> None:
    from concurrent.futures import ProcessPoolExecutor
    VOC.mkdir(parents=True, exist_ok=True)
    a = ads()
    t0 = time.time()
    with ProcessPoolExecutor(10) as ex:
        rs = list(ex.map(make_voc, a, chunksize=4))
    print(len(a), "реклам:", {r: rs.count(r) for r in set(rs)}, f"{time.time() - t0:.0f} с")


# ---------------- план ----------------
def plan(seed: int = int(PID)) -> None:
    from collections import Counter
    rnd = random.Random(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    pool = ads()
    tracks = sorted(p.name for p in Y.MUSIC.glob("om_*.wav"))
    assert len(tracks) >= 20, "нет своей музыки (own_music.py make 40)"
    fmts = ["A", "C", "F"]
    jobs = []
    cnt, tr_use = Counter(), Counter()
    ad_seq = []
    while len(ad_seq) < TOTAL:                       # каждая реклама поровну, в разных форматах по кругу
        b = pool[:]
        rnd.shuffle(b)
        ad_seq += b
    fmt_of = {}
    i = 0
    for part, n in PARTS:
        for k in range(1, n + 1):
            ad = ad_seq[i] if PID != "2675" else f"output/_work/2561/ads/{part}.mp4"
            seen = fmt_of.setdefault(ad, [])
            opts = [f for f in fmts if f not in seen[-2:]] or fmts
            fmt = min(opts, key=lambda f: (cnt[f], rnd.random()))
            seen.append(fmt)
            c = cnt[fmt]
            cnt[fmt] += 1
            tr = min(tracks, key=lambda x: (tr_use[x], rnd.random()))
            tr_use[tr] += 1
            j = {"i": i, "part": part, "k": k, "dir": folder(part, k), "name": fname(part, k), "fmt": fmt, "ad": ad,
                 "track": tr, "ss": round(rnd.uniform(6, 40), 2), "mirror": rnd.random() < 0.5}
            if PID == "2637":
                topic = None
            else:
                topic = B7.AD[Path(ad).stem]["topic"]
            if fmt == "A":
                face, fs, g = A_FACES[c % len(A_FACES)]
                if PID == "2637":
                    caps = CAP_F if g == "f" else CAP_M
                else:
                    caps = B7.CAP[topic][0 if g == "f" else 1] + (B7.GEN_CAP_F if g == "f" else B7.GEN_CAP_M)
                j.update(face=face, fs=round(fs + rnd.uniform(-0.1, 0.12), 2), cap=caps[(c // len(A_FACES) + c) % len(caps)])
            elif fmt == "C":
                sn, s0, s1 = SLIMES[(c + 2) % len(SLIMES)]
                j.update(slime=str((SLIME / sn).relative_to(ROOT)), slime_t0=round(rnd.uniform(s0, s1), 1),
                         crop_y=rnd.choice([480, 540, 600, 660]))
            else:
                ts = F_TITLES if PID == "2637" else B7.F_TITLES[topic] + B7.F_GEN
                j.update(title=ts[c % len(ts)], bg=list(F_BG[(c // len(ts) + c) % len(F_BG)]))
            jobs.append(j)
            i += 1
    JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    print(PID, "заданий", len(jobs), dict(cnt), "реклам", len(pool), "папок", len(out_dirs()), "треков", len(tr_use))


# ---------------- сборка одного ----------------
def base_bad(ad: str) -> tuple[int, int]:
    """(плохих кадров в рекламе по bad_frames, самая длинная серия одинаковых кадров) — кэш на диске."""
    try:
        cache = json.loads(BASECACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    if isinstance(cache.get(ad), list):
        return tuple(cache[ad])
    th = Y.thumbs(ROOT / ad)
    v = [len(Y.G.bad_frames_arr(th)), Y.runs(th)[0]]
    try:
        c2 = json.loads(BASECACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        c2 = {}
    c2[ad] = v
    tmp = BASECACHE.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(c2), encoding="utf-8")
        os.replace(tmp, BASECACHE)
    except OSError:
        tmp.unlink(missing_ok=True)
    return tuple(v)


def audio(j: dict, wav: Path) -> None:
    ad = ROOT / j["ad"]
    D = Y.dur(ad)
    if PID == "2637" and not voc_path(j["ad"]).exists():
        make_voc(j["ad"])
    v = Y.read_wav(voc_path(j["ad"]))
    fd = 1.6 if j["fmt"] == "A" else 0.0
    n = int(round((fd + D) * Y.SR))
    buf = np.zeros((n, 2), np.float32)
    Y.place(buf, v[: int(D * Y.SR)], fd)
    if j["fmt"] == "A":
        Y.place(buf, Y.whoosh(), fd - 0.25)
    buf = Y.atempo(buf, SPEED)
    mix = Y.mix_voice_music(buf, Y.MUSIC / j["track"], j["ss"])
    Y.write_wav(mix, wav)


def one(j: dict, dest: Path) -> bool:
    t0 = time.time()
    wav = TMP / f"{j['i']:05d}.wav"
    tmp = TMP / f"{j['i']:05d}.mp4"
    audio(j, wav)
    ad = ROOT / j["ad"]
    if j["fmt"] == "A":
        want, th = Y.render_A(ad, tmp, wav, j["face"], j["fs"], j["cap"], j["mirror"], SPEED)
    elif j["fmt"] == "C":
        sl = ROOT / j["slime"]
        if Y.dur(sl) < Y.dur(ad) / SPEED + 1.6:          # слайм короче рекламы (y4 60 с) → самый длинный слайм (75 с)
            sl = SLIME / "ejHLysj6Mlw.mp4"
        want, th = Y.render_C(ad, tmp, wav, sl, j["slime_t0"], j["crop_y"], j["mirror"], SPEED)
    else:
        want, th = Y.render_F(ad, tmp, wav, j["title"], tuple(j["bg"]), SPEED)
    wav.unlink(missing_ok=True)
    src = Y.src_marks(ad) if SPEED == 1 else None       # 2636: своё рекламы (повторы, чёрный конец) — не брак сборки
    face = (Y.src_marks(Y.GEN / f"{j['face']}.mp4")[0], int(round(j["fs"] * Y.FPS))) if src and j["fmt"] == "A" else None
    err = Y.check(tmp, want, th, lambda: base_bad(j["ad"]), SPEED, src=src, lead=48 if j["fmt"] == "A" else 0, face=face)
    if err:
        log(f"{j['name']} {j['fmt']} БРАК: {err} ({j['ad']})")
        tmp.unlink(missing_ok=True)
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(tmp, dest)
    except OSError:                                  # ноутбук: свой диск → общая папка
        import shutil
        part = dest.with_name(dest.stem + ".part")
        shutil.copyfile(tmp, part)
        os.replace(part, dest)
        tmp.unlink(missing_ok=True)
    log(f"{j['name']} {j['fmt']} ok {time.time() - t0:.0f} с")
    return True


def prog(stage: str) -> None:
    pf = ROOT / "output/_work/_qa_progress" / f"{HOST}-{os.getpid()}.json"
    pf.parent.mkdir(parents=True, exist_ok=True)
    done = sum(len(list(d.glob("*.mp4"))) for d in out_dirs() if d.exists())
    pf.write_text(json.dumps(dict(stage=stage, done=done, total=TOTAL), ensure_ascii=False), encoding="utf-8")


def worker(wid: str, nth: int, reverse: bool = False, ncpu: int = 0) -> int:
    """nth потоков; последние ncpu из них кодируют процессором (libx264), остальные — NVENC/Quick Sync."""
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    if reverse:
        jobs = jobs[::-1]
    TMP.mkdir(parents=True, exist_ok=True)
    CLAIM.mkdir(parents=True, exist_ok=True)
    lk = threading.Lock()
    rest = list(jobs)
    stop = WORK / "STOP"

    def take():
        with lk:
            while rest:
                j = rest.pop(0)
                if (ROOT / "output" / j["dir"] / j["name"]).exists():
                    continue
                try:
                    fd = os.open(CLAIM / f"{j['i']:05d}.claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, HOST.encode())
                    os.close(fd)
                except FileExistsError:
                    continue
                return j
        return None

    def loop(t: int):
        Y.use_cpu_encoder(t >= nth - ncpu)
        while not stop.exists() and (j := take()) is not None:
            dest = ROOT / "output" / j["dir"] / j["name"]
            ok = False
            for attempt in range(2):
                try:
                    if one(j, dest):
                        ok = True
                        break
                except Exception as e:  # noqa: BLE001
                    log(f"{j['name']} {j['fmt']} ОШИБКА: {str(e)[-400:]}\n{traceback.format_exc()[-500:]}")
            if not ok:
                (CLAIM / f"{j['i']:05d}.claim").unlink(missing_ok=True)
            if t == 0:
                prog(f"{PID} Яндекс: собираю ({HOST})")

    ths = [threading.Thread(target=loop, args=(t,), daemon=True) for t in range(nth)]
    for th in ths:
        th.start()
        time.sleep(0.7)
    for th in ths:
        th.join()
    prog(f"{PID} Яндекс: воркер {HOST} закончил")
    return 0


def test(n: int) -> None:
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    pick = []
    if PID == "2675":                                  # по ролику на каждую рекламу, обёртки по кругу
        for i, (part, _) in enumerate(PARTS):
            f = "ACF"[i % 3]
            pick.append(next(j for j in jobs if j["part"] == part and j["fmt"] == f))
    for f in ("A", "C", "F"):
        if PID == "2675":
            break
        pick += [j for j in jobs if j["fmt"] == f][:max(1, n // 3)]
    qa = WORK / os.environ.get("Y2675_QA", "qa")
    qa.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    with ThreadPoolExecutor(len(pick)) as ex:
        rs = list(ex.map(lambda j: one(j, qa / j["name"]), pick))
    print("тест:", rs, f"{time.time() - t0:.0f} с")


if __name__ == "__main__":
    a = sys.argv[2:]
    if a[0] == "voc":
        voc_all()
    elif a[0] == "plan":
        plan()
    elif a[0] == "test":
        test(int(a[1]) if len(a) > 1 else 6)
    elif a[0] == "worker":
        nth = int(a[a.index("--threads") + 1]) if "--threads" in a else 8
        ncpu = int(a[a.index("--cpu") + 1]) if "--cpu" in a else 0
        sys.exit(worker(a[1], nth, "--reverse" in a, ncpu))
