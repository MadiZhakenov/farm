"""POST-2601 «Яндекс 1» (24.12, юзер: «200 500 для яндекс 1 где комик»): 700 обёрток ES YA (200 + 500, без
привязки к соцсети) — повтор 2587 (тот же рецепт, ×1.15), реклама — сначала та, что не была в 2587; у каждой рекламы
формат, в котором её ещё не было (с учётом 2417/2452/2550/2587).
Был: POST-2587 «Яндекс 1» (23.12): 500 обёрток ES YA (250 TT + 250 YT) + ускорение ×1.15 (юзер: «ускорить видео немного —
нормальный темп, не слишком быстро»). Реклама — те же ES YA, формат у рекламы — не тот, что был в 2417/2452/2550.
Был: POST-2550 Яндекс: +1000 YT и +300 TT обёрток ES YA по форматам Карины (повтор 2417/2452), без тестов.

Реклама внутри — уже готовые ролики ES YA, которые ещё ни разу не были в обёртках: сданные 500 (es_ya_yandex_500, без
«bigsubs» — там текст выходил за кадр) + 300 реклам из 2452 (в другом формате, чем в 2452). Форматы A, BC, C, D1, D2, F, I
поровну; у одной рекламы — разные форматы; места в треках — не те, что были в 2417/2452.

  python build_2550_yandex.py plan              → output/_work/2550/batch/jobs.json
  python build_2550_yandex.py run --procs 2 --threads 3   → ПК
  python build_2550_yandex.py worker lt --fmts A,C,F --threads 3   → ноутбук (форматы без CUDA)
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
W52 = ROOT / "output/_work/2601"
WORK = W52 / "batch"
BASE_DIR = W52 / "base"
BASE_JOBS = W52 / "base_jobs.json"
BASE_DONE = W52 / "base_done.flag"
JOBS = WORK / "jobs.json"
CLAIM = WORK / "claims"
CLAIM_A = WORK / "claims_a"          # A без перекодирования (ноутбук): в CLAIM у этих строк заявка «acopy»
from core.farm_node import HOST, local_dir  # noqa: E402
TMP = local_dir(WORK / "tmp")
LOG = WORK / "batch.log"
BASECACHE = WORK / "base_bad_cuvid.json"
OUTS = {"a": ROOT / "output/2601_yandex_200", "b": ROOT / "output/2601_yandex_500"}
PARTS = [("a", 200), ("b", 500)]
TOTAL = 700
SPEED = 1.15                                       # ускорение всего ролика (видео + звук, тон сохраняется)
OLD_JOBS = [ROOT / "output/_work/2417/batch/jobs.json", ROOT / "output/_work/2452/batch/jobs.json",
            ROOT / "output/_work/2550/batch/jobs.json", ROOT / "output/_work/2587/batch/jobs.json"]
ADS500 = ROOT / "output/_work/2550/ads500"
BASE52 = ROOT / "output/_work/2452/base"
GEN = ROOT / "downloads/2417_gen/proxy"
SLIME = ROOT / "downloads/2417/slime_px"
FMTS = ["A", "BC", "C", "D1", "D2", "F", "I"]
TRACKS = ["funk_503900", "funk_527077", "funk_614901", "hiphop90s_617537", "hiphop_525029", "house_538759", "house_614889",
          "house_618587", "lofi_568156", "lofi_568164", "lofi_573883", "phonk_633169", "trap_512482", "trap_591318",
          "trap_623043"]
CAP_F = [["Это лучшая реклама,", "что я видела"], ["Скинула маме", "эту рекламу"], ["Я думала,", "что ИИ — это сложно"],
         ["Досмотрите", "до ответа"], ["Смотрю третий раз", "подряд"], ["Попробовала сама —", "работает"],
         ["Реклама, которую", "не хочется листать"], ["Наконец-то", "понятно объяснили"],
         ["Оказывается,", "спросить ИИ —", "проще простого"], ["Отправлю это", "всем родителям"]]
CAP_M = [["Это лучшая реклама,", "что я видел"], ["Скинул маме", "эту рекламу"], ["Я думал,", "что ИИ — это сложно"],
         ["Досмотрите", "до ответа"], ["Смотрю третий раз", "подряд"], ["Попробовал сам —", "работает"],
         ["Реклама, которую", "не хочется листать"], ["Наконец-то", "понятно объяснили"],
         ["Оказывается,", "спросить ИИ —", "проще простого"], ["Отправлю это", "всем родителям"]]
A_FACES = [("gA_6", 0.55, "f"), ("gA_4", 0.6, "f"), ("gB_1", 0.6, "m"), ("gB_2", 0.5, "m")]
F_TITLES = [["Спросите ИИ", "в Яндекс Поиске"], ["Ответ за секунды", "с Алисой AI"], ["Первый урок", "по работе с ИИ"],
            ["ИИ без сложностей", "объясняет Егор"], ["Задайте вопрос —", "получите ответ"], ["Как пользоваться ИИ:", "один пример"],
            ["Алиса AI", "в Поиске Яндекса"], ["Учимся у Егора:", "вопрос к ИИ"]]
F_BG = [(20, 12, 32), (8, 22, 20), (28, 20, 8), (12, 12, 24), (26, 10, 20), (16, 16, 16)]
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


def plan_base(total: int = TOTAL) -> None:
    """Новые рекламы ES YA: в каждой концепции — вопросы, которых в этой концепции ещё не было ни в 200, ни в 500
    (сначала вопросы, что были реже всего), вариация рецепта 200+ (другой случайный рисунок). Реклама 1:1 на ролик."""
    from collections import Counter
    import es_ya_fast as EF
    V = EF.V
    bank = V.bank()
    old = []
    for f in ("jobs.json", "jobs_es_ya_yandex_200.json"):          # сданные 500 + 200
        old += json.loads((EF.BATCH / f).read_text(encoding="utf-8"))
    seen = {(j["concept"], j["sel"]) for j in old}
    use = Counter(int(j["sel"]) for j in old)
    names = [n for n in V.CONCEPTS if n != "split"]                 # «сплит» юзер выкинул 16.12
    per, extra = divmod(total, len(names))
    rnd = random.Random(2452)
    jobs = []
    for ci, name in enumerate(names):
        n = per + (1 if ci < extra else 0)
        th = EF.THEMES.get(name)
        cand = [i for i, a in enumerate(bank) if (not th or a.get("theme") in th) and (name, str(i)) not in seen]
        if len(cand) < n:
            cand += [i for i in range(len(bank)) if (name, str(i)) not in seen and i not in cand]
        rnd.shuffle(cand)
        cand.sort(key=lambda i: use[i])
        for k, i in enumerate(cand[:n]):
            use[i] += 1
            jobs.append({"concept": name, "sel": str(i), "var": 200 + k,
                         "out": str(BASE_DIR / f"es_ya_{ci + 1:02d}_{name}_{k + 1:02d}.mp4")})
    W52.mkdir(parents=True, exist_ok=True)
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    BASE_JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    assert not {(j["concept"], j["sel"]) for j in jobs} & seen
    print(len(jobs), "реклам →", BASE_JOBS.name, "| концепций", len(names), "| разных вопросов", len({j["sel"] for j in jobs}),
          "| сочетаний из сданных: 0")


def plan(seed: int = 2601) -> None:
    from collections import Counter
    rnd = random.Random(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    old = []
    for f in OLD_JOBS:
        old += json.loads(f.read_text(encoding="utf-8"))
    used = {}                                                          # реклама 2452 → формат, в котором уже была
    for j in old:
        used.setdefault(Path(j["ad"]).name, set()).add(j["fmt"])
    a500 = sorted(str(p.relative_to(ROOT)) for p in ADS500.glob("*.mp4"))
    a52 = sorted(str(p.relative_to(ROOT)) for p in BASE52.glob("*.mp4"))
    rnd.shuffle(a500)
    rnd.shuffle(a52)
    in87 = {Path(j["ad"]).name for j in json.loads((ROOT / "output/_work/2587/batch/jobs.json").read_text(encoding="utf-8"))}
    pool = sorted(a500 + a52, key=lambda a: Path(a).name in in87)          # сначала рекламы, которых не было в 2587
    slots = [(a, 1) for a in pool[:TOTAL]]                    # по одному формату на рекламу, формат — новый для неё
    cnt_f = Counter()
    pairs = []
    for ad, n in slots:
        ban = used.get(Path(ad).name, set())
        opts = sorted((f for f in FMTS if f not in ban), key=lambda f: (cnt_f[f], rnd.random()))[:n] or \
            sorted(FMTS, key=lambda f: (cnt_f[f], rnd.random()))[:n]      # у рекламы были все форматы — наименее частый
        for f in opts:
            cnt_f[f] += 1
            pairs.append((ad, f))
    assert len(pairs) == TOTAL, len(pairs)
    rnd.shuffle(pairs)
    ms = music_starts()
    old_ss = {(j["track"], j["ss"]) for j in old}
    tr_use = Counter()
    slimes = [("mix_a.mp4", 0, 18), ("mix_b.mp4", 0, 18), ("ejHLysj6Mlw.mp4", 26, 36), ("mix_a.mp4", 9, 18),
              ("mix_b.mp4", 9, 18), ("gq1dACGWzV8.mp4", 0, 15)]
    parts = [p for p, n in PARTS for _ in range(n)]
    pn = Counter()
    cnt = Counter()
    jobs = []
    for k, (ad, fmt) in enumerate(pairs):
        c = cnt[fmt]
        cnt[fmt] += 1
        part = parts[k]
        pn[part] += 1
        tr = min(TRACKS, key=lambda x: (tr_use[x], rnd.random()))
        tr_use[tr] += 1
        st = [s for s in ms[tr] if (tr, s) not in old_ss] or ms[tr]
        j = {"i": k, "part": part, "name": f"2601_yandex_{dict(PARTS)[part]}_{pn[part]:04d}.mp4", "fmt": fmt, "ad": ad,
             "track": tr, "ss": rnd.choice(st), "mirror": rnd.random() < 0.5}
        if fmt == "A":
            face, fs, g = A_FACES[c % len(A_FACES)]
            caps = CAP_F if g == "f" else CAP_M
            j.update(face=face, fs=round(fs + rnd.uniform(-0.1, 0.12), 2), cap=caps[(c // len(A_FACES) + 3) % len(caps)])
        elif fmt in ("BC", "D1", "D2"):
            j["person"] = ["gA", "gB"][(c + 1) % 2]
        elif fmt in ("C", "I"):
            sn, s0, s1 = slimes[(c + 2) % len(slimes)]
            j.update(slime=str((SLIME / sn).relative_to(ROOT)), slime_t0=round(rnd.uniform(s0, s1), 1),
                     crop_y=rnd.choice([480, 540, 600, 660]))
        elif fmt == "F":
            j.update(title=F_TITLES[(c + 3) % len(F_TITLES)], bg=F_BG[(c // len(F_TITLES) + c + 1) % len(F_BG)])
        jobs.append(j)
    JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    BASE_DONE.write_text("готовые рекламы", encoding="utf-8")
    print("заданий", len(jobs), dict(Counter(j["fmt"] for j in jobs)), dict(Counter(j["part"] for j in jobs)),
          "разных реклам", len({j["ad"] for j in jobs}), "треки", dict(tr_use))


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
    if f in ("C", "I"):                               # слайм не должен кончиться раньше рекламы (иначе замрёт)
        j = dict(j, slime_t0=round(max(0.0, min(float(j["slime_t0"]), M.dur(ROOT / j["slime"]) - D - 1.5)), 2))
    if NV:                                              # ПК: все форматы на видеокарте (torch), без фильтров процессора
        import wrap_2417 as Wr
        Wr.BEATS_DIR = W52 / "beats"                    # свой кэш: имена реклам 500 и 2452 совпадают (es_ya_01_hard_01)
        Wr.BEATS_KEY = lambda ad: f"{Path(ad).parent.name}_{Path(ad).stem}.npy"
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
        try:                                            # общая папка: файл может быть открыт другой машиной — кэш не важен
            tmp.write_text(json.dumps(c2), encoding="utf-8")
            os.replace(tmp, BASECACHE)
        except OSError:
            tmp.unlink(missing_ok=True)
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
    # без своей музыки: в рекламах ES YA уже есть музыка, вместе играли две (юзер 22.12) — только громкость −14 LUFS
    from core import gpu_ffmpeg as G
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100", "-c:a", "aac", "-b:a", "192k", *G.CLEAN,
                    str(fin)], check=True)
    raw.unlink(missing_ok=True)
    err = check(j, fin, want, thumbs, ad_thumbs)
    if err:
        log(f"{j['name']} {j['fmt']} БРАК: {err} ({j['ad']})")
        fin.unlink(missing_ok=True)
        return False
    # ускорение ×SPEED: проверка кадров выше — на обычной скорости (сверка с рекламой), здесь — длина и пустые/зелёные кадры
    fast = TMP / f"{j['i']:04d}.fast.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(fin), "-filter_complex",
                    f"[0:v]setpts=PTS/{SPEED},fps=30[v];[0:a]atempo={SPEED},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]",
                    "-map", "[v]", "-map", "[a]", *G.NVENC, "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(fast)], check=True)
    fin.unlink(missing_ok=True)
    w2, h2, _fps, d2 = probe(fast)
    # после ускорения — только пустые/зелёные/чёрные кадры: повторы ×1.15 + fps=30 дать не может (входных кадров
    # больше, чем выходных), а правило «повтор посреди движения» ловит анимации реклам с удержанием по 2 кадра
    # (на ×1.0 ролик уже прошёл полную проверку выше) — 24.12: все ролики шли в брак из-за этого
    if (w2, h2) != (1080, 1920) or abs(d2 - want / SPEED) > 0.25 or empty_frames(fast):
        log(f"{j['name']} {j['fmt']} БРАК после ускорения: {w2}x{h2} {d2:.2f} с (ждали {want / SPEED:.2f})")
        fast.unlink(missing_ok=True)
        return False
    fin = fast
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


def empty_frames(path: Path) -> list[int]:
    """Пустые кадры видеокарты (весь зелёный) и чёрные — как в gpu_ffmpeg.bad_frames, без правила повторов."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=54:96", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    m = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16).mean(axis=(1, 2))
    return [i for i, (r_, g_, b_) in enumerate(m) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8][:5] \
        if len(m) else [-1]


def prog(stage: str) -> None:
    done = sum(len(list(d.glob("*.mp4"))) for d in OUTS.values())
    pf = ROOT / "output/_work/_qa_progress" / f"{HOST}-{os.getpid()}.json"
    pf.parent.mkdir(parents=True, exist_ok=True)
    pf.write_text(json.dumps(dict(stage=stage, done=done, total=TOTAL), ensure_ascii=False), encoding="utf-8")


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
    lk = threading.Lock()
    wait = "--wait" in sys.argv                            # ноутбук: ждать, пока ПК соберёт рекламу этой строки
    rest = [j for j in jobs if not (only and j["fmt"] not in only)]

    def take():
        while True:
            pending = False
            with lk:
                for j in list(rest):
                    if (OUTS[j["part"]] / j["name"]).exists():
                        rest.remove(j)
                        continue
                    if not (ROOT / j["ad"]).exists():
                        alt = [a for a in pool if "_screen_" not in a and (ROOT / a).exists()]
                        if BASE_DONE.exists() and alt:          # реклама так и не собралась — другая готовая
                            j["ad"] = random.Random(j["i"]).choice(alt)
                        else:
                            pending = True
                            continue
                    cdir = CLAIM_A if (j["fmt"] == "A" and only == {"A"}) else CLAIM
                    try:
                        fd = os.open(cdir / f"{j['i']:04d}.claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                        os.write(fd, HOST.encode())
                        os.close(fd)
                    except FileExistsError:
                        rest.remove(j)
                        continue
                    rest.remove(j)
                    return j
            if not (pending and (wait or not BASE_DONE.exists())):
                return None
            time.sleep(10)

    def loop(t: int):
        if NV:                                            # свой поток видеокарты: мелкие операции разных сборок идут параллельно
            import wrap_2417  # noqa: F401  — сначала флаг «ждать сном» (до первого обращения к видеокарте)
            import torch
            if os.environ.get("W2550_MEMFRAC"):        # видеокарту делим с другими проектами: потолок памяти процесса
                torch.cuda.set_per_process_memory_fraction(float(os.environ["W2550_MEMFRAC"]))
            torch.cuda.set_stream(torch.cuda.Stream())
        rnd = random.Random(f"{HOST}{wid}{os.getpid()}{t}")
        while (j := take()) is not None:
            cl = (CLAIM_A if (j["fmt"] == "A" and only == {"A"}) else CLAIM) / f"{j['i']:04d}.claim"
            prog(f"2601 Яндекс 1: собираю {j['name']} ({j['fmt']})")
            for attempt in range(3):
                try:
                    if one(j):
                        break
                except Exception as e:  # noqa: BLE001
                    log(f"{j['name']} {j['fmt']} ОШИБКА: {str(e)[-300:]}\n{traceback.format_exc()[-600:]}")
                    if "CUDA error" in str(e) or "CUDA out of memory" in str(e):
                        cl.unlink(missing_ok=True)
                        os._exit(3)                               # контекст видеокарты испорчен — новый процесс
                j = dict(j, ad=rnd.choice([a for a in pool if "_screen_" not in a and (ROOT / a).exists()]))
            else:
                cl.unlink(missing_ok=True)                        # не вышло — отдать другим
            prog(f"2601 Яндекс 1: готово {j['name']}")

    ths = [threading.Thread(target=loop, args=(t,), daemon=True) for t in range(nth)]
    for k, th in enumerate(ths):
        th.start()
        time.sleep(1.5)
    for th in ths:
        th.join()
    prog("2601 Яндекс 1: воркер закончил")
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


def base_running() -> bool:
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ForEach-Object { $_.CommandLine }"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return any("es_ya_fast.py" in (ln or "") and "2452" in (ln or "") for ln in (r.stdout or "").splitlines())


def chain() -> int:
    """ПК: новые рекламы ES YA (es_ya_fast, 5 процессов; несобранные — второй круг) → обёртки (3 процесса × 3 потока).
    Ноутбук с самого начала берёт A/C/F по мере готовности реклам (worker … --wait)."""
    if not BASE_JOBS.exists():
        plan_base()
    if not JOBS.exists():
        plan()
    while base_running():                                   # прошлый запуск ещё собирает рекламу — дождаться
        time.sleep(15)
    for _ in range(2):
        miss = [j for j in json.loads(BASE_JOBS.read_text(encoding="utf-8")) if not Path(j["out"]).exists()]
        if not miss:
            break
        for j in miss:                                     # заявки прошлого запуска без готового файла
            Path(j["out"]).with_suffix(".claim").unlink(missing_ok=True)
        log(f"реклама ES YA: собрать {len(miss)}")
        subprocess.run([sys.executable, "-X", "utf8", "es_ya_fast.py", "run", "5", str(BASE_JOBS)], cwd=str(ROOT))
    BASE_DONE.write_text(time.strftime("%H:%M:%S"), encoding="utf-8")
    n = sum(1 for j in json.loads(BASE_JOBS.read_text(encoding="utf-8")) if Path(j["out"]).exists())
    log(f"реклама ES YA готова: {n}; обёртки на ПК")
    sys.argv += ["--threads", "3"]                         # заявки ноутбука run() не трогает (только свои)
    return run(3)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "plan_base":
        plan_base()
    elif a[0] == "plan":
        plan()
    elif a[0] == "chain":
        sys.exit(chain())
    elif a[0] == "run":
        sys.exit(run(int(a[a.index("--procs") + 1]) if "--procs" in a else 4))
    elif a[0] == "worker":
        sys.exit(worker(a[1]))


def replan_mix() -> None:
    """24.12: в первом плане 82 % строк ушло в BC/D1/D2/I (формат, новый для рекламы) — их собирает только видеокарта ПК,
    ноутбук и ffmpeg-путь простаивали бы. Несобранные строки — на смесь 2587/2550 (A/C/F ≈ 70 %, как у клиента
    после «упростим»); формат по возможности новый для этой рекламы. Готовые и занятые строки не трогаем."""
    from collections import Counter
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    want = {"A": 0.244, "F": 0.236, "C": 0.234, "I": 0.076, "D2": 0.072, "D1": 0.07, "BC": 0.068}
    old = []
    for f in OLD_JOBS:
        old += json.loads(f.read_text(encoding="utf-8"))
    used = {}
    for j in old:
        used.setdefault(Path(j["ad"]).name, set()).add(j["fmt"])
    keep = [j for j in jobs if (OUTS[j["part"]] / j["name"]).exists() or (CLAIM / f"{j['i']:04d}.claim").exists()]
    kid = {j["i"] for j in keep}
    cnt = Counter(j["fmt"] for j in keep)
    rnd = random.Random(26011)
    slimes = [("mix_a.mp4", 0, 18), ("mix_b.mp4", 0, 18), ("ejHLysj6Mlw.mp4", 26, 36), ("mix_a.mp4", 9, 18),
              ("mix_b.mp4", 9, 18), ("gq1dACGWzV8.mp4", 0, 15)]
    ci = Counter()
    for k, j in enumerate(jobs):
        if j["i"] in kid:
            continue
        ban = used.get(Path(j["ad"]).name, set())
        n = len(kid) + sum(cnt.values()) - len(kid) + 1
        fmt = max(FMTS, key=lambda f: (want[f] * len(jobs) - cnt[f] > 0 and f not in ban, want[f] * len(jobs) - cnt[f],
                                      rnd.random()))
        cnt[fmt] += 1
        for key in ("face", "fs", "cap", "person", "slime", "slime_t0", "crop_y", "title", "bg"):
            j.pop(key, None)
        j["fmt"] = fmt
        c = ci[fmt]
        ci[fmt] += 1
        if fmt == "A":
            face, fs, g = A_FACES[c % len(A_FACES)]
            caps = CAP_F if g == "f" else CAP_M
            j.update(face=face, fs=round(fs + rnd.uniform(-0.1, 0.12), 2), cap=caps[(c // len(A_FACES) + 3) % len(caps)])
        elif fmt in ("BC", "D1", "D2"):
            j["person"] = ["gA", "gB"][(c + 1) % 2]
        elif fmt in ("C", "I"):
            sn, s0, s1 = slimes[(c + 2) % len(slimes)]
            j.update(slime=str((SLIME / sn).relative_to(ROOT)), slime_t0=round(rnd.uniform(s0, s1), 1),
                     crop_y=rnd.choice([480, 540, 600, 660]))
        elif fmt == "F":
            j.update(title=F_TITLES[(c + 3) % len(F_TITLES)], bg=F_BG[(c // len(F_TITLES) + c + 1) % len(F_BG)])
    tmp = JOBS.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, JOBS)
    print("оставлено", len(keep), "| итог", dict(Counter(j["fmt"] for j in jobs)))


if __name__ == "__main__" and sys.argv[1:2] == ["replan_mix"]:
    replan_mix()
