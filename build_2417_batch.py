"""POST-2417: 1000 обёрток над готовыми роликами ES YA (Яндекс, Егор Свирский) — 7 форматов, п1 700 + п2 300.

  python build_2417_batch.py plan            → output/_work/2417/batch/jobs.json (кто, какая реклама, какой формат)
  python build_2417_batch.py run --procs 4   → воркеры берут задания по заявкам; каждое: сборка → музыка →
                                               проверка кадров/звука → папка output/2417_yandex_p{1,2}_{700,300}
Форматы (тесты одобрены 17.12): A реакция → реклама, BC креатор без фона снизу справа, C слайм сверху, D1/D2 креатор
сверху/снизу, F своё оформление, I отсчёт со слаймом. E — отказались. Музыка без Content ID с первой секунды во всех.
"""
import json
import os
import random
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "output/_work/2417/batch"
JOBS = WORK / "jobs.json"
CLAIM = WORK / "claims"
CLAIM_A = WORK / "claims_a"          # A без перекодирования (ноутбук): в CLAIM у этих строк заявка «acopy»
from core.farm_node import HOST, local_dir  # noqa: E402
TMP = local_dir(WORK / "tmp")
LOG = WORK / "batch.log"
BASECACHE = WORK / "base_bad_cuvid.json"
OUTS = {"p1": ROOT / "output/2417_yandex_p1_700", "p2": ROOT / "output/2417_yandex_p2_300"}
PARTS = [("p1", 700), ("p2", 300)]
BASES = [ROOT / "output/es_ya_yandex_200", ROOT / "output/es_ya_yandex_500"]
GEN = ROOT / "downloads/2417_gen/proxy"
SLIME = ROOT / "downloads/2417/slime_px"
FMTS = ["A", "BC", "C", "D1", "D2", "F", "I"]
TRACKS = ["funk_503900", "funk_527077", "funk_614901", "hiphop90s_617537", "hiphop_525029", "house_538759", "house_614889",
          "house_618587", "lofi_568156", "lofi_568164", "lofi_573883", "phonk_633169", "trap_512482", "trap_591318",
          "trap_623043"]
CAP_F = [["Вы видели эту рекламу?", "Я вообще не ожидала", "такого"], ["Когда случайно увидела", "рекламу Яндекса"],
         ["Не думала, что ИИ", "так умеет"], ["Подруга скинула", "эту рекламу"], ["Смотрите до конца"],
         ["Кто ещё не видел", "эту рекламу?"]]
CAP_M = [["Вы видели эту рекламу?", "Я вообще не ожидал", "такого"], ["Когда случайно увидел", "рекламу Яндекса"],
         ["Не думал, что ИИ", "так умеет"], ["Друг скинул", "эту рекламу"], ["Смотрите до конца"],
         ["Кто ещё не видел", "эту рекламу?"]]
A_FACES = [("gA_6", 0.55, "f"), ("gA_4", 0.6, "f"), ("gB_1", 0.6, "m"), ("gB_2", 0.5, "m")]
F_TITLES = [["Курс по работе с ИИ", "от Яндекс Поиска"], ["Поиск с Алисой AI", "отвечает сразу"],
            ["ИИ — это проще,", "чем кажется"], ["Как спросить ИИ", "в Яндекс Поиске"],
            ["Быстрый ответ ИИ", "прямо в Поиске"], ["Урок от Егора Свирского:", "ИИ в Поиске"]]
F_BG = [(14, 14, 14), (18, 16, 26), (10, 18, 28), (24, 14, 14)]
os.environ.setdefault("GF_HWDEC", "1")
NV = __import__("shutil").which("nvidia-smi") is not None and os.environ.get("W2417_FFMPEG") != "1"   # ноутбук — путь ffmpeg


def log(s: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} [{HOST}:{os.getpid()}] {s}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def music_starts() -> dict[str, list[int]]:
    """Для каждого трека — секунды, с которых следующие 40 с почти все громкие (музыка слышна с первого кадра)."""
    out = {}
    for tr in TRACKS:
        f = sorted((ROOT / "downloads/yt_music_fix_1119/noCID").glob(f"{tr}*.mp3"))[0]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                             capture_output=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        db = np.array([20 * np.log10(np.sqrt((x[a * 8000:(a + 1) * 8000] ** 2).mean()) + 1e-9) for a in range(len(x) // 8000)])
        loud = db > -19
        ok = [s for s in range(0, max(1, len(db) - 40)) if loud[s:s + 3].all() and loud[s:s + 40].mean() > 0.85]
        out[tr] = ok or [int(np.argmax(loud))]
    return out


def plan(seed: int = 2417) -> None:
    rnd = random.Random(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    pool = [p for d in BASES for p in sorted(d.glob("es_ya_*.mp4")) if "_bigsubs_" not in p.name]   # старые титры обрезаны
    rnd.shuffle(pool)
    ms = music_starts()
    slimes = sorted(SLIME.glob("*.mp4"))
    n = sum(c for _, c in PARTS)
    fmts = (FMTS * (n // len(FMTS) + 1))[:n]
    rnd.shuffle(fmts)
    used: set = set()
    cur = 0
    jobs = []
    i = 0
    for part, cnt in PARTS:
        for k in range(cnt):
            fmt = fmts[i]
            for _ in range(len(pool)):                                 # реклама, ещё не взятая этим форматом
                ad = pool[cur % len(pool)]
                cur += 1
                if (ad.name, fmt) not in used:
                    break
            used.add((ad.name, fmt))
            tr = rnd.choice(TRACKS)
            j = {"i": i, "part": part, "name": f"2417_yandex_{part}_{k + 1:04d}.mp4", "fmt": fmt, "ad": str(ad.relative_to(ROOT)),
                 "track": tr, "ss": rnd.choice(ms[tr]), "mirror": rnd.random() < 0.5}
            if fmt == "A":
                face, fs, g = rnd.choice(A_FACES)
                j.update(face=face, fs=round(fs + rnd.uniform(-0.1, 0.12), 2), cap=rnd.choice(CAP_F if g == "f" else CAP_M))
            elif fmt in ("BC", "D1", "D2"):
                j["person"] = rnd.choice(["gA", "gB"])
            elif fmt in ("C", "I"):
                j.update(slime=str(rnd.choice(slimes).relative_to(ROOT)), slime_t0=round(rnd.uniform(1, 25), 1),
                         crop_y=rnd.choice([520, 560, 580, 620]))
            elif fmt == "F":
                j.update(title=rnd.choice(F_TITLES), bg=rnd.choice(F_BG))
            jobs.append(j)
            i += 1
    JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    from collections import Counter
    print("заданий", len(jobs), dict(Counter(j["fmt"] for j in jobs)), "реклам в пуле", len(pool),
          "разных реклам взято", len({j["ad"] for j in jobs}))


# ---------- сборка одного ----------
_LIB = None


def lib():
    global _LIB
    if _LIB is None:
        import wrap_2417 as Wr
        Wr.PEOPLE.update({"gA": ["gA_4", "gA_5", "gA_6"], "gB": ["gB_1", "gB_2", "gB_3"]})
        Wr.HEAD_SKIP.update({k: 6 for k in ["gA_4", "gA_5", "gA_6", "gB_1", "gB_2", "gB_3"]})
        _LIB = Wr.library()
    return _LIB


def fmt_A(ad: Path, dest: Path, face: str, fs: float, cap: list[str], flip: bool, fd: float = 1.6) -> None:
    """Как build_2417.fmt_A (одобрен), лицо — сгенерированная реакция, можно зеркально."""
    import build_2417 as M
    t = M.text_layer(cap, M.font("bold", 64), 318, name=f"A_{dest.stem}")
    D = M.dur(ad)
    hf = ",hflip" if flip else ""
    fg = (f"[0:v]trim=0:{fd},setpts=PTS-STARTPTS,fps={M.FPS},scale={M.W}:{M.H}{hf},format=yuv420p[f];"
          f"[2:v]format=rgba,trim=0:{fd},setpts=PTS-STARTPTS[tt];[f][tt]overlay=0:0:format=auto,setsar=1[fa];"
          f"[1:v]fps={M.FPS},setpts=PTS-STARTPTS,format=yuv420p,setsar=1[ad];[fa][ad]concat=n=2:v=1:a=0[v];"
          f"anullsrc=r=48000:cl=stereo,atrim=0:{fd}[sil];[1:a]aresample=48000,asetpts=PTS-STARTPTS[aa];"
          f"[sil][aa]concat=n=2:v=0:a=1[a0];[3:a]adelay={int((fd - 0.25) * 1000)}|{int((fd - 0.25) * 1000)},volume=-6dB[wh];"
          f"[a0][wh]amix=inputs=2:normalize=0:duration=first[a]")
    M.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{fs:.2f}", "-t", f"{fd + 0.3:.2f}", "-i", str(GEN / f"{face}.mp4"),
           "-hwaccel", "cuda", "-i", str(ad), "-loop", "1", "-framerate", str(M.FPS), "-i", str(t),
           "-i", str(M.whoosh_wav()), "-filter_complex", fg, "-map", "[v]", "-map", "[a]", *M.enc_out(dest, fd + D)], dest)
    t.unlink(missing_ok=True)


def fmt_A_copy(ad: Path, dest: Path, face: str, fs: float, cap: list[str], flip: bool, fd: float = 1.6) -> None:
    """A без перекодирования рекламы: кодируются только 1,6 с реакции (libx264, Main 4.0 без B-кадров — как реклама),
    дальше видео рекламы приклеивается как есть (Annex B, у рекламы свои SPS/PPS перед первым IDR). Видеокарта не нужна."""
    import shutil
    import build_2417 as M
    from core import gpu_ffmpeg as G
    wd = TMP / f"a_{dest.stem}"
    wd.mkdir(parents=True, exist_ok=True)
    t = M.text_layer(cap, M.font("bold", 64), 318, name=f"A_{dest.stem}")
    D = M.dur(ad)
    n = int(round(fd * M.FPS))
    hf = ",hflip" if flip else ""
    intro, adh, allh = wd / "intro.h264", wd / "ad.h264", wd / "all.h264"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{fs:.2f}", "-t", f"{fd + 0.3:.2f}", "-i", str(GEN / f"{face}.mp4"),
                    "-loop", "1", "-framerate", str(M.FPS), "-i", str(t), "-filter_complex",
                    f"[0:v]fps={M.FPS},scale={M.W}:{M.H}{hf},format=yuv420p[f];[1:v]format=rgba[tt];"
                    f"[f][tt]overlay=0:0:format=auto,format=yuv420p[v]", "-map", "[v]", "-frames:v", str(n),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-profile:v", "main", "-level", "4.0", "-bf", "0",
                    "-refs", "3", "-x264-params", "keyint=600:min-keyint=600:scenecut=0", "-pix_fmt", "yuv420p",
                    "-f", "h264", str(intro)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ad), "-map", "0:v", "-c", "copy", "-bsf:v", "h264_mp4toannexb",
                    "-f", "h264", str(adh)], check=True)
    with open(allh, "wb") as o:
        for part in (intro, adh):
            with open(part, "rb") as i_:
                shutil.copyfileobj(i_, o, 8 << 20)
    dl = int(fd * 1000)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(M.FPS), "-i", str(allh), "-i", str(ad), "-i", str(M.whoosh_wav()),
                    "-filter_complex", f"[1:a]aresample=48000,adelay={dl}|{dl}[aa];[2:a]aresample=48000,adelay={dl - 250}|{dl - 250},"
                                       f"volume=-6dB[wh];[aa][wh]amix=inputs=2:normalize=0:duration=first[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", *G.CLEAN,
                    "-t", f"{D + fd:.3f}", str(dest)], check=True)
    t.unlink(missing_ok=True)
    shutil.rmtree(wd, ignore_errors=True)


def build(j: dict, raw: Path) -> float:
    """Собрать ролик без музыки в raw; вернуть ожидаемую длительность."""
    import build_2417 as M
    ad = ROOT / j["ad"]
    D = M.dur(ad)
    f = j["fmt"]
    if NV:                                              # ПК: все форматы на видеокарте (torch), без фильтров процессора
        import wrap_2417 as Wr
        opts = {"A": dict(face=j.get("face"), fs=j.get("fs"), cap=j.get("cap")),
                "C": dict(slime_y=j.get("crop_y")), "F": dict(title=j.get("title"), bg=j.get("bg"))}.get(f, {})
        other = ROOT / j["slime"] if f in ("C", "I") else None
        R = Wr if os.environ.get("W2417_OLD") == "1" else __import__("wrap_2417b")   # пачки по 8 кадров, fp16
        R.render(f, ad, raw, j.get("person"), lib() if f in ("BC", "D1", "D2") else {}, mirror=j["mirror"], other=other,
                 other_t0=j.get("slime_t0", 0.0), log=lambda s: None, opts=opts)
        return D + (1.6 if f == "A" else 0.0)
    if f == "A":
        fmt_A_copy(ad, raw, j["face"], j["fs"], j["cap"], j["mirror"])
        return D + 1.6
    if f == "C":
        M.split_layout(ad, raw, ["-ss", str(j["slime_t0"]), "-t", "60", "-i", str(ROOT / j["slime"])],
                       f"crop={M.W}:760:0:{j['crop_y']}" + (",hflip" if j["mirror"] else ""), ad_top=False)
        return D
    if f == "F":
        M.fmt_F(ad, raw, j["title"], tuple(j["bg"]))
        return D
    other = ROOT / j["slime"] if f == "I" else None
    Wr.render(f, ad, raw, j.get("person"), lib(), mirror=j["mirror"], other=other, other_t0=j.get("slime_t0", 0.0),
              log=lambda s: None)
    return D


def frames_bad(p: Path, thumbs=None) -> int:
    from core import gpu_ffmpeg as G
    if thumbs is not None:                            # кадры, отданные в кодировщик (сняты при сборке)
        return len(G.bad_frames_arr(thumbs))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", "54x96", "-i", str(p), "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if not raw:
        return len(G.bad_frames(p))
    return len(G.bad_frames_arr(np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)))


def base_bad(ad: str, thumbs=None) -> int:
    """Повторы кадров в самой рекламе (статичные экраны телефона) — у готового ролика их не должно стать больше."""
    try:
        cache = json.loads(BASECACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    if ad not in cache:
        cache[ad] = frames_bad(ROOT / ad, thumbs)
        try:
            c2 = json.loads(BASECACHE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            c2 = {}
        c2.update(cache)
        tmp = BASECACHE.with_suffix(f".{os.getpid()}.{__import__('threading').get_ident()}.tmp")
        tmp.write_text(json.dumps(c2), encoding="utf-8")
        os.replace(tmp, BASECACHE)
    return cache[ad]


def lufs(p: Path) -> float:
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(p), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    ln = [x.strip() for x in r.splitlines() if x.strip().startswith("I:")]
    return float(ln[-1].split()[1]) if ln else -99.0


def probe(p: Path) -> tuple[int, int, float, float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-show_entries", "format=duration", "-of", "json", str(p)], capture_output=True, text=True).stdout
    d = json.loads(r)
    s = d["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return s["width"], s["height"], int(a) / int(b), float(d["format"]["duration"])


def check(j: dict, p: Path, want: float, thumbs=None, ad_thumbs=None) -> str:
    w, h, fps, D = probe(p)
    if (w, h) != (1080, 1920) or abs(fps - 30) > 0.01:
        return f"формат {w}×{h} {fps}"
    if abs(D - want) > 0.25:
        return f"длительность {D:.2f} вместо {want:.2f}"
    lo = lufs(p)
    if not -17 <= lo <= -12:
        return f"громкость {lo:.1f} LUFS"
    nb, bb = frames_bad(p, thumbs), base_bad(j["ad"], ad_thumbs)
    if thumbs is not None:
        n = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                                "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout or 0)
        if abs(n - len(thumbs)) > 1:
            return f"кадров в файле {n}, собрано {len(thumbs)}"
    if nb > bb + 6:
        return f"кадры: {nb} плохих (в рекламе {bb})"
    return ""


def music_bed(src: Path, dst: Path, track: str, vol: float = 0.30, ss: float = 0.0) -> None:
    """Музыка под всем роликом с первой секунды: тише под голос (sidechain), итог −14 LUFS (как wrap_2417.music_bed)."""
    import build_2417 as M
    from core import gpu_ffmpeg as G
    mus = sorted((ROOT / "downloads/yt_music_fix_1119/noCID").glob(f"{track}*.mp3"))[0]
    D = M.dur(src)
    fc = (f"[0:a]aresample=48000,asplit=2[v1][v2];"
          f"[1:a]aresample=48000,atrim=0:{D:.3f},asetpts=PTS-STARTPTS,volume={vol},"
          f"afade=t=in:st=0:d=0.05,afade=t=out:st={D - 1.2:.3f}:d=1.2[m];"
          f"[m][v1]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[md];"
          f"[v2][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ss", f"{ss:.2f}", "-stream_loop", "-1", "-i", str(mus),
                    "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    *G.CLEAN, "-t", f"{D:.3f}", str(dst)], check=True)


def one(j: dict) -> bool:
    dest = OUTS[j["part"]] / j["name"]
    raw = TMP / f"{j['i']:04d}.raw.mp4"
    fin = TMP / f"{j['i']:04d}.mp4"
    t0 = time.time()
    import threading
    if sys.modules.get("wrap_2417"):
        sys.modules["wrap_2417"].THUMBS.pop(threading.get_ident(), None)
    want = build(j, raw)
    Wr = sys.modules.get("wrap_2417")                  # только путь видеокарты снимает кадры при сборке
    thumbs = Wr.THUMBS.pop(threading.get_ident(), None) if Wr else None
    ad_thumbs = Wr.AD_THUMBS.pop(threading.get_ident(), None) if Wr else None
    music_bed(raw, fin, j["track"], ss=float(j["ss"]))
    raw.unlink(missing_ok=True)
    err = check(j, fin, want, thumbs, ad_thumbs)
    if err:
        log(f"{j['name']} {j['fmt']} БРАК: {err} ({j['ad']})")
        fin.unlink(missing_ok=True)
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(fin, dest)
    except OSError:                                  # ноутбук: временный файл на своём диске → общая папка
        import shutil
        part = dest.with_name(dest.stem + ".part")
        shutil.copyfile(fin, part)
        os.replace(part, dest)
        fin.unlink(missing_ok=True)
    log(f"{j['name']} {j['fmt']} ok {time.time() - t0:.0f} с")
    return True


def prog(stage: str) -> None:
    done = sum(len(list(d.glob("*.mp4"))) for d in OUTS.values())
    pf = ROOT / "output/_work/_qa_progress" / f"{HOST}-{os.getpid()}.json"
    pf.parent.mkdir(parents=True, exist_ok=True)
    pf.write_text(json.dumps(dict(stage=stage, done=done, total=1000), ensure_ascii=False), encoding="utf-8")


def worker(wid: str) -> int:
    """Один процесс, несколько потоков: все сборки в одном контексте видеокарты (Windows не переключает контексты
    между процессами — 5 процессов давали столько же, сколько 1). Ошибка CUDA → выход с кодом 3, run() перезапустит."""
    import threading
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    TMP.mkdir(parents=True, exist_ok=True)
    CLAIM.mkdir(parents=True, exist_ok=True)
    CLAIM_A.mkdir(parents=True, exist_ok=True)
    pool = sorted({j["ad"] for j in jobs})
    fm = sys.argv[sys.argv.index("--fmts") + 1] if "--fmts" in sys.argv else os.environ.get("FMTS_ONLY", "")
    only = set(filter(None, fm.split(",")))
    nth = int(sys.argv[sys.argv.index("--threads") + 1]) if "--threads" in sys.argv else int(os.environ.get("THREADS", "1"))
    it = iter(jobs)
    lk = threading.Lock()

    def take():
        with lk:
            for j in it:
                if only and j["fmt"] not in only:
                    continue
                if (OUTS[j["part"]] / j["name"]).exists():
                    continue
                cdir = CLAIM_A if (j["fmt"] == "A" and only == {"A"}) else CLAIM
                try:
                    fd = os.open(cdir / f"{j['i']:04d}.claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, HOST.encode())
                    os.close(fd)
                except FileExistsError:
                    continue
                return j
        return None

    def loop(t: int):
        if NV:                                            # свой поток видеокарты: мелкие операции разных сборок идут параллельно
            import wrap_2417  # noqa: F401  — сначала флаг «ждать сном» (до первого обращения к видеокарте)
            import torch
            torch.cuda.set_stream(torch.cuda.Stream())
        rnd = random.Random(f"{HOST}{wid}{os.getpid()}{t}")
        while (j := take()) is not None:
            cl = (CLAIM_A if (j["fmt"] == "A" and only == {"A"}) else CLAIM) / f"{j['i']:04d}.claim"
            prog(f"2417 Яндекс: собираю {j['name']} ({j['fmt']})")
            for attempt in range(3):
                try:
                    if one(j):
                        break
                except Exception as e:  # noqa: BLE001
                    log(f"{j['name']} {j['fmt']} ОШИБКА: {str(e)[-300:]}\n{traceback.format_exc()[-600:]}")
                    if "CUDA error" in str(e) or "CUDA out of memory" in str(e):
                        cl.unlink(missing_ok=True)
                        os._exit(3)                               # контекст видеокарты испорчен — новый процесс
                j = dict(j, ad=rnd.choice([a for a in pool if "_screen_" not in a]))
            else:
                cl.unlink(missing_ok=True)                        # не вышло — отдать другим
            prog(f"2417 Яндекс: готово {j['name']}")

    ths = [threading.Thread(target=loop, args=(t,), daemon=True) for t in range(nth)]
    for k, th in enumerate(ths):
        th.start()
        time.sleep(1.5)
    for th in ths:
        th.join()
    prog("2417 Яндекс: воркер закончил")
    return 0


def run(procs: int) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    if "--keep" not in sys.argv:
        for c in CLAIM.glob("*.claim"):                  # прошлый запуск этой машины: заявки без готового — снова в работу
            if c.read_text(errors="ignore") in ("", HOST):
                c.unlink()
        for t in TMP.glob("*"):
            t.unlink()
    extra = ["--fmts", sys.argv[sys.argv.index("--fmts") + 1]] if "--fmts" in sys.argv else []
    if "--threads" in sys.argv:
        extra += ["--threads", sys.argv[sys.argv.index("--threads") + 1]]

    def spawn(k):
        return subprocess.Popen([sys.executable, "-X", "utf8", __file__, "worker", str(k), *extra], cwd=str(ROOT),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ps = {}
    for k in range(procs):
        ps[k] = spawn(k)
        time.sleep(3)
    vram_hit = 0
    while ps:
        time.sleep(5)
        try:                                              # страж памяти видеокарты: > 7,4 ГБ — гасим самый новый процесс
            used = int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True).stdout.split()[0])
        except Exception:  # noqa: BLE001
            used = 0
        if used > 7400 and len(ps) > 1:
            vram_hit += 1
            k = max(ps)
            log(f"память видеокарты {used} МБ — останавливаю воркер {k}")
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(ps[k].pid)], capture_output=True)
            del ps[k]
            continue
        for k, p in list(ps.items()):
            rc = p.poll()
            if rc is None:
                continue
            if rc == 3:                                          # ошибка видеокарты — перезапуск процесса
                log(f"воркер {k}: перезапуск после ошибки видеокарты")
                ps[k] = spawn(k)
            else:
                del ps[k]
    n = {k: len(list(d.glob("*.mp4"))) for k, d in OUTS.items()}
    log(f"ГОТОВО: {n}")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "plan":
        plan()
    elif a[0] == "run":
        sys.exit(run(int(a[a.index("--procs") + 1]) if "--procs" in a else 4))
    elif a[0] == "worker":
        sys.exit(worker(a[1]))
