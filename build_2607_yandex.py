"""POST-2607 «Яндекс 2» (24.12, юзер: «2607 … 500, 500, 100 (100 штук отдельно для ютуба)»): 1100 обёрток
(500 + 500 без привязки к соцсети + 100 YT), повтор 2588/2561 — те же 7 реклам и форматы, новый план (seed 2607).
Был: POST-2588 «Яндекс 2» (23.12, повтор 2561 «ничего не меняем»): 500 обёрток (250 TT + 250 YT). Был: POST-2561 «Яндекс два»: 1000 обёрток (500 TT + 500 YT) новых реклам Яндекса по нашим форматам (2417/2452/2550/2553).

Реклама внутри — 7 интеграций Яндекс Поиска / Алисы AI от разных авторов (downloads/2561/src, архив из Telegram 22.12):
бумерский язык (3 версии разной длины), налоги при сдаче квартиры, вампиры ×2, «15 тысяч на подарок», «Даша в России»
(16:9 → 9:16), машина к зиме. Сначала прокси 1080×1920 30 к/с (prep), такты (поиск → ответ) размечены по кадрам вручную.
Форматы A, BC, C, D1, D2, F, I; подписи A и заголовки F — по теме своей рекламы. Своей музыки нет — только звук рекламы.

  python build_2561_yandex.py prep             → output/_work/2561/ads/*.mp4
  python build_2561_yandex.py plan             → output/_work/2561/batch/jobs.json
  python build_2561_yandex.py run --procs 2 --threads 3          → ПК (все форматы, видеокарта)
  python build_2561_yandex.py worker lt --fmts A,C,F --threads 3 → ноутбук (форматы без CUDA)
"""
import json
import math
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
W52 = ROOT / "output/_work/2607"
WORK = W52 / "batch"
ADS = ROOT / "output/_work/2561/ads"                   # прокси реклам 2561 (prep уже сделан)
SRC = ROOT / "downloads/2561/src"
BASE_DONE = W52 / "base_done.flag"
JOBS = WORK / "jobs.json"
CLAIM = WORK / "claims"
CLAIM_A = WORK / "claims_a"
from core.farm_node import HOST, local_dir  # noqa: E402
TMP = local_dir(WORK / "tmp")
LOG = WORK / "batch.log"
BASECACHE = WORK / "base_bad_cuvid.json"
FOLD = {"p1": "2607_yandex_500_p1", "p2": "2607_yandex_500_p2", "yt": "2607_yandex_YT_100"}
OUTS = {k: ROOT / "output" / v for k, v in FOLD.items()}
PARTS = [("p1", 500), ("p2", 500), ("yt", 100)]
NASD = {k: Path(chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi" + chr(92) + v) for k, v in FOLD.items()}
TOTAL = 1100
GEN = ROOT / "downloads/2417_gen/proxy"
SLIME = ROOT / "downloads/2417/slime_px"
FMTS = ["A", "BC", "C", "D1", "D2", "F", "I"]
WANT = {"A": 0.24, "C": 0.21, "F": 0.21, "I": 0.085, "BC": 0.085, "D1": 0.085, "D2": 0.085}   # как итог 2550 (юзер: «упростим»)
HLG = ("zscale=t=linear:npl=120,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
       "zscale=t=bt709:m=bt709:r=tv,")

# реклама: исходник, куски [(от, до)], такты (x0 поиск, x1, t_ans ответ, x2 конец ответа), доля в партии
AD = {
    "y1a": dict(src="src1", cut=[(0.0, 22.5), (79.0, 81.99)], bt=(11.0, 13.0, 14.0, 21.5), w=0.048, topic="boomer"),
    "y1b": dict(src="src1", cut=[(0.0, 35.10), (79.0, 81.99)], bt=(23.0, 26.0, 27.0, 34.0), w=0.048, topic="boomer2"),
    "y1c": dict(src="src1", cut=[(0.0, 45.55), (79.0, 81.99)], bt=(35.0, 38.5, 39.2, 45.0), w=0.047, topic="boomer2"),
    "y2": dict(src="src2", cut=None, bt=(11.0, 20.2, 21.2, 27.8), w=0.143, topic="tax"),
    "y3": dict(src="src3", cut=None, bt=(19.0, 22.0, 23.9, 27.8), w=0.143, topic="vamp1"),
    "y4": dict(src="src4", cut=None, bt=(31.0, 36.2, 37.2, 42.8), w=0.143, topic="gift"),
    "y5": dict(src="src5", cut=None, bt=(14.0, 16.0, 17.2, 20.4), w=0.143, topic="dasha"),
    "y6": dict(src="src6", cut=None, bt=(9.0, 11.5, 12.2, 23.8), w=0.143, topic="car"),
    "y7": dict(src="src7", cut=None, bt=(14.5, 16.2, 17.8, 21.5), w=0.142, topic="vamp2"),
}
GEN_CAP_F = [["Это лучшая реклама,", "что я видела"], ["Досмотрите", "до ответа"], ["Смотрю третий раз", "подряд"],
             ["Реклама, которую", "не хочется листать"], ["Скинула подруге", "эту рекламу"]]
GEN_CAP_M = [["Это лучшая реклама,", "что я видел"], ["Досмотрите", "до ответа"], ["Смотрю третий раз", "подряд"],
             ["Реклама, которую", "не хочется листать"], ["Скинул другу", "эту рекламу"]]
CAP = {   # тема → (женские, мужские)
    "boomer": ([["Проверь себя:", "знаешь бумерский?"], ["Что такое", "«получка»?"], ["Бабушка бы", "мной гордилась"],
                ["Сколько слов", "угадаешь ты?"]],
               [["Проверь себя:", "знаешь бумерский?"], ["Что такое", "«получка»?"], ["Бабушка бы", "мной гордилась"],
                ["Сколько слов", "угадаешь ты?"]]),
    "boomer2": ([["Проверь себя:", "знаешь бумерский?"], ["Что значит", "«прикорнуть»?"], ["Угадала", "не все слова"],
                 ["Сколько слов", "угадаешь ты?"]],
                [["Проверь себя:", "знаешь бумерский?"], ["Что значит", "«прикорнуть»?"], ["Угадал", "не все слова"],
                 ["Сколько слов", "угадаешь ты?"]]),
    "tax": ([["Сдаёшь квартиру?", "Посмотри это"], ["Какие налоги", "при сдаче квартиры?"], ["Не знала,", "что так просто"],
             ["Самозанятость", "или ИП?"]],
            [["Сдаёшь квартиру?", "Посмотри это"], ["Какие налоги", "при сдаче квартиры?"], ["Не знал,", "что так просто"],
             ["Самозанятость", "или ИП?"]]),
    "vamp1": ([["Даже вампиры", "спрашивают Поиск"], ["Самый честный", "ответ Алисы"], ["Сумерки,", "но с Яндексом"],
               ["Белла,", "что ты ищешь?"]],
              [["Даже вампиры", "спрашивают Поиск"], ["Самый честный", "ответ Алисы"], ["Сумерки,", "но с Яндексом"],
               ["Белла,", "что ты ищешь?"]]),
    "vamp2": ([["Эдвард,", "помой посуду"], ["Можно ли вампирам", "мыть посуду?"], ["Даже вампиры", "спрашивают Поиск"],
               ["Сумерки,", "но с Яндексом"]],
              [["Эдвард,", "помой посуду"], ["Можно ли вампирам", "мыть посуду?"], ["Даже вампиры", "спрашивают Поиск"],
               ["Сумерки,", "но с Яндексом"]]),
    "gift": ([["15 тысяч", "на подарок?!"], ["Как отказаться", "скидываться?"], ["А ты бы скинула", "пятнашку?"],
              ["Знакомо", "до боли"]],
             [["15 тысяч", "на подарок?!"], ["Как отказаться", "скидываться?"], ["А ты бы скинул", "пятнашку?"],
              ["Знакомо", "до боли"]]),
    "dasha": ([["Даша,", "это жулик!"], ["Какая статья", "за кражу?"], ["Даша в России —", "это шедевр"],
               ["Жулик,", "не воруй!"]],
              [["Даша,", "это жулик!"], ["Какая статья", "за кражу?"], ["Даша в России —", "это шедевр"],
               ["Жулик,", "не воруй!"]]),
    "car": ([["Готовлю машину", "к зиме сама"], ["Не только", "шины!"], ["Чек-лист", "на зиму"],
             ["Про аккумулятор", "не знала"]],
            [["Готовим машину", "к зиме"], ["Не только", "шины!"], ["Чек-лист", "на зиму"],
             ["Про аккумулятор", "не знал"]]),
}
F_TITLES = {
    "boomer": [["Что такое", "«получка»?"], ["Знаешь бумерский?", "Проверь себя"], ["Бумерский язык", "с Поиском"]],
    "boomer2": [["Что значит", "«прикорнуть»?"], ["Знаешь бумерский?", "Проверь себя"], ["Бумерский язык", "с Поиском"]],
    "tax": [["Налоги при сдаче", "квартиры"], ["Сдаёте квартиру?", "Спросите Поиск"], ["Самозанятый, ИП", "или физлицо?"]],
    "vamp1": [["Вампиры", "и Яндекс Поиск"], ["Что ответит", "Алиса AI?"], ["Белла спрашивает", "Поиск"]],
    "vamp2": [["Можно ли вампирам", "мыть посуду?"], ["Эдвард", "и Алиса AI"], ["Что ответит", "Алиса AI?"]],
    "gift": [["Как отказаться", "скидываться?"], ["15 000 на подарок —", "это перебор?"], ["Совет", "от Поиска"]],
    "dasha": [["Даша в России", "и Алиса AI"], ["Какая статья", "за кражу?"], ["Спросим", "у нейросети"]],
    "car": [["Машина к зиме:", "чек-лист"], ["Не только шины:", "3 пункта"], ["Подготовка к зиме", "с Поиском"]],
}
F_GEN = [["Ответ за секунды", "с Алисой AI"], ["Спросите", "в Яндекс Поиске"]]
F_BG = [(20, 12, 32), (8, 22, 20), (28, 20, 8), (12, 12, 24), (26, 10, 20), (16, 16, 16)]
A_FACES = [("gA_6", 0.55, "f"), ("gA_4", 0.6, "f"), ("gB_1", 0.6, "m"), ("gB_2", 0.5, "m")]
SLIMES = [("mix_a.mp4", 0, 57.4), ("mix_b.mp4", 0, 57.4), ("ejHLysj6Mlw.mp4", 0, 75.0), ("gq1dACGWzV8.mp4", 0, 54.0)]
os.environ.setdefault("GF_HWDEC", "1")
NV = __import__("shutil").which("nvidia-smi") is not None and os.environ.get("W2417_FFMPEG") != "1"   # ноутбук — путь ffmpeg
JOBCTX = threading.local()                    # параметры текущей сборки (длина такта креатора)


def log(s: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} [{HOST}:{os.getpid()}] {s}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def dur(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


# ---------- прокси реклам ----------
def prep() -> None:
    """1080×1920, 30 к/с, H.264 Main 4.0 без B-кадров (как ES YA: годится для склейки A без перекодирования), звук 48 кГц."""
    ADS.mkdir(parents=True, exist_ok=True)
    enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-profile:v", "main", "-level", "4.0", "-bf", "0",
           "-refs", "3", "-g", "60", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-colorspace", "bt709", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-map_metadata", "-1", "-movflags", "+faststart"]
    for name, a in AD.items():
        out = ADS / f"{name}.mp4"
        if out.exists():
            continue
        src = next(SRC.glob(a["src"] + ".*"))
        tm = HLG if a["src"] == "src4" else ""
        if a["src"] == "src5":                      # 16:9: середина 1080×860 (71 % ширины) поверх затемнённого размытого кадра
            vf = (f"[0:v]fps=30,{tm}split[b][f];[b]scale=-2:1920,crop=1080:1920,boxblur=24:3,eq=brightness=-0.22:saturation=0.85[bg];"
                  f"[f]scale=-2:860,crop=1080:860[fg];[bg][fg]overlay=0:530,setsar=1,format=yuv420p[v]")
        else:
            vf = f"[0:v]fps=30,{tm}scale=1080:1920:flags=lanczos,setsar=1,format=yuv420p[v]"
        if a["cut"]:
            parts, fc = [], [vf.replace("[0:v]", "[0:v]").replace("[v]", "[vv]")]
            n = len(a["cut"])
            fc.append(f"[vv]split={n}" + "".join(f"[s{i}]" for i in range(n)))
            fc.append(f"[0:a]aresample=48000,asplit={n}" + "".join(f"[r{i}]" for i in range(n)))
            for i, (t0, t1) in enumerate(a["cut"]):
                d = t1 - t0
                fc.append(f"[s{i}]trim={t0}:{t1},setpts=PTS-STARTPTS[v{i}]")
                fc.append(f"[r{i}]atrim={t0}:{t1},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,afade=t=out:st={d - 0.04:.3f}:d=0.04[a{i}]")
                parts.append(f"[v{i}][a{i}]")
            fc.append("".join(parts) + f"concat=n={n}:v=1:a=1[v][a]")
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                   *enc, str(out)]
        else:
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", vf + ";[0:a]aresample=48000[a]",
                   "-map", "[v]", "-map", "[a]", *enc, str(out)]
        subprocess.run(cmd, check=True)
        print(name, f"{dur(out):.2f} с", flush=True)


# ---------- такты (вместо beats ES YA: телефона на весь экран и оранжевой концовки тут нет) ----------
def cuts_of(ad: Path) -> list[float]:
    cf = W52 / "beats" / f"{ad.stem}.npy"
    if cf.exists():
        fr = np.load(cf)
    else:
        w, h = 108, 192
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ad), "-vf", f"fps=10,scale={w}:{h}", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
        try:
            cf.parent.mkdir(parents=True, exist_ok=True)
            tmp = cf.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp.npy")
            np.save(tmp, fr)
            os.replace(tmp, cf)
        except OSError:
            pass
    gray = fr.astype(np.int16).mean(3)
    d = np.abs(np.diff(gray, axis=0)).mean((1, 2))
    return [round((i + 1) / 10, 2) for i in range(1, len(d) - 1) if d[i] > 22 and d[i] > 3 * max(d[i - 1], d[i + 1])]


def beats_2561(ad: Path):
    import wrap_2417 as Wr
    x0, x1, ta, x2 = AD[Path(ad).stem]["bt"]
    ml = getattr(JOBCTX, "ml", 4.2)

    D = dur(Path(ad))

    class B(Wr.Beats):
        def segments(self, max_len: float = 4.2):
            """Креатор: спокойно → удивился на ответе → улыбается, пока ответ на экране → снова спокойно до конца.
            Длинные такты режутся по склейкам рекламы или поровну (не длиннее ml) — джамп-каты со сменой крупности."""
            seg = [(0.0, ta - 0.1, "calm"), (ta - 0.1, ta + 2.6, "surprise"), (ta + 2.6, max(x2, ta + 3.0), "smile"),
                   (max(x2, ta + 3.0), D, "calm")]
            out = []
            for x, y, k in seg:
                if y - x <= 0.25:
                    continue
                pts = [x] + [c for c in self.cuts if x + 1.2 < c < y - 1.2] + [y]
                for u, v in zip(pts, pts[1:]):
                    m = max(1, math.ceil((v - u) / ml)) if k != "surprise" else 1
                    for i in range(m):
                        out.append((round(u + (v - u) * i / m, 2), round(u + (v - u) * (i + 1) / m, 2), k))
            return out
    # BC: реклама карточкой всё видео (иначе креатор в углу закрывает её подписи и карточки Поиска)
    return B(dur=D, spans=[(0.0, 0.0), (0.0, D + 1.0)], t_ans=ta, t_out=x2, t_card=D, cuts=cuts_of(Path(ad)))


# ---------- план ----------
def plan(seed: int = 2607) -> None:
    from collections import Counter
    rnd = random.Random(seed)
    WORK.mkdir(parents=True, exist_ok=True)
    import build_2417 as M
    # все подписи и заголовки — в безопасной рамке (text_layer сам проверяет)
    for caps in [GEN_CAP_F, GEN_CAP_M] + [c for v in CAP.values() for c in v]:
        for c in caps:
            M.text_layer(c, M.font("bold", 64), 318, name="chk").unlink()
    for ts in list(F_TITLES.values()) + [F_GEN]:
        for t in ts:
            M.text_layer(t, M.font("bold", 54), 262, accent={1: (252, 63, 29)}, name="chk", shadow=False).unlink()
    names = list(AD)
    per = {n: AD[n]["w"] for n in names}
    seq = []
    for n in names:
        seq += [n] * int(round(per[n] * TOTAL))
    while len(seq) < TOTAL:
        seq.append(rnd.choice(names))
    seq = seq[:TOTAL]
    rnd.shuffle(seq)
    cnt_af, cnt_f = Counter(), Counter()
    pairs = []
    for n in seq:                                  # формат: чего у этой рекламы меньше всего (с учётом долей)
        tot = sum(cnt_af[(n, f)] for f in FMTS) + 1
        f = max(FMTS, key=lambda x: (WANT[x] * tot - cnt_af[(n, x)], WANT[x] * (len(pairs) + 1) - cnt_f[x], rnd.random()))
        cnt_af[(n, f)] += 1
        cnt_f[f] += 1
        pairs.append((n, f))
    parts = [p for p, k in PARTS for _ in range(k)]
    rnd.shuffle(parts)
    pn = Counter()
    c_af = Counter()
    jobs = []
    for k, (n, fmt) in enumerate(pairs):
        c = c_af[(n, fmt)]
        c_af[(n, fmt)] += 1
        part = parts[k]
        pn[part] += 1
        topic = AD[n]["topic"]
        j = {"i": k, "part": part, "name": f"{FOLD[part]}_{pn[part]:04d}.mp4", "fmt": fmt,
             "ad": str((ADS / f"{n}.mp4").relative_to(ROOT)), "mirror": rnd.random() < 0.5}
        if fmt == "A":
            face, fs, g = A_FACES[c % len(A_FACES)]
            caps = CAP[topic][0 if g == "f" else 1] + (GEN_CAP_F if g == "f" else GEN_CAP_M)
            j.update(face=face, fs=round(fs + rnd.uniform(-0.1, 0.12), 2), cap=caps[(c // len(A_FACES) + c) % len(caps)])
        elif fmt in ("BC", "D1", "D2"):
            j["person"] = ["gA", "gB"][c % 2]
            j["ml"] = [3.0, 3.4, 3.8, 4.2, 4.6][(c // 2) % 5]
            if (n, j["ml"], j["person"]) in {("y7", 4.6, "gA"), ("y1b", 4.6, "gA")}:     # check_tracks: на этой длине такта не хватает кусков
                j["ml"] = 4.2
        elif fmt in ("C", "I"):
            D = dur(ROOT / j["ad"])
            ok = [s for s in SLIMES if s[2] - D - 1.5 >= s[1]]   # слайм длиннее рекламы (иначе замрёт / оборвётся)
            sn, s0, s1 = ok[(c + k) % len(ok)]
            j.update(slime=str((SLIME / sn).relative_to(ROOT)), slime_t0=round(rnd.uniform(s0, max(s0, s1 - D - 1.5)), 1),
                     crop_y=rnd.choice([480, 540, 600, 660]))
        elif fmt == "F":
            ts = F_TITLES[topic] + F_GEN
            j.update(title=ts[c % len(ts)], bg=F_BG[(c // len(ts) + c) % len(F_BG)])
        jobs.append(j)
    JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=0), encoding="utf-8")
    BASE_DONE.write_text("готовые рекламы", encoding="utf-8")
    print("заданий", len(jobs), dict(Counter(j["fmt"] for j in jobs)), dict(Counter(j["part"] for j in jobs)))
    print({n: sum(1 for j in jobs if j["ad"].endswith(n + ".mp4")) for n in names})


def check_tracks() -> None:
    """Хватит ли кусков реакций под такты каждой рекламы (BC/D1/D2), при всех длинах такта."""
    sys.modules.setdefault("build_2561_yandex", sys.modules[__name__])
    import wrap_2417 as Wr
    lib()
    L = lib()
    for n in AD:
        ad = ADS / f"{n}.mp4"
        for ml in (3.0, 3.4, 3.8, 4.2, 4.6):
            JOBCTX.ml = ml
            segs = beats_2561(ad).segments()
            for person in ("gA", "gB"):
                r = Wr.plan_track({k: L[k]["F"] for k in Wr.PEOPLE[person]}, segs)
                print(n, ml, person, "ok" if r else "НЕТ", f"{r[0]:.2f}" if r else "", len(segs), flush=True)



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
        Wr.beats = beats_2561                            # такты новых реклам — размечены вручную (AD[...]["bt"])
        JOBCTX.ml = float(j.get("ml", 4.2))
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
        if not getattr(M, "_deco_2561", False):      # рамка/тень F — один файл на все потоки → гонка записи; свой на поток
            _cd = M.card_deco
            M.card_deco = lambda *a, **k: _cd(*a[:6], f"{a[6]}_{HOST}_{os.getpid()}_{threading.get_ident()}", **k)
            M._deco_2561 = True
        M.fmt_F(ad, raw, j["title"], tuple(j["bg"]))
        return D
    other = ROOT / j["slime"] if f == "I" else None
    Wr.render(f, ad, raw, j.get("person"), lib(), mirror=j["mirror"], other=other, other_t0=j.get("slime_t0", 0.0),
              log=lambda s: None)
    return D


def frames_bad(p: Path, thumbs=None, skip: int = 0) -> int:
    """skip — первые кадры не считать: у A это 1,6 с лица Veo (24→30 к/с — повтор каждый 5-й кадр, так у всех A с 2417);
    реклама после лица сверяется полностью."""
    from core import gpu_ffmpeg as G
    if thumbs is not None:                            # кадры, отданные в кодировщик (сняты при сборке)
        return len([i for i in G.bad_frames_arr(thumbs) if i >= skip])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-resize", "54x96", "-i", str(p), "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if not raw:
        return len([i for i in G.bad_frames(p) if i >= skip])
    return len([i for i in G.bad_frames_arr(np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)) if i >= skip])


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
    nb, bb = frames_bad(p, thumbs, 50 if j["fmt"] == "A" else 0), base_bad(j["ad"], ad_thumbs)
    if thumbs is not None:
        n = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                                "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout or 0)
        if abs(n - len(thumbs)) > 1:
            return f"кадров в файле {n}, собрано {len(thumbs)}"
    if nb > bb + 6:
        return f"кадры: {nb} плохих (в рекламе {bb})"
    return ""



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
                    if (OUTS[j["part"]] / j["name"]).exists() or (NASD[j["part"]] / j["name"]).exists():
                        rest.remove(j)                  # готов (или уже перенесён на NAS: nas_mover.py — диск C полон)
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
            prog(f"2607 Яндекс 2: собираю {j['name']} ({j['fmt']})")
            for attempt in range(3):
                try:
                    if one(j):
                        break
                except Exception as e:  # noqa: BLE001
                    log(f"{j['name']} {j['fmt']} ОШИБКА: {str(e)[-300:]}\n{traceback.format_exc()[-600:]}")
                    if "CUDA error" in str(e) or "CUDA out of memory" in str(e):
                        cl.unlink(missing_ok=True)
                        os._exit(3)                               # контекст видеокарты испорчен — новый процесс
            else:
                cl.unlink(missing_ok=True)                        # не вышло — отдать другим
            prog(f"2607 Яндекс 2: готово {j['name']}")

    ths = [threading.Thread(target=loop, args=(t,), daemon=True) for t in range(nth)]
    for k, th in enumerate(ths):
        th.start()
        time.sleep(1.5)
    for th in ths:
        th.join()
    prog("2607 Яндекс 2: воркер закончил")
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
    if a[0] == "prep":
        prep()
    elif a[0] == "plan":
        plan()
    elif a[0] == "tracks":
        check_tracks()
    elif a[0] == "run":
        sys.exit(run(int(a[a.index("--procs") + 1]) if "--procs" in a else 2))
    elif a[0] == "worker":
        sys.exit(worker(a[1]))
