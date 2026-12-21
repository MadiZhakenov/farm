#!/usr/bin/env python3
"""Inspoy «can do WHAT?» — 6 с по рефу @simply.mealplan: реакция-шок 2,5 с → Inspoy в руке, палец выбирает функцию 3,5 с.

Сверху на весь ролик — тёмная полоса с белым текстом (как подпись в рефе), текст ТЗ дословно, переносы по смыслу.
Реакции — Drive клиента (7 клипов), приложение — его же записи «в руке» (Option 4/4(1)/6/7/8/8b/9, Brief demo 3).
Звук: живой звук реакции (вздох, «oh my god») + тихий трек без Content ID, тапы из записи приложения.

  python build_inspoy_what.py --test           # тесты → output/inspoy_what/test (+ страница проверки)
  python build_inspoy_what.py --batch -n 300   # партия (только после «да» юзера)
Исходники: downloads/inspoy_what/px/*.mp4 — 1080×1920 30 к/с прокси (make_px.py).
"""
from __future__ import annotations

import argparse
import functools
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

PX = ROOT / "downloads" / "inspoy_what" / "px"
WORK = ROOT / "output" / "_work" / "inspoy_what"
OUT = ROOT / "output" / "inspoy_what"
FPS, W, H = 30, 1080, 1920
NR, NA = 75, 105                      # 2,5 с реакции + 3,5 с приложения = 6 с
EMOJI = ROOT / "assets" / "emoji_apple_64"
FONT = ROOT / "fonts" / "inter" / "Inter-Medium.ttf"
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["funk_503900.mp3", "house_538759.mp3", "hiphop_525029.mp3", "funk_527077.mp3", "house_614889.mp3",
          "funk_614901.mp3", "house_618587.mp3", "hiphop90s_617537.mp3", "lofi_568156.mp3"]
COUNTS = {"TT": 750, "YT": 750, "IG": 50}
FOLDER = {"TT": "inspoy_what_1_TT_750", "YT": "inspoy_what_1_YT_750", "IG": "inspoy_what_1_INSTA_50"}
# ID POST-2133: в конце партии inspoy_what_run.py переименовывает в 2133_inspoy_{TT,YT}_750 / 2133_inspoy_INSTA_50

TEXTS = [  # ТЗ дословно; « / » — только перенос строки по смыслу (в тексте его нет)
    "Inspoy can do WHAT?",
    "Inspoy can do WHAT? / wait because i was genuinely / about to close it / and then THIS came up",
    "wdym this was on Inspoy / the whole time / and none of you thought to tell me 😭",
    "Inspoy can do WHAT? / i opened it out of curiosity / and immediately had to send this / to the group chat",
    "i opened Inspoy for like two seconds / and went “wait, go back. / did you see that too?”",
    "somebody said “just try Inspoy” / with zero context. / okay so why did you leave / THIS part out",
    "wait… Inspoy does this too? / i literally closed it and opened it again / to make sure i saw that right",
    "the way i said “yeah okay show me” / and then grabbed the phone / the second Inspoy did THIS 😭",
    "my friend said / “you’re gonna love this part” / when she opened Inspoy. / i hate when she’s right / in under ten seconds",
    "Inspoy can do WHAT? / i was gonna explain it to my friend / and then i just turned / my phone around",
    "i thought everyone / was being dramatic about Inspoy. / anyway this is the exact second / i stopped talking",
    "tell me why my friend opened Inspoy, / showed me THIS / and then tried to take her phone back / like we were done",
    "i need you to see what came up / on Inspoy because “wait hold on” / was genuinely / the only thing i could say",
]

# реакция: (прокси, начало шока, глаза — нижняя граница полосы не ниже, px) — окна по листам 4 к/с
REACT = [
    ("r2", 6.40, 600),   # тёмные волосы, закрывает рот рукой, глаза круглые
    ("r7", 0.25, 560),   # парень у ноутбука, руки на щеках
    ("r4", 0.25, 560),   # пучок, розовый топ, рот «о»
    ("r3", 1.50, 700),   # геймерша, рот открыт
    ("r6", 0.25, 520),   # кудрявый у ноутбука, «ооо»
    ("r2", 0.50, 640),   # тёмные волосы, рот «о»
    ("r4", 3.60, 560),   # пучок, закрывает рот
    ("r1", 4.00, 470),   # кудрявый, «oh my god» (только короткие тексты)
    ("r3", 10.60, 700),  # геймерша, «чего?» в камеру
]
# приложение: (прокси, начало, зум, центр y доли) — палец тапает → появляется результат
APP = [
    ("o4", 1.90, 1.12, 0.52),    # фото обуви → «Start» → похожие пары
    ("o4b", 4.60, 1.10, 0.50),   # свитер из гардероба → образы с ним
    ("o6", 7.50, 1.12, 0.50),    # джинсы → тап → готовые образы
    ("o7", 7.60, 1.18, 0.52),    # сумка → «Start searching» → похожие сумки
    ("o8", 9.80, 1.05, 0.50),    # туфли → «How to style» → образы
    ("o8b", 8.60, 1.25, 0.52),   # сапоги → поиск → результаты
    ("o9", 8.00, 1.12, 0.52),    # рубашка → поиск → результаты, палец листает
    ("bd", 5.40, 1.05, 0.50),    # «Use this photo» → тап → Analyzing → отчёт с фото
    ("bd2", 8.10, 1.06, 0.50),   # «Start Analysis» → Analyzing → отчёт 68 % Match
    ("bd3", 7.60, 1.06, 0.50),   # «Start Analysis» → Analyzing → отчёт 60 % Match
    ("o3b", 18.90, 1.35, 0.50),  # гардероб → куртка → «How to style» → образы
    ("o1b", 21.40, 1.35, 0.50),  # образы появляются, палец листает
    ("o2b", 21.00, 1.35, 0.50),  # «How to style» → образы с футболкой
    ("o2", 48.90, 1.35, 0.55),   # поиск по фото футболки → результаты, палец листает
]

BAND_TOP = 236                       # верх полосы (рамка текста y ≥ 200)
TXT_W = 796                          # ширина текста (рамка x 140–940)
PX_FONT, LINE = 44, 57
WEAK = {"a", "an", "the", "to", "i", "my", "of", "and", "so", "for", "in", "on", "it", "what", "when", "you", "me", "was",
        "is", "like", "just", "then", "her", "she", "this", "that", "be", "with", "about", "out", "we", "did", "but", "why",
        "because", "go", "under", "had", "were", "came", "make", "sure", "saw", "said", "went", "opened", "do", "can",
        "would", "gonna", "explain", "take", "see", "only", "thing", "could", "none", "thought", "tell", "send", "try"}
EMO_RE = re.compile("([\U0001F300-\U0001FAFF☀-➿]️?)")


@functools.lru_cache(maxsize=None)
def font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), PX_FONT)


@functools.lru_cache(maxsize=None)
def emoji(ch: str) -> Image.Image:
    code = "-".join(f"{ord(c):x}" for c in ch if c != "️")
    im = Image.open(EMOJI / f"{code}.png").convert("RGBA")
    s = int(PX_FONT * 1.12)
    return im.resize((s, s), Image.LANCZOS)


def run_w(s: str) -> float:
    w = 0.0
    for part in EMO_RE.split(s):
        if not part:
            continue
        w += int(PX_FONT * 1.12) if EMO_RE.fullmatch(part) else font().getlength(part)
    return w


def plain(text: str) -> str:
    return text.replace(" / ", " ")


def wrap(text: str, maxw: int = TXT_W) -> list[str]:
    """Переносы по смыслу: ручные « / » из TEXTS (каждая строка ≤ maxw), иначе — ровные строки с разрывом
    после знака препинания / перед кавычкой, не на служебном слове."""
    if " / " in text:
        lines = text.split(" / ")
        if all(run_w(x) <= maxw for x in lines):
            return lines
        text = plain(text)
    ws = text.split()
    n = len(ws)
    best, nxt = [0.0] * (n + 1), [n] * (n + 1)
    for i in range(n - 1, -1, -1):
        best[i] = 1e18
        for j in range(i + 1, n + 1):
            w = run_w(" ".join(ws[i:j]))
            if w > maxw and j > i + 1:
                break
            last = ws[j - 1]
            c = 18.0
            if j < n:
                c += ((maxw - w) / maxw) ** 2 * 110
                if w < 0.45 * maxw:
                    c += 45                                   # куцая строка
                if re.search(r"[.?!…]”?$", last):
                    c -= 80
                elif re.search(r"[,:]”?$|”$", last):
                    c -= 45
                if ws[j][:1] in "“\"":
                    c -= 35
                if last.lower().strip("“”\".,?!…") in WEAK:
                    c += 35
                if " ".join(ws[:j]).count("“") > " ".join(ws[:j]).count("”"):   # не рвём цитату
                    c += 140
                if EMO_RE.fullmatch(ws[j]):            # эмодзи не отрываем от слова
                    c += 200
            elif sum(1 for x in ws[i:j] if not EMO_RE.fullmatch(x)) == 1 and n > 2:
                c += 90                                   # одно слово в последней строке
            if c + best[j] < best[i]:
                best[i], nxt[i] = c + best[j], j
    lines, i = [], 0
    while i < n:
        lines.append(" ".join(ws[i:nxt[i]]))
        i = nxt[i]
    return lines


def band_png(text: str, dest: Path) -> tuple[int, int, int, int]:
    """Полоса на всю ширину (чёрная 58 %), белый текст по центру. Возвращает рамку текста."""
    lines = wrap(text)
    pad = 18
    hb = len(lines) * LINE + pad * 2 - (LINE - PX_FONT) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, BAND_TOP, W, BAND_TOP + hb], fill=(0, 0, 0, 148))
    y = BAND_TOP + pad
    box = [W, 10 ** 6, 0, 0]
    for ln in lines:
        lw = run_w(ln)
        x = (W - lw) / 2
        box = [min(box[0], x), min(box[1], y), max(box[2], x + lw), y + PX_FONT + 8]
        for part in EMO_RE.split(ln):
            if not part:
                continue
            if EMO_RE.fullmatch(part):
                e = emoji(part)
                img.alpha_composite(e, (int(x), int(y + PX_FONT * 0.86 - e.height * 0.86)))
                x += e.width
            else:
                d.text((x, y), part, font=font(), fill=(255, 255, 255, 255))
                x += font().getlength(part)
        y += LINE
    img.save(dest)
    b = tuple(int(v) for v in box)
    return b


# ---------------- звук ----------------
def lufs(x: np.ndarray, sr: int = 48000) -> float:
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    if len(pw) < blk:
        return -70.0
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    g = z[-0.691 + 10 * np.log10(z + 1e-12) > -0.691 + 10 * np.log10(z.mean()) - 10]
    return float(-0.691 + 10 * np.log10(g.mean() + 1e-12))


@functools.lru_cache(maxsize=None)
def gain(path: str, ss: float, dur: float, target: float, lo: float = -12, hi: float = 14) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur:.3f}", "-i", path,
                          "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.float32) / 32768
    return float(np.clip(target - lufs(a), lo, hi))


# ---------------- план ----------------
def lines_of(ti: int) -> int:
    return len(wrap(TEXTS[ti]))


def react_ok(ti: int) -> list[int]:
    bottom = BAND_TOP + lines_of(ti) * LINE + 36
    return [k for k, r in enumerate(REACT) if r[2] >= bottom]


def row(rng: random.Random, plat: str, n: int, ti: int, ri: int, ai: int, jitter: bool = True) -> dict:
    r, a = REACT[ri], APP[ai]
    return dict(plat=plat, n=n, i=n, text=ti, rk=r[0], rs=round(r[1] + (rng.uniform(-0.08, 0.12) if jitter else 0), 3),
                rz=round(rng.uniform(1.0, 1.08), 3), rflip=rng.random() < 0.5,
                ak=a[0], as_=round(a[1] + (rng.uniform(-0.12, 0.12) if jitter else 0), 3),
                az=round(min(1.35, a[2] * (rng.uniform(0.97, 1.03) if jitter else 1)), 3), ay=a[3],
                track=rng.choice(TRACKS), moff=round(rng.uniform(0, 20), 2))


def plan() -> list[dict]:
    """Вся партия: тексты по кругу (перемешаны), у каждого текста свои пары «реакция × момент приложения» без
    повторов внутри площадки; реакция — только та, где полоса текста выше глаз."""
    rows = []
    for pi, plat in enumerate(("TT", "YT", "IG")):
        rng = random.Random(2160 + pi)
        combos = {ti: [(ri, ai) for ri in react_ok(ti) for ai in range(len(APP))] for ti in range(len(TEXTS))}
        for c in combos.values():
            rng.shuffle(c)
        order: list[int] = []
        while len(order) < COUNTS[plat]:
            t = list(range(len(TEXTS)))
            rng.shuffle(t)
            order += t
        used = {ti: 0 for ti in combos}
        for n, ti in enumerate(order[:COUNTS[plat]], 1):
            ri, ai = combos[ti][used[ti] % len(combos[ti])]
            used[ti] += 1
            rows.append(row(rng, plat, n, ti, ri, ai))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"inspoy_what_{v['plat'].lower()}_{v['n']:03d}_1.mp4"


@functools.lru_cache(maxsize=None)
def has_audio(path: str) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return bool(r.stdout.strip())


def zoom_box(z: float, cy: float = 0.5) -> tuple[int, int, int, int]:
    cw, ch = G._even(W / z), G._even(H / z)
    x = (W - cw) // 2 // 2 * 2
    y = int(min(max(H * cy - ch / 2, 0), H - ch)) // 2 * 2
    return x, y, cw, ch


def cuvid_in(path: str, z: float, cy: float, ss: float, t: float, size: tuple[int, int] = (W, H)) -> list[str]:
    """Распаковка видеокартой: обрезка зума и масштаб прямо в распаковщике, кадры — в обычную память."""
    x, y, cw, ch = zoom_box(z, cy)
    return ["-c:v", "h264_cuvid", "-crop", f"{y}x{H - y - ch}x{x}x{W - x - cw}", "-resize", f"{size[0]}x{size[1]}",
            "-ss", f"{ss:.3f}", "-t", f"{t:.2f}", "-i", path]


def zoom_f(z: float, cy: float = 0.5, flip: bool = False) -> str:
    cw, ch = G._even(W / z), G._even(H / z)
    x = (W - cw) // 2
    y = int(min(max(H * cy - ch / 2, 0), H - ch)) // 2 * 2
    return f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos" + (",hflip" if flip else "") + ",setsar=1"


@functools.lru_cache(maxsize=None)
def band(ti: int) -> tuple[Path, tuple[int, int, int, int]]:
    import os
    d = Path(os.environ.get("FARM_LOCAL_WORK") or WORK) / "inspoy_what_bands"
    d.mkdir(parents=True, exist_ok=True)
    import socket
    png = d / f"band_{ti:02d}_{socket.gethostname()}_{os.getpid()}.png"
    box = band_png(TEXTS[ti], png)
    return png, box


_BAND_LOCK = __import__("threading").Lock()


def render(v: dict, dest: Path, check: bool = True) -> list[str]:
    with _BAND_LOCK:
        png, box = band(v["text"])
    errs = check_box(W, H, box)
    rp, ap = str(PX / f"{v['rk']}.mp4"), str(PX / f"{v['ak']}.mp4")
    mp = str(MUSIC / v["track"])
    ra_ok = has_audio(rp)
    gr = gain(rp, v["rs"], NR / FPS, -12.5, -12, 8) if ra_ok else 0.0
    ga = gain(ap, v["as_"], NA / FPS, -23.0, -30, 8)
    gm = gain(mp, v["moff"], 6.0, -14.5, -22, 14)
    fc = (f"[0:v]trim=end_frame={NR},setpts=PTS-STARTPTS,{zoom_f(v['rz'], 0.5, v['rflip'])}[r];"
          f"[1:v]trim=end_frame={NA},setpts=PTS-STARTPTS,{zoom_f(v['az'], v['ay'])}[a];"
          f"[r][a]concat=n=2:v=1:a=0,fps={FPS}[c];[c][2:v]overlay=0:0:format=auto,format=yuv420p[v];"
          + (f"[0:a]atrim=0:{NR / FPS:.3f},asetpts=PTS-STARTPTS,volume={gr:.2f}dB,afade=t=out:st={NR / FPS - 0.06:.3f}:d=0.06[ra];"
             if ra_ok else f"anullsrc=r=48000:cl=stereo,atrim=0:{NR / FPS:.3f}[ra];") +
          f"[1:a]atrim=0:{NA / FPS:.3f},asetpts=PTS-STARTPTS,volume={ga:.2f}dB,afade=t=in:d=0.05,adelay={int(NR / FPS * 1000)}:all=1[aa];"
          f"[3:a]atrim=0:6.0,asetpts=PTS-STARTPTS,volume={gm:.2f}dB,afade=t=in:d=0.15,afade=t=out:st=5.6:d=0.4[ma];"
          f"[ra][aa][ma]amix=inputs=3:normalize=0:duration=longest,atrim=0:6.0,"
          f"alimiter=limit=0.89:level=false,aresample=48000[ao]")
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-hwaccel", "cuda", "-ss", f"{v['rs']:.3f}", "-t", "2.8", "-i", rp,
           "-hwaccel", "cuda", "-ss", f"{v['as_']:.3f}", "-t", "3.8", "-i", ap,
           "-i", str(png), "-ss", f"{v['moff']:.2f}", "-t", "6.5", "-i", mp,
           "-filter_complex", fc, "-map", "[v]", "-map", "[ao]", "-frames:v", str(NR + NA),
           *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", *G.CLEAN, "-movflags", "+faststart",
           str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        return [f"ffmpeg: {r.stderr[-600:]}"]
    if not check:
        return errs
    bad = G.bad_frames(dest)
    return errs + ([f"bad_frames {bad[:8]}"] if bad else []) + frame_check(v, dest, box[3])


def _gray(cmd: list[str], n: int) -> np.ndarray:
    raw = subprocess.run(cmd, capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8)
    return a[: (len(a) // (72 * 128)) * 72 * 128].reshape(-1, 128, 72)[:n].astype(np.int16)


def frame_check(v: dict, dest: Path, band_bottom: int) -> list[str]:
    """Покадровая сверка: каждый кадр ролика = кадр исходника по плану (та же обрезка/зум/зеркало), без сдвигов."""
    sm = ",scale=72:128:flags=area,format=gray"
    rp, ap = str(PX / f"{v['rk']}.mp4"), str(PX / f"{v['ak']}.mp4")
    exp_r = _gray(["ffmpeg", "-v", "error", "-ss", f"{v['rs']:.3f}", "-t", "2.8", "-i", rp, "-vf",
                   f"trim=end_frame={NR},setpts=PTS-STARTPTS,{zoom_f(v['rz'], 0.5, v['rflip'])}{sm}", "-f", "rawvideo", "-"], NR)
    exp_a = _gray(["ffmpeg", "-v", "error", "-ss", f"{v['as_']:.3f}", "-t", "3.8", "-i", ap, "-vf",
                   f"trim=end_frame={NA},setpts=PTS-STARTPTS,{zoom_f(v['az'], v['ay'])}{sm}", "-f", "rawvideo", "-"], NA)
    got = _gray(["ffmpeg", "-v", "error", "-i", str(dest), "-vf", sm[1:], "-f", "rawvideo", "-"], NR + NA)
    exp = np.concatenate([exp_r, exp_a])
    if len(got) != NR + NA or len(exp) != NR + NA:
        return [f"кадров {len(got)} / план {len(exp)}"]
    y0 = band_bottom * 128 // H + 2
    g, e = got[:, y0:], exp[:, y0:]
    bad = []
    for i in range(len(g)):
        same = np.abs(g[i] - e[i]).mean()
        nb = [np.abs(g[i] - e[j]).mean() for j in range(max(0, i - 3), min(len(e), i + 4)) if j != i
              and (j < NR) == (i < NR)]
        if same > 14 or (nb and same > 3.0 and same > 1.6 * min(nb)):
            bad.append(i)
    return [f"сверка: кадры не по плану {bad[:10]}"] if bad else []

def test() -> None:
    d = OUT / "test"
    d.mkdir(parents=True, exist_ok=True)
    rows = plan(8, test=True)
    pick = [0, 2, 4, 8, 7, 11, 1, 12]                    # короткий, средние, длинные — разные раскладки
    for r, t in zip(rows, pick):
        r["text"] = t
    for r in rows:                                       # реакция под число строк текста
        lines = len(wrap(TEXTS[r["text"]]))
        ok = [x for x in REACT if x[2] >= BAND_TOP + lines * LINE + 36]
        if r["rk"] not in {x[0] for x in ok}:
            x = ok[r["i"] % len(ok)]
            r["rk"], r["rs"] = x[0], x[1]

    def one(v):
        f = d / f"inspoy_what_t{v['i']}_{v['rk']}_{v['ak']}.mp4"
        e = render(v, f)
        return f"{f.name}: {'ok' if not e else e}  | {wrap(TEXTS[v['text']])}"

    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(one, rows):
            print(s, flush=True)


def batch(jobs: int, reverse: bool, limit: int = 0) -> int:
    import time
    from core.farm_node import Claims, Progress
    rows = plan()
    if limit:
        rows = rows[:limit]
    cl = Claims(WORK / "claims")
    prog = Progress("build_inspoy_what.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part.mp4")
        try:
            for attempt in range(2):
                e = render(v, part)
                if not e:
                    break
                print("повтор", key, e, flush=True)
            if e:
                raise RuntimeError(str(e))
            part.replace(dest)
        except Exception as ex:  # noqa: BLE001
            part.unlink(missing_ok=True)
            cl.drop(key)
            print("ошибка", key, str(ex)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("Inspoy WHAT: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--test", action="store_true")
    ap_.add_argument("--wrap", action="store_true")
    ap_.add_argument("--plan", action="store_true")
    ap_.add_argument("--batch", action="store_true")
    ap_.add_argument("--jobs", type=int, default=4)
    ap_.add_argument("--limit", type=int, default=0)
    ap_.add_argument("--reverse", action="store_true")
    a = ap_.parse_args()
    if a.wrap:
        for t in TEXTS:
            print(" / ".join(wrap(t)))
    elif a.plan:
        from collections import Counter
        rows = plan()
        print(len(rows), Counter(r["plat"] for r in rows))
        print("тексты", Counter(r["text"] for r in rows if r["plat"] == "TT"))
        print("реакции", Counter(r["rk"] for r in rows if r["plat"] == "TT"))
        print("приложение", Counter(r["ak"] for r in rows if r["plat"] == "TT"))
        assert all(r["az"] <= 1.35 and r["rz"] <= 1.35 for r in rows), "зум > 1,35"
        trip = Counter((r["plat"], r["text"], r["rk"], round(r["rs"]), r["ak"]) for r in rows)
        print("повторы тройки внутри площадки:", sum(1 for c in trip.values() if c > 1))
    elif a.test:
        test()
    elif a.batch:
        raise SystemExit(batch(a.jobs, a.reverse, a.limit))
