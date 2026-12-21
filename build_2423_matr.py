#!/usr/bin/env python3
"""POST-2423 Матрёшка: 100 смешных нарезок до 15 с — без промокода, без рекламы, без названия игры.

Формат — как сдавали клиенту 17.12 «арест» и «угнали» (output/_work/matr_v2/make_story.py + make_v2f.py):
  _1  — история целиком: причина → действие → панчлайн (джамп-каты по паузам в речи), окно 1:1 1080×1080 на y=460,
        караоке-субтитры (белые, текущее слово жёлтое), звук −14 LUFS. Конец — на самом смешном.
  _v2 — тот же момент: серый хук-флешфорвард фразой → перемотка → вспышка → история; окно во всю ширину, наезды через
        кусок, сверху белая плашка с контекстом (без спойлера и без названия игры).
Моменты — output/_work/2423/moments.json: {key, src: путь | "yt:ID", crop_x, pieces: [[t0, t1], ...],
  plate: [строка, строка], hook: [t0, t1] (время исходника), punch: t (наезд на панчлайн)}.

  python build_2423_matr.py --keys m01 m02     # тест
  python build_2423_matr.py --all --jobs 3
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
MV2 = ROOT / "output" / "_work" / "matr_v2"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(MV2))
sys.stdout.reconfigure(encoding="utf-8")
import make_story as MS  # noqa: E402
import make_v2d as D  # noqa: E402
import matreshka_rp as R  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "2423"
SEC = WORK / "sec"
OUT = ROOT / "output" / "2423_matreshka_100"
FPS, W, H, WY = 30, 1080, 1920, 460
MAX1, MAXV2 = 14.6, 14.6
D.GRAY = "hue=s=0,eq=contrast=1.12:brightness=0.06,noise=alls=9:allf=t,vignette=angle=PI/4.2"
D.FULL_AUDIO = True                    # 18.12: последнее слово договаривается и в v2
D.FLASH_PEAK = 0.9                     # 18.12: вспышка не чисто белая — иначе общий кадр у всех v2 (правило несхожести)
D.PLATE = "outline"                    # 19.12: без белой плашки (юзер 18.12) — белый текст с чёрной обводкой
P = D.B.P
_lock = threading.Lock()
_asr = None

MAT = [(r"\b(на|по|от|за|вы|у|до|об|)ху(й|я|ю|е|ё|и)\w*", "х*"), (r"\bпизд\w*", "п*"), (r"\bбля\w*", "бл*"),
       (r"\b(за|вы|у|на|от|по|до|раз|)(е|ё)б(а|у|и|л|ё|н)\w*", "*б*"), (r"\bсук(а|и|у|е)\b", "с*ка"),
       (r"\bпид(о|а)р\w*", "п*р"), (r"\bмуда(к|ч)\w*", "муд*к"), (r"\bгандон\w*", "г*н")]


def censor(s: str) -> str:
    for pat, rep in MAT:
        s = re.sub(pat, lambda m: m.group(0)[0] + "*" * max(1, len(m.group(0)) - 2) + m.group(0)[-1]
                   if len(m.group(0)) > 2 else rep, s, flags=re.I)
    return s


def log(*a):
    with _lock:
        print(*a, flush=True)


# ---------------- исходник ----------------
def source(m: dict) -> tuple[Path, float]:
    """Файл и сдвиг: время исходника t → время файла t - off. YouTube — только кусок вокруг момента."""
    s = m["src"]
    if not s.startswith("yt:"):
        return ROOT / s, 0.0
    vid = s[3:]
    full = WORK / "full" / f"{vid}.mp4"          # 18.12: целый исходник (fetch_full.py) — время файла = время ролика
    if full.exists():
        return full, 0.0
    old2195 = ROOT / "downloads" / "2195" / "src" / f"{vid}.mp4"     # уже скачан для 2195 (целый ролик)
    if old2195.exists():
        return old2195, 0.0
    a = max(0.0, min(p[0] for p in m["pieces"]) - 4)
    b = max(p[1] for p in m["pieces"]) + 4
    if m.get("hook"):
        a, b = min(a, m["hook"][0] - 4), max(b, m["hook"][1] + 4)
    dst = SEC / f"{m['key']}_{vid}_{a:.0f}_{b:.0f}.mp4"
    if not dst.exists():
        SEC.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.stem + f"_tmp{os.getpid()}.mp4")
        for old in SEC.glob(dst.stem + "_tmp*"):
            old.unlink(missing_ok=True)
        subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f",
                        "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b", "--download-sections",
                        f"*{a:.2f}-{b:.2f}", "--force-keyframes-at-cuts", "--merge-output-format", "mp4", "-o", str(tmp),
                        f"https://www.youtube.com/watch?v={vid}"], check=True)
        tmp.rename(dst)
    off = a + align(dst, WORK / "aud", vid, a)
    return dst, off


def align(sec: Path, aud_dir: Path, vid: str, a: float) -> float:
    """Точный сдвиг куска по звуку полного аудио (поправка к a, ±2,5 с)."""
    full = next(iter(aud_dir.glob(f"{vid}.*")), None)
    if full is None:
        return 0.0

    def pcm(f, ss, d):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{d:.3f}", "-i", str(f), "-ac", "1", "-ar",
                            "8000", "-f", "f32le", "-"], capture_output=True).stdout
        return np.frombuffer(r, np.float32)
    x = pcm(sec, 1.0, 6.0)
    y = pcm(full, max(0, a - 2.5), 12.0)
    if len(x) < 1000 or len(y) < len(x):
        return 0.0
    c = np.correlate(y - y.mean(), x - x.mean(), "valid")
    k = int(np.argmax(c))
    return round(max(0, a - 2.5) + k / 8000 - a - 1.0, 3)


# ---------------- слова ----------------
def load_asr():
    """18.12: модель грузится в главном потоке ДО пула — импорт scipy/transformers в потоке зависал (загрузка DLL)."""
    global _asr
    if _asr is None:
        import torch
        from transformers import pipeline
        _asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", dtype=torch.float16,
                        device="cuda:0")


def words(f: Path, a: float, b: float) -> list[tuple[str, float, float]]:
    global _asr
    with _lock:
        if _asr is None:
            load_asr()
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(f), "-vn", "-ac", "1",
                              "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw, np.float32).copy()
        r = _asr({"raw": x, "sampling_rate": 16000}, return_timestamps="word", generate_kwargs={"language": "ru", "max_new_tokens": 120, "no_repeat_ngram_size": 6, "temperature": 0.0})
    out = []
    for c in r["chunks"]:
        s, e = c["timestamp"]
        t = c["text"].strip()
        if t:
            out.append((t, a + (s or 0), a + (e if e is not None else (s or 0) + 0.3)))
    return out


_VTT: dict = {}


def vtt_words(v: Path) -> list[tuple[float, str]]:
    """Слова автосубтитров YouTube (ru-orig) с временем начала; без [смех]/[музыка]/>>."""
    if v in _VTT:
        return _VTT[v]

    def ts(x):
        h, m, sec = x.split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)
    out = []
    for blk in v.read_text(encoding="utf-8", errors="replace").split("\n\n"):
        mm = re.search(r"(\d+:\d+:\d+\.\d+) --> ", blk)
        if not mm:
            continue
        t0 = ts(mm.group(1))
        for ln in blk[mm.end():].splitlines():
            if "<c>" not in ln:
                continue
            first = re.sub(r"</?c[^>]*>", "", re.split(r"<\d+:\d+:\d+\.\d+>", ln)[0]).strip()
            if first:
                out.append((t0, first))
            for tm, w in re.findall(r"<(\d+:\d+:\d+\.\d+)><c>([^<]*)</c>", ln):
                if w.strip():
                    out.append((ts(tm), w.strip()))
    res = []
    for t, w in out:
        for x in w.replace("&gt;&gt;", " ").split():
            if not x.startswith("["):
                res.append((t, x))
    res.sort()
    _VTT[v] = res
    return res


def piece_words(key: str, k: int, f: Path, a: float, b: float) -> list[tuple[str, float, float]]:
    """Слова куска: кэш words/<key>_p<k>.json + ручные правки текста subfix.json {key: {"k": [слово, ...]}} —
    список той же длины, "" — слово убрать (18.12: распознавание путает «перехотел» → «переходил»)."""
    cf = WORK / "words" / f"{key}_p{k}.json"
    vtt = WORK / "subs" / f"{f.stem}.ru-orig.vtt"
    if cf.exists():
        wa = [tuple(w) for w in json.loads(cf.read_text(encoding="utf-8"))]
    elif vtt.exists():          # 18.12: пословные автосубтитры YouTube — мгновенно и без видеопамяти (whisper брал 6–7 ГБ)
        ws = [w for w in vtt_words(vtt) if a - 1 <= w[0] <= b + 1]
        wa = [(t, s0, min(ws[i + 1][0] if i + 1 < len(ws) else s0 + 0.5, s0 + 0.8))
              for i, (s0, t) in enumerate(ws)]
        wa = [w for w in wa if a <= w[1] <= b]
        cf.parent.mkdir(exist_ok=True)
        cf.write_text(json.dumps(wa, ensure_ascii=False), encoding="utf-8")
    else:
        wa = words(f, a, b)
        cf.parent.mkdir(exist_ok=True)
        cf.write_text(json.dumps(wa, ensure_ascii=False), encoding="utf-8")
    fx = WORK / "subfix.json"
    fix = (json.loads(fx.read_text(encoding="utf-8")).get(key) or {}).get(str(k)) if fx.exists() else None
    if fix and len(fix) == len(wa):
        wa = [(t, s0, e0) for t, (_, s0, e0) in zip(fix, wa) if t.strip()]
    elif fix:
        log(key, f"правка p{k}: {len(fix)} слов вместо {len(wa)} — не применена")
    return wa


def phrases(ws: list[tuple[str, float, float]]) -> list[tuple[str, list[float], float]]:
    """Слова → фразы для караоке: ≤ 4 слов / 24 знаков, разрыв на паузе > 0,3 с и после знака препинания."""
    res, cur = [], []
    for i, (t, s, e) in enumerate(ws):
        if cur and (s - cur[-1][2] > 0.3 or len(cur) >= 4 or sum(len(w[0]) + 1 for w in cur) + len(t) > 24
                    or (re.search(r"[.?!…]$", cur[-1][0]) and len(cur) >= 1) or (cur[-1][0].endswith(",") and len(cur) >= 2)):
            res.append(cur)
            cur = []
        cur.append((t, s, e))
    if cur:
        res.append(cur)
    return [(low(censor(" ".join(w[0] for w in p))), [w[1] for w in p], p[-1][2]) for p in res]


def low(t: str) -> str:
    """19.12: строчные, но аббревиатуры латиницей (NPC, GTA) — как есть: «npc» читается как «прс»."""
    return " ".join(w if re.fullmatch(r"[A-Z]{2,}[^A-Za-z]*", w) else w.lower() for w in t.split(" "))


# ---------------- 18.12 (юзер): «конец режется — не успевает сказать», «25-е кадры», «фризы» ----------------
TAIL = 1.0          # после последнего слова — реакция (с)
MERGE_GAP = 1.5     # пропуск меньше — кусок не режем, видео идёт сплошняком (мелкий джамп-кат выглядит как сбой)
MIN_SEG = 0.7       # обрывок между склейками исходника короче — «25-й кадр», выкидываем
DUP, MOV = 0.3, 0.6  # повтор кадра посреди движения (разница 96×96 серым) → промежуточный кадр по оптическому потоку


def rng_words(key: str, f: Path, a: float, b: float) -> list[tuple[str, float, float]]:
    """Слова [a, b] времени файла: автосубтитры YouTube (мгновенно) или whisper (кэш по диапазону).
    Правки текста — subfix.json {key: {"слово": "замена" | ""}}."""
    vtt = WORK / "subs" / f"{f.stem}.ru-orig.vtt"
    if vtt.exists():
        ws = vtt_words(vtt)
        out = []
        for i, (s0, t) in enumerate(ws):
            if a - 1 <= s0 <= b:
                nx = ws[i + 1][0] if i + 1 < len(ws) else s0 + 1.0
                out.append((t, s0, min(nx, s0 + min(0.8, max(0.28, 0.06 * len(t) + 0.12)))))
        wa = [w for w in out if a <= w[1] <= b]
    else:
        cf = WORK / "words" / f"{f.stem}_{a:.1f}_{b:.1f}.json"
        if cf.exists():
            wa = [tuple(w) for w in json.loads(cf.read_text(encoding="utf-8"))]
        else:
            wa = words(f, a, b)
            cf.parent.mkdir(exist_ok=True)
            cf.write_text(json.dumps(wa, ensure_ascii=False), encoding="utf-8")
    fx = WORK / "subfix.json"
    fix = json.loads(fx.read_text(encoding="utf-8")).get(key) if fx.exists() else None
    if isinstance(fix, dict):
        wa = [(fix.get(t, t), s0, e0) for t, s0, e0 in wa]
        wa = [w for w in wa if w[0].strip()]
    return wa


def src_cuts(f: Path, a: float, b: float) -> list[float]:
    """Склейки монтажа внутри [a, b] исходника: время первого кадра после склейки."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, a):.3f}", "-i", str(f), "-t", f"{b - a:.3f}", "-vf",
                          f"fps={FPS},scale=64:36:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    X = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64).astype(np.float32)
    if len(X) < 3:
        return []
    d = np.abs(np.diff(X, axis=0)).mean((1, 2))
    cuts = []
    for i in range(len(d)):
        loc = np.concatenate([d[max(0, i - 5):i], d[i + 1:i + 6]])
        med = float(np.median(loc)) if len(loc) else 0.0
        if d[i] > 18 and d[i] > 3.5 * max(med, 2.0):
            cuts.append(a + (i + 1) / FPS)
    return cuts


BAN = re.compile(r"матр|matr", re.I)       # название игры в речи — конец до него
SENT = re.compile(r"[.?!…]$")


def end_plan(Wd: list, b0: float, lo: float) -> float:
    """Конец истории: ищем конец фразы (точка/?/! или пауза ≥ 0,8 с) в [план; план + 3 с] → + реакция до TAIL,
    но не залезая в следующее слово. Нет такого (речь сплошная, без знаков) — режем ровно перед словом, ближайшим
    к плану: последнее слово целиком, следующее не начато."""
    idx = [j for j, w in enumerate(Wd) if w[1] < b0 - 0.25]   # слово, начатое в последние 0,25 с, — не наше
    if not idx:
        return b0 + 0.4
    gap = lambda j: (Wd[j + 1][1] - Wd[j][2]) if j + 1 < len(Wd) else 9.0  # noqa: E731
    nxt_ban = lambda j: j + 1 < len(Wd) and bool(BAN.search(Wd[j + 1][0]))  # noqa: E731
    j = idx[-1]
    while j < len(Wd) and Wd[j][1] <= b0 + 3.0:
        if SENT.search(Wd[j][0]) or gap(j) >= 0.8 or nxt_ban(j):
            e = Wd[j][2] + min(TAIL, max(0.0, gap(j) - 0.08))
            e = max(b0, e) if not nxt_ban(j) else e
            if j + 1 < len(Wd):
                e = min(e, Wd[j + 1][1] - 0.06)
            return e
        j += 1
    cands = [w[1] - 0.06 for w in Wd if w[1] - 0.06 >= lo and abs(w[1] - b0) < 1.5]
    return min(cands, key=lambda t: abs(t - b0)) if cands else b0


def gap_at(f: Path, t: float, lo: float, hi: float) -> float:
    """18.12 (юзер: «последние слова не договариваются»): время слов из автосубтитров YouTube раньше звука на 0,2–0,3 с.
    Точка реза — по звуку: самое тихое место голоса (250–3500 Гц, окно 30 мс) в [t+lo, t+hi]."""
    a = max(0.0, t + lo)
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{hi - lo + 0.03:.3f}", "-i", str(f),
                                      "-vn", "-ac", "1", "-ar", "16000", "-af", "highpass=f=250,lowpass=f=3500", "-f",
                                      "f32le", "-"], capture_output=True).stdout, np.float32)
    hop, win = 160, 480
    n = (len(x) - win) // hop
    if n < 3:
        return t
    e = np.array([np.sqrt((x[i * hop:i * hop + win] ** 2).mean()) for i in range(n)])
    db = 20 * np.log10(e + 1e-6)
    k = int(np.argmin(db))
    return round(a + (k * hop + win / 2) / 16000, 3)


def plan_pieces(m: dict, f: Path, off: float) -> tuple[list[list[float]], list]:
    """Куски истории (время файла): слово не режем пополам; конец — фраза договорена + реакция TAIL; близкие куски
    сливаем; обрывки у склеек исходника (< MIN_SEG) выкидываем."""
    key = m["key"]
    P = [[t0 - off, t1 - off] for t0, t1 in m["pieces"]]
    Wd = rng_words(key, f, max(0.0, P[0][0] - 3), P[-1][1] + 5)

    def inword(t):
        return next((w for w in Wd if w[1] < t < w[2]), None)

    for p_ in P:
        if (w := inword(p_[0])) and p_[0] - w[1] < 0.5:
            p_[0] = w[1] - 0.08
        if w := inword(p_[1]):                      # слово только началось — режем перед ним, иначе — договариваем
            p_[1] = w[1] - 0.06 if p_[1] - w[1] < 0.25 else w[2] + 0.12
    # конец: фраза договорена (точка/пауза) + реакция; иначе — ровно перед словом, ближайшим к плану (не обрезать слово)
    a, b = P[-1]
    pend = b
    pu = m.get("punch")
    b = end_plan(Wd, b, (pu - off + 0.5) if pu else a + 0.5)
    pend = b - TAIL
    P[-1][1] = b
    # слить близкие
    tot = lambda Q: sum(q[1] - q[0] for q in Q)  # noqa: E731
    i = 0
    while i + 1 < len(P):
        gap = P[i + 1][0] - P[i][1]
        if gap < MERGE_GAP and tot(P) + max(0.0, gap) <= MAX1 - 0.3:
            P[i][1] = max(P[i][1], P[i + 1][1])
            del P[i + 1]
        else:
            i += 1
    # звук: границы в тихую точку (до склеек — склейки ставятся точно)
    for k, p_ in enumerate(P):
        p_[0] = gap_at(f, p_[0], -0.2, 0.12)
        if k == len(P) - 1:
            # конец: если дальше сразу речь — рез в настоящей паузе между словами (слова YouTube раньше звука),
            # если пауза длинная — остаёмся в ней
            nx = next((w for w in Wd if w[1] > p_[1] - 0.06), None)
            p_[1] = gap_at(f, p_[1], -0.1, 0.45) if nx and nx[1] - p_[1] < 0.3 else gap_at(f, p_[1], -0.25, 0.1)
        else:
            p_[1] = gap_at(f, p_[1], -0.1, 0.35)
    # склейки исходника: обрывки < MIN_SEG — вон; после конца фразы склейка — конец на ней
    m1 = 1.5 / FPS
    Q = []
    for k, (a, b) in enumerate(P):
        cs = src_cuts(f, a, b)
        vend = None
        if k == len(P) - 1:
            after = [c for c in cs if pend + 0.3 < c < b - 0.5]      # склейка в тихом хвосте — конец на ней
            if after:
                b = after[0] - m1
            late = [c for c in cs if b - 0.5 <= c < b]               # склейка под последним словом (монтаж L-cut)
            if late:
                if b - (late[0] - m1) <= 0.45:                       # слово договаривается на последнем кадре
                    vend = late[0] - m1
                else:                                                # иначе — конец в паузе до склейки
                    b = gap_at(f, late[0] - m1, -0.6, 0.0)
            cs = [c for c in cs if c < (vend or b)]
        edges = [a] + cs + [b]
        segs = [[edges[i], edges[i + 1]] for i in range(len(edges) - 1)]
        segs = [sg for sg in segs if sg[1] - sg[0] >= m.get("min_seg", MIN_SEG)]   # 19.12: TikTok-монтаж — короткая реакция 0,5 с не обрывок
        if not segs:
            continue
        for sg in segs:                      # граница на склейке — с запасом в кадр, чтобы не взять чужой
            if sg[0] in cs:
                sg[0] += m1
            if sg[1] in cs:
                sg[1] -= m1
        cur = segs[0]
        for sg in segs[1:]:
            if abs(sg[0] - m1 - (cur[1] + m1)) < 1e-6:   # соседние сегменты (склейка внутри) — оставляем одним куском
                cur[1] = sg[1]
            else:
                Q.append(cur)
                cur = sg
        if vend is not None and abs(cur[1] - b) < 1e-6:
            cur = [cur[0], b, vend]
        Q.append(cur)
        if len(cs) and len(segs) < len(edges) - 1:
            log(key, f"кусок {k}: склейки исходника {[round(c, 2) for c in cs]} — обрывки убраны")
    # 19.12: короткий клип (TikTok) — конец не дальше последнего кадра файла (иначе повтор последнего кадра = «фриз»)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                               capture_output=True, text=True).stdout.strip() or 1e9)
    lim = dur - 3 / FPS
    if Q and Q[-1][1] > lim:
        Q[-1][1] = lim
        if len(Q[-1]) > 2:
            Q[-1][2] = min(Q[-1][2], lim)
        log(key, f"конец по длине файла: {lim:.2f}")
    # длина: не больше MAX1 — укорачиваем начало
    over = tot(Q) - (MAX1 - 0.1)
    if over > 0:
        Q[0][0] += over
        w = next((w for w in Wd if w[1] >= Q[0][0] - 0.05), None)
        if w and w[1] - Q[0][0] < 0.6 and w[1] - 0.08 < Q[0][1]:
            Q[0][0] = max(Q[0][0], w[1] - 0.08)
        log(key, f"длина: начало укорочено на {over:.2f} с")
    return Q, Wd


_DIS = threading.local()


def interp(A: np.ndarray, B: np.ndarray, t: float) -> np.ndarray:
    """Кадр между A и B в доле t по оптическому потоку (DIS, 1/4 размера) — вместо повтора кадра."""
    if not hasattr(_DIS, "o"):
        import cv2
        _DIS.o = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    import cv2
    h, w = A.shape[:2]
    s = 4
    ga = cv2.cvtColor(cv2.resize(A, (w // s, h // s), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    gb = cv2.cvtColor(cv2.resize(B, (w // s, h // s), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    fab = cv2.resize(_DIS.o.calc(ga, gb, None), (w, h)) * s
    fba = cv2.resize(_DIS.o.calc(gb, ga, None), (w, h)) * s
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    wa = cv2.remap(A, gx - t * fab[..., 0], gy - t * fab[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    wb = cv2.remap(B, gx - (1 - t) * fba[..., 0], gy - (1 - t) * fba[..., 1], cv2.INTER_LINEAR,
                   borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(wa, 1 - t, wb, t, 0)


def dejudder(V: np.ndarray) -> dict[int, np.ndarray]:
    """Повторы кадров посреди движения (стрим потерял кадр: стоит → прыжок) → промежуточные кадры. {кадр: новый}."""
    import cv2
    n = len(V)
    sm = np.stack([cv2.resize(cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY), (96, 96), interpolation=cv2.INTER_AREA)
                   for fr in V]).astype(np.float32)
    d = np.abs(np.diff(sm, axis=0)).mean((1, 2))          # d[i] = |кадр i+1 − кадр i|
    rep = {}
    i = 1
    while i < n - 1:
        if d[i - 1] < DUP:
            j = i
            while j + 1 < n - 1 and d[j] < DUP:
                j += 1
            L, A, Bi = j - i + 1, i - 1, j + 1
            before = d[i - 2] if i >= 2 else 0.0
            after = d[j] if j < len(d) else 0.0
            loc = [x for x in d[max(0, i - 6):i - 1]] + [x for x in d[j + 1:j + 6]]
            mot = max(before, float(np.median(loc)) if loc else 0.0)
            cut = after > 18 and after > 3.5 * max(mot, 2.0)          # склейка исходника — не смешивать сцены
            if Bi < n and L <= 3 and before > MOV and after > MOV and not cut:
                for q in range(1, L + 1):
                    rep[A + q] = interp(V[A], V[Bi], q / (L + 1))
            i = j + 1
        else:
            i += 1
    return rep


def piece_file2(key: str, k: int, f: Path, crop, a: float, b: float, last: bool,
                vend: float | None = None) -> tuple[Path, int, int, int]:
    """Кусок 1080×1080: распаковка на видеокарте (кроп+масштаб в cuvid) → кадры в памяти → починка повторов → NVENC.
    vend — картинка кончается раньше звука (склейка исходника под последним словом): последний кадр держим ≤ 0,45 с."""
    ntot = round((b - a) * FPS)
    n = round(((vend if vend is not None else b) - a) * FPS)
    dest = WORK / "story" / key / f"p{k}.mov"
    dest.parent.mkdir(parents=True, exist_ok=True)
    x, y, w, h = crop
    pre = ""
    try:
        vin = G.gpu_input(f, crop=(x, y, w, h), resize=(1080, 1080), ss=a)
    except ValueError:
        vin = ["-hwaccel", "cuda", "-ss", f"{a:.3f}", "-i", str(f)]
        pre = f"crop={w}:{h}:{x}:{y},scale=1080:1080:flags=lanczos,"
    raw = subprocess.run(["ffmpeg", "-v", "error", *vin, "-t", f"{n / FPS + 0.5:.3f}", "-vf",
                          f"{pre}fps={FPS},trim=end_frame={n},format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    V = np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1080, 3)
    ntot += len(V) - n
    n = len(V)
    rep = dejudder(V)
    d = ntot / FPS
    fo = 0.08 if last else 0.03
    pr = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1080", "-r",
                           str(FPS), "-i", "-", "-ss", f"{a:.3f}", "-t", f"{d + 0.5:.3f}", "-i", str(f), "-filter_complex",
                           f"[0:v]setsar=1,format=yuv420p[v];[1:a]aresample=48000,asetpts=PTS-STARTPTS,atrim=0:{d:.4f},"
                           f"afade=t=in:d=0.025,afade=t=out:st={d - fo:.4f}:d={fo},apad,atrim=0:{d:.4f}[a]",
                           "-map", "[v]", "-map", "[a]", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "16",
                           "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(dest)], stdin=subprocess.PIPE)
    for i in range(ntot):
        pr.stdin.write((rep.get(min(i, n - 1), V[min(i, n - 1)])).tobytes())
    pr.stdin.close()
    if pr.wait():
        raise RuntimeError(f"{key} p{k}: ffmpeg {pr.returncode}")
    return dest, ntot, len(rep), n


# ---------------- история (_1) ----------------
def story(m: dict, f: Path, off: float) -> dict:
    key = m["key"]
    d = WORK / "story" / key
    d.mkdir(parents=True, exist_ok=True)
    MS.WORK = WORK / "story"
    sw = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                             "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip().split(",")[1])
    sx = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width",
                             "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip())
    side = sw
    cx = m.get("crop_x")
    x = (sx - side) // 2 if cx is None else int(cx)
    x -= x % 2
    crop = (x, 0, side - side % 2, side - side % 2)
    if m.get("rect"):                 # 19.12: клипы TikTok — вертикальные / с полями: квадрат внутри области картинки
        rx, ry, rw, rh = m["rect"]
        side = min(rw, rh) - min(rw, rh) % 2
        x = rx + (rw - side) // 2 if cx is None else int(cx)
        y = ry + (rh - side) // 2
        crop = (x - x % 2, y - y % 2, side, side)
    files, items, bounds, t_out = [], [], [], 0.0
    srcp = []
    P, Wd = plan_pieces(m, f, off)
    nfix = 0
    for k, pc in enumerate(P):
        a, b = pc[0], pc[1]
        ve = pc[2] if len(pc) > 2 else None
        srcp.append((a + off, (ve if ve is not None else b) + off))
        pf, n, fx, nv = piece_file2(key, k, f, crop, a, b, last=k == len(P) - 1, vend=ve)
        nfix += fx
        files.append(pf)
        f0 = round(t_out * FPS)
        bounds.append((f0, f0 + nv))                 # кадры, сверяемые с исходником (без удержания в конце)
        ws = [w for w in Wd if a - 0.05 <= w[1] < b - 0.05]
        for txt, starts, end in phrases(ws):
            st = [max(0.0, s - a) + t_out for s in starts]
            items.append([st[0], min(end - a, b - a) + t_out, txt, st, t_out + n / FPS])
        t_out += n / FPS
    log(key, "куски", [tuple(round(x, 2) for x in pc) for pc in P], f"{t_out:.1f} с, починено повторов: {nfix}")
    nf = round(t_out * FPS)
    total = nf / FPS
    seq = []
    for i, (s, e, txt, st, pe) in enumerate(items):
        nxt = items[i + 1][0] if i + 1 < len(items) else total
        e2 = min(max(e + 0.35, s + 0.5), nxt, pe)
        px = MS.SUB_PX
        while True:
            imgs = MS.karaoke_590(txt, MS.SUB_CY, px)
            bb = imgs[0].getchannel("A").getbbox()
            if bb[2] - bb[0] <= 590 or px <= 54:
                break
            px -= 4
        if len(imgs) != len(st):
            st = (st + [st[-1]] * len(imgs))[:len(imgs)]
        fr = [round(w * FPS) for w in st] + [min(round(e2 * FPS), round(pe * FPS))]
        for j, im in enumerate(imgs):
            seq.append((fr[j], max(fr[j + 1], fr[j] + 1) if j + 1 < len(imgs) else fr[j + 1], im))
    blank = d / "blank.png"
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
    sq = d / "seq"
    shutil.rmtree(sq, ignore_errors=True)
    sq.mkdir()
    per = [blank] * nf
    for i, (fs, fe, im) in enumerate(seq):
        if fe <= fs:
            continue
        p = d / f"s{i:03d}.png"
        if bad := R.check_overlay(im):
            raise SystemExit(f"{key}: субтитр вне безопасной зоны: {bad}")
        im.save(p, compress_level=1)
        for q in range(fs, min(fe, nf)):
            per[q] = p
    for q, p in enumerate(per):
        os.link(p, sq / f"f_{q:04d}.png")
    n = len(files)
    fc = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca];"
    fc += f"[cv]pad={W}:{H}:0:{WY}:black,format=yuv420p[b0];[{n}:v]format=rgba[sb];"
    # 18.12: loudnorm съедал последние ~0,1 с звука (кусок < 100 мс) — «последнее слово не договаривается»:
    # тишина после, потом рез ровно по длине картинки
    fc += (f"[b0][sb]overlay=0:0:eof_action=pass,trim=end_frame={nf},format=yuv420p[v];"
           "[ca]apad=pad_dur=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,"
           f"aresample=48000,asetpts=N/SR/TB,atrim=end_sample={round(nf / FPS * 48000)}[a]")   # по отсчётам: время после loudnorm сдвинуто
    out = d / f"story_{key}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for pf in files:
        cmd += ["-i", str(pf)]
    cmd += ["-framerate", str(FPS), "-i", str(sq / "f_%04d.png"), "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
            "-r", str(FPS), "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(out)]
    subprocess.run(cmd, check=True)
    return dict(out=out, bounds=bounds, nf=nf, items=items, off=off, src_pieces=srcp, crop=crop)


def to_frame(m: dict, st: dict, t: float) -> int:
    """Время исходника → кадр истории (через куски)."""
    for (t0, t1), (a, b) in zip(st["src_pieces"], st["bounds"]):
        if t0 - 0.4 <= t <= t1 + 0.4:
            return min(b - 1, max(a, a + round((t - t0) * FPS)))
    # 18.12: границы кусков сдвинулись по словам — берём ближайший кусок (хук/панч чуть за краем)
    k = min(range(len(st["bounds"])), key=lambda i: min(abs(t - st["src_pieces"][i][0]), abs(t - st["src_pieces"][i][1])))
    (t0, t1), (a, b) = st["src_pieces"][k], st["bounds"][k]
    if min(abs(t - t0), abs(t - t1)) > 3.0:
        raise ValueError(f"{m['key']}: {t} вне кусков")
    return min(b - 1, max(a, a + round((min(max(t, t0), t1) - t0) * FPS)))


def v2(m: dict, st: dict) -> Path:
    key = m["key"]
    D.HERE = WORK / "v2"
    D.HERE.mkdir(exist_ok=True)
    bd = st["bounds"]
    if m.get("hook"):
        h0, h1 = to_frame(m, st, m["hook"][0]), to_frame(m, st, m["hook"][1])
    else:                                    # по умолчанию — первая фраза последнего куска
        h0, h1 = bd[-1][0], min(bd[-1][1], bd[-1][0] + 60)
    hmax = int(MAXV2 * FPS) - 10 - st["nf"]                  # хук + перемотка 10 кадров + история ≤ 14,6 с
    if hmax < 30:
        raise ValueError(f"{key}: история {st['nf'] / FPS:.1f} с — для v2 с хуком не помещается в 14,6 с")
    h1 = min(h1, h0 + min(75, hmax))
    seg = []
    for i, (a, b) in enumerate(bd):
        seg.append((a, b, P if i % 2 else 1.0))
    if m.get("punch") is not None:
        pf = to_frame(m, st, m["punch"])
        a, b, z = seg[-1]
        if a < pf < b - 6:
            seg[-1:] = [(a, pf, 1.0 if z == P else z), (pf, b, P)]
    seg[-1] = (seg[-1][0], None, seg[-1][2])
    return D.make_hook(key, st["out"], wy_src=WY, wy=340, lines=m["plate"], tag=None, hook=(h0, h1), hz=1.0, seg=seg)


def frame_check(st: dict, f: Path, crop) -> list[int]:
    """Покадровая сверка истории с исходником (CLAUDE.md): кадр i истории = кадр исходника по плану кусков.
    Сравниваем верх окна (над субтитрами) 48×24; кадр «сдвинут», если соседний кадр исходника ближе ожидаемого
    заметно (повторы самого исходника — не ошибка: у них разница ≈ 0 с обоих)."""
    x, y, w, h = crop
    vf = f"crop={w}:{int(h * 0.42)}:{x}:{y},scale=48:24:flags=area,format=gray"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(st["out"]), "-vf",
                          f"crop=1080:{int(1080 * 0.42)}:0:{WY},scale=48:24:flags=area,format=gray", "-fps_mode",
                          "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    S = np.frombuffer(raw, np.uint8).reshape(-1, 24, 48).astype(np.float32)
    bad = []
    for (t0, t1), (a, b) in zip(st["src_pieces"], st["bounds"]):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t0 - 2 / FPS):.3f}", "-i", str(f), "-t",
                              f"{t1 - t0 + 6 / FPS:.3f}", "-vf", f"fps={FPS}," + vf, "-fps_mode", "passthrough", "-f",
                              "rawvideo", "-"], capture_output=True).stdout
        Q = np.frombuffer(raw, np.uint8).reshape(-1, 24, 48).astype(np.float32)
        sh = 2 if t0 >= 2 / FPS else round(t0 * FPS)       # кадров до начала куска в Q
        # точное начало куска в Q: лучший сдвиг по первым кадрам (ss у декодера ± кадр)
        best = min(range(max(0, sh - 2), sh + 3), key=lambda o: np.mean([np.abs(S[a + j] - Q[o + j]).mean()
                                                                       for j in range(min(8, b - a)) if o + j < len(Q)]))
        for j in range(b - a):
            if best + j + 1 >= len(Q) or a + j >= len(S):
                break
            e = np.abs(S[a + j] - Q[best + j]).mean()
            nb = min(np.abs(S[a + j] - Q[best + j + d]).mean() for d in (-1, 1) if 0 <= best + j + d < len(Q))
            if e > 6 and nb < e * 0.5:
                bad.append(a + j)
    return bad


def check(p: Path, want_max: float, src_ok: bool = False) -> str:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                        "-of", "json", str(p)], capture_output=True, text=True)
    j = json.loads(r.stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    dur = float(j["format"]["duration"])
    errs = []
    if (v["width"], v["height"]) != (1080, 1920) or v["r_frame_rate"] != "30/1":
        errs.append(f"формат {v['width']}x{v['height']} {v['r_frame_rate']}")
    if dur > want_max + 0.05:
        errs.append(f"длина {dur:.2f} > {want_max}")
    lu = subprocess.run(["ffmpeg", "-v", "info", "-i", str(p), "-af", "ebur128", "-f", "null", "-"], capture_output=True,
                        text=True).stderr
    mI = re.findall(r"I:\s+(-?[\d.]+) LUFS", lu)
    if mI and not (-17 <= float(mI[-1]) <= -12):
        errs.append(f"громкость {mI[-1]} LUFS")
    bad = G.bad_frames(p)
    if src_ok:            # повторы — из исходника (стрим с пропусками), сверка с исходником уже прошла: ловим только пустые
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt",
                              "rgb24", "-"], capture_output=True).stdout
        mm = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.int16).mean(axis=(1, 2))
        bad = [i for i, (r_, g_, b_) in enumerate(mm) if (g_ > 50 and r_ < 12 and b_ < 12) or (r_ + g_ + b_) / 3 < 8]
    if bad:
        errs.append(f"кадры {bad[:5]}")
    return "; ".join(errs)


def one(m: dict, idx: int, dest: Path) -> list[str]:
    f, off = source(m)
    st = story(m, f, off)
    dur1 = st["nf"] / FPS
    if dur1 > MAX1:
        raise ValueError(f"{m['key']}: история {dur1:.1f} с > {MAX1}")
    res = []
    if "look" in m:                                  # партия: один вид на момент (правило несхожести)
        sb = frame_check(st, f, st["crop"])
        if len(sb) > 2:
            raise ValueError(f"{m['key']}: история не совпала с исходником, кадры {sb[:8]}")
        fit = st["nf"] <= int(MAXV2 * FPS) - 10 - 30
        use_v2 = m["look"] == "v2" and bool(m.get("plate")) and fit
        out = dest / f"{m['out']}.mp4"
        shutil.copy2(v2(m, st) if use_v2 else st["out"], out)
        e = check(out, MAXV2 if use_v2 else MAX1, src_ok=True)
        if e:
            out.unlink()
            raise ValueError(f"{m['key']}: {e}")
        return [f"{out.name} {'хук+плашка' if use_v2 else 'история'} {dur1:.1f} с, сверка {len(sb)} ok"]
    o1 = dest / f"{m['key']}_1.mp4"
    shutil.copy2(st["out"], o1)
    e1 = check(o1, MAX1)
    res.append(f"{o1.name} {dur1:.1f} с {e1 or 'ok'}")
    if m.get("plate"):
        p2 = v2(m, st)
        o2 = dest / f"{m['key']}_v2.mp4"
        shutil.copy2(p2, o2)
        e2 = check(o2, MAXV2)
        res.append(f"{o2.name} {e2 or 'ok'}")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out", type=Path, default=WORK / "test")
    ap.add_argument("--moments", type=Path, default=WORK / "moments.json")
    ap.add_argument("--words-only", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="не качать недостающие исходники (качает другой процесс)")
    a = ap.parse_args()
    ms = json.loads(a.moments.read_text(encoding="utf-8"))
    if a.keys:
        ms = [m for m in ms if m["key"] in a.keys]
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = [(m, 2 * i + 1) for i, m in enumerate(ms)]
    have = lambda v: (WORK / "full" / f"{v}.mp4").exists() or (ROOT / "downloads/2195/src" / f"{v}.mp4").exists()  # noqa: E731
    need = sorted({m["src"][3:] for m in ms if m["src"].startswith("yt:") and not have(m["src"][3:])})
    if need and not a.no_fetch:                          # 18.12: целые исходники штатным загрузчиком (куски → 403)
        subprocess.run([sys.executable, "-X", "utf8", str(WORK / "fetch_full.py"), *need])
    ms = [m for m in ms if not m["src"].startswith("yt:") or have(m["src"][3:])]
    jobs = [(m, 2 * i + 1) for i, m in enumerate(ms)]
    log("исходники есть для моментов:", len(ms))
    # 18.12: слова — отдельным проходом в главном потоке, потом модель выгружается: whisper в пуле держал ~6 ГБ видеопамяти
    need_w = []
    for m in ms:                                 # whisper — только где нет автосубтитров YouTube (кэш по диапазону)
        f, off = source(m)
        t0, t1 = max(0.0, m["pieces"][0][0] - off - 3), m["pieces"][-1][1] - off + 5
        if not (WORK / "subs" / f"{f.stem}.ru-orig.vtt").exists() and \
                not (WORK / "words" / f"{f.stem}_{t0:.1f}_{t1:.1f}.json").exists():
            need_w.append((m, f, t0, t1))
    if need_w:
        for m, f, t0, t1 in need_w:
            rng_words(m["key"], f, t0, t1)
        global _asr
        _asr = None
        import gc
        import torch
        gc.collect()
        torch.cuda.empty_cache()
        log("слова готовы, модель выгружена:", len(need_w))
    if a.words_only:                                     # только слова (для вычитки субтитров), без сборки
        for m in ms:
            f, off = source(m)
            for k, (t0, t1) in enumerate(m["pieces"]):
                piece_words(m["key"], k, f, max(0.0, t0 - off - 0.6), t1 - off + 1.2)
            log(m["key"], "слова есть")
        return 0
    import make_v2d  # noqa: F401  — тяжёлые модули тоже в главном потоке
    with ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(one, m, i, a.out): m["key"] for m, i in jobs}
        for fu, k in futs.items():
            try:
                for line in fu.result():
                    log(k, line)
            except Exception as e:  # noqa: BLE001
                log(k, "ОШИБКА", str(e)[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
