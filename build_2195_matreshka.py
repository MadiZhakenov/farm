#!/usr/bin/env python3
"""POST-2195 Matreshka RP «Жизнь в Матрёшке»: 1000 TT + 1000 YT × 10–12 с из нарезок стримов с YouTube
(6 исходников в downloads/2195/src, моменты — output/_work/2195/moments.json).

Раскладка как 1916 (правила 27.11): чёрный 1080×1920, окно игры 1:1 (зум ≤ 1.25), сверху хук (бирка «жизнь в матрёшке»
или просто белый хук), субтитры-караоке по словам (whisper по моменту), 1–2 мем-картинки (котики drops_beats/memes)
со звуком, OTDUSHI мелко внизу + «тачки и шмот» под ним на 3 с чуть дальше середины (52–60 %), поверх идущего видео.
Звук — оригинал нарезки (голоса + игра) + мем-звук, −13 LUFS в numpy. Уникализация выключена (правило 24.11).

  python build_2195_matreshka.py --prep            # куски моментов h264 30 к/с (AV1/VP9 → NVENC) + слова whisper
  python build_2195_matreshka.py --test
  python build_2195_matreshka.py --batch --jobs 7 [--reverse]      # ноутбук: farm_jobs … --reverse
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")

import matreshka_rp as R  # noqa: E402
from matreshka_rp import FPS, H, SR, W, WS, draw_line, font, line_w  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

ROOT = R.ROOT
WORK = ROOT / "output" / "_work" / "2195"
SRC = ROOT / "downloads" / "2195" / "src"
PROXY = WORK / "proxy"
WORDS = WORK / "words"
LAYERS = WORK / "layers"
LOCAL = Path(os.environ.get("FARM_LOCAL_WORK", str(WORK / "tmp")))
MEMES = ROOT / "downloads" / "drops_beats" / "memes"
MOODS = ("shocked", "crying", "sweating", "chill", "challenge")
SFXM = ROOT / "downloads" / "matryoshka" / "sfx_meme"
SFX = ["what_388653.mp3", "ohnoo_229612.mp3", "boom_392646.mp3", "trombone_6347.mp3", "fail_259683.mp3",
       "needlerip_100415.mp3", "scratch_108233.mp3"]
COUNTS = {"TT": 1000, "YT": 1000}
UPTO = 1000                                               # --upto: первые N на площадку сейчас (11.12: 250 + 250, остальное потом)
MEME_BAD = set(json.loads((WORK / "meme_bad.json").read_text())) if (WORK / "meme_bad.json").exists() else set()
CODE, PSUB = "OTDUSHI", "тачки и шмот"
TAG = "жизнь в матрёшке"
WYS = (420, 440, 460)                                   # без бирки
WYS_TAG = (500, 520)                                    # с биркой «жизнь в матрёшке» (хук ниже бирки — больше места)
BAND = (380, 600)                                         # полоса окна под сверку (кадры с мемом — пропуск)
ZMAX = 1.35                                               # зум окна не больше 1.35 (общий план 1.05–1.15, крупный 1.27–1.35)
MOMENTS = os.environ.get("M2195", "moments_v4.json")     # v1 (moments.json) — «скучно, 0 эмоций» (юзер 11.12)


def moments() -> list[dict]:
    return json.loads((WORK / MOMENTS).read_text(encoding="utf-8"))


# ---------------- подготовка: куски моментов + слова ----------------
def proxy_path(m: dict) -> Path:
    return PROXY / f"{m.get('proxy', m['id'])}.mp4"


def words_of(m: dict) -> list:
    """Слова куска (время в куске): [начало, конец, слово]."""
    return json.loads((WORDS / f"{m.get('proxy', m['id'])}.json").read_text(encoding="utf-8"))


def make_proxy(m: dict) -> None:
    """Кусок [ra, rb] исходника → h264 30 к/с, ключевой кадр каждую секунду (быстрый -ss), звук 48 кГц."""
    dst = proxy_path(m)
    if dst.exists():
        return
    PROXY.mkdir(parents=True, exist_ok=True)
    pa = m["ra"]
    tmp = dst.with_name(dst.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-hwaccel", "cuda", "-ss", f"{pa:.3f}", "-t",
                        f"{m['rb'] - m['ra']:.3f}", "-i", str(SRC / f"{m['src']}.mp4"), "-vf", f"fps={FPS}",
                        "-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "16", "-b:v", "0",
                        "-g", str(FPS), "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-ar", str(SR),
                        "-ac", "2", str(tmp)], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError(f"{m['id']}: {r.stderr[-400:]}")
    tmp.replace(dst)


def make_words(ms: list[dict]) -> None:
    """Слова момента — из автосубтитров YouTube (ru-orig, тайминг каждого слова; мат там уже «[ __ ]»):
    output/_work/2195/yt_words_<src>.json (vtt_words.py) → время в куске [ra, rb]. Whisper с таймингом слов на 3070
    не влезает в лимит видеопамяти (11.12) — и не нужен."""
    WORDS.mkdir(parents=True, exist_ok=True)
    cache: dict = {}
    for m in ms:
        if m["src"] not in cache:
            cache[m["src"]] = json.loads((WORK / f"yt_words_{m['src']}.json").read_text(encoding="utf-8"))
        ws = [(t, w.replace("&gt;", "").replace("&nbsp;", " ").strip()) for t, w in cache[m["src"]]]
        ws = [(t, "***" if "__" in w else w) for t, w in ws
              if w and not re.fullmatch(r"\[[^\]]*\]|>+", w) and m["ra"] <= t < m["rb"]]
        out = []
        for i, (t, w) in enumerate(ws):
            nt = ws[i + 1][0] if i + 1 < len(ws) else t + 0.6
            out.append([round(t - m["ra"], 3), round(min(nt, t + 0.6) - m["ra"], 3), w])
        (WORDS / f"{m.get('proxy', m['id'])}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


def prep() -> int:
    ms = moments()
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(make_proxy, ms))
    print(f"куски: {len(ms)} за {time.time() - t0:.0f} с", flush=True)
    make_words(ms)
    print(f"слова готовы, всего {time.time() - t0:.0f} с", flush=True)
    return 0


# ---------------- субтитры ----------------
_MAT = re.compile(r"(?i)\b(бля\w*|ху[йеяию]\w*|пизд\w*|(?:за|у|вы|на|при|по|от|до|съ|разъ)?[её]б[аунлиыо]\w*|"
                  r"пид[оа]р\w*|мудак\w*|залуп\w*|гандон\w*|шлюх\w*|сук[аи])\b")


def clean_word(w: str) -> str:
    w = w.strip().strip("«»\"").rstrip(",.…;:").replace("[ __ ]", "***")
    w = _MAT.sub(lambda m_: m_.group(0)[0] + "*" * (len(m_.group(0)) - 2) + m_.group(0)[-1], w)
    return w


def sub_items(m: dict, v: dict) -> list:
    """Субтитры по кускам монтажа: слово → время в ролике; куски по 1–3 слова (≤ 22 знаков), каждое слово со своим
    началом (подсветка текущего слова). Слова после «кнопки» (мем в конце, голос стихает) не подписываем."""
    ws_all = words_of(m)
    items = []                                              # (начало, конец, слово, после склейки)
    o = 0.0
    prev_end = None
    for S, n, _crop in v["segs"]:
        L = n / FPS
        jump = prev_end is None or abs(S - prev_end) > 0.02
        first = True
        for w in ws_all:
            if S - 0.12 <= w[0] < S + L - 0.12 and clean_word(w[2]):   # тайминг слов YouTube ±0.1 с
                t0 = o + max(0.0, w[0] - S)
                if t0 >= v["btn"] - 0.05:
                    continue
                items.append([t0, min(o + w[1] - S, o + L), w[2], jump and first])
                first = False
        o += L
        prev_end = S + L
    chunks, cur = [], []
    for w in items:
        txt = " ".join(clean_word(x[2]) for x in cur + [w])
        if cur and (w[3] or w[0] - cur[-1][1] > 0.35 or len(cur) >= 3 or len(txt) > 22 or cur[-1][2].rstrip()[-1:] in ".?!…"):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    Dv = v["N"] / FPS
    out = []
    for k, c in enumerate(chunks):
        a = c[0][0]
        nb = chunks[k + 1][0][0] if k + 1 < len(chunks) else min(Dv, v["btn"] + 0.3)
        b = min(max(c[-1][1] + 0.2, a + 0.5), nb - 0.02, Dv)
        if b - a < 0.2:
            continue
        wd = [clean_word(x[2]) for x in c]
        wt = [round(min(max(a, x[0]), b - 0.05), 3) for x in c]
        wt[0] = round(a, 3)
        out.append((round(a, 3), round(b, 3), wd, wt))
    return out


# ---------------- слои ----------------
def hook_layer(v: dict) -> Image.Image:
    if v["tag"]:
        return R.cap_day_layer(TAG, v["hook"], v["wy"])
    return R.cap_layer(v["hook"], v["wy"], "white", 68)


# ---------------- промо: плашка (клиент 11.12 + юзер 11.12: «в глаза не попадается, сливается — плашкой, звук, шрифт») --
F_CODE = Path("C:/Windows/Fonts/impact.ttf")
PROMO_SFX = ["pop_402323.mp3", "pop_402324.mp3", "bubble06_351337.mp3", "sharp_328170.mp3"]
PSFX_DIR = ROOT / "downloads" / "drops_beats" / "sfx" / "pop"


def promo_block(var: int, shine: float | None = None) -> Image.Image:
    """Наклейка промокода: бирка «ПРОМОКОД», плашка с OTDUSHI (Impact, жирная обводка) и под ней «тачки и шмот».
    var 0 — жёлтая плашка / чёрный текст; var 1 — чёрная плашка с жёлтой рамкой / жёлтый текст. shine — блик (0…1)."""
    yel, blk, wht = (255, 214, 10, 255), (16, 16, 16, 255), (255, 255, 255, 255)
    fc = ImageFont.truetype(str(F_CODE), 76)
    fl, fs = font(24), font(31, R.F_XB)
    tw = fc.getlength(CODE)
    pw, ph = round(tw + 2 * 30), 106
    W_, H_ = pw + 40, ph + 120
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0, y0 = 20, 34
    plate_fill, plate_line, code_col = (yel, blk, blk) if var == 0 else (blk, yel, yel)
    d.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), radius=22, fill=plate_fill, outline=plate_line, width=5)
    d.text((x0 + pw / 2, y0 + ph / 2 + 7), CODE, font=fc, anchor="mm", fill=code_col)
    if shine is not None:                                   # блик: косая светлая полоса по плашке
        sh = Image.new("L", im.size, 0)
        cx = x0 - 60 + shine * (pw + 120)
        ImageDraw.Draw(sh).polygon([(cx - 22, y0 + ph), (cx + 10, y0 + ph), (cx + 52, y0), (cx + 20, y0)], fill=150)
        mk = Image.new("L", im.size, 0)
        ImageDraw.Draw(mk).rounded_rectangle((x0 + 5, y0 + 5, x0 + pw - 5, y0 + ph - 5), radius=18, fill=255)
        sh = Image.fromarray((np.asarray(sh, np.uint16) * np.asarray(mk, np.uint16) // 255).astype(np.uint8))
        im.alpha_composite(Image.merge("RGBA", (sh.point(lambda _: 255),) * 3 + (sh,)))
    lw = fl.getlength("ПРОМОКОД") + 28                      # бирка над плашкой слева
    lab_fill, lab_txt = (blk, wht) if var == 0 else (yel, blk)
    d.rounded_rectangle((x0 + 14, y0 - 28, x0 + 14 + lw, y0 + 6), radius=12, fill=lab_fill)
    d.text((x0 + 14 + lw / 2, y0 - 11), "ПРОМОКОД", font=fl, anchor="mm", fill=lab_txt)
    sw = fs.getlength(PSUB) + 36                            # «тачки и шмот» — тёмная таблетка под плашкой
    sy = y0 + ph + 10
    d.rounded_rectangle((W_ / 2 - sw / 2, sy, W_ / 2 + sw / 2, sy + 46), radius=16, fill=wht, outline=blk, width=3)
    d.text((W_ / 2, sy + 23), PSUB, font=fs, anchor="mm", fill=blk)
    return im.crop(im.getbbox())


PLEN = 5.5                                                # было 3 с; клиент 11.12: на 2–3 с дольше
PCH = 300
_PLOCK = threading.Lock()


def promo_seq(var: int, bottom: int, tilt: float, dx: int = 0) -> tuple[Path, int]:
    """Кадры промо (полоса 1080×300 над bottom): вылет с отскоком (0.3→1.14→0.96→1), блик через 0.3 с,
    лёгкое «дыхание» каждые 1.5 с (1→1.06→1), уход 4 кадра. Тень под наклейкой."""
    dd = LAYERS / f"promo4_{var}_{bottom}_{tilt:+.0f}_{dx:+d}"
    y = (bottom - PCH + 24) // 2 * 2
    if (dd / "ok").exists():
        return dd, y

    def place(k: float, a: float, shine=None) -> Image.Image:
        b = promo_block(var, shine).rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
        pad = 24
        big = Image.new("RGBA", (b.width + 2 * pad, b.height + 2 * pad), (0, 0, 0, 0))
        shd = Image.new("RGBA", big.size, (0, 0, 0, 0))
        shd.paste((0, 0, 0, 150), (pad + 3, pad + 8), b.getchannel("A").point(lambda v_: 255 if v_ > 40 else 0))
        big.alpha_composite(shd.filter(ImageFilter.GaussianBlur(8)))
        big.alpha_composite(b, (pad, pad))
        if k != 1:
            big = big.resize((max(2, round(big.width * k)), max(2, round(big.height * k))), Image.Resampling.BICUBIC)
        if a < 1:
            big.putalpha(big.getchannel("A").point(lambda v_, a_=a: round(v_ * a_)))
        fr = Image.new("RGBA", (W, PCH), (0, 0, 0, 0))
        fr.alpha_composite(big, (W // 2 + dx - big.width // 2, PCH - 14 - round(big.height * 0.5) - 90 + 6))
        return fr
    full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    full.alpha_composite(place(1.14, 1.0), (0, y))
    if bad := R.check_overlay(full):
        raise SystemExit(f"промо вне безопасной зоны: {bad}")
    n = round(PLEN * FPS)
    tmp = dd.with_name(dd.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    tmp.mkdir(parents=True, exist_ok=True)
    pop = [(0.3, 0.5), (0.75, 1.0), (1.14, 1.0), (1.05, 1.0), (0.96, 1.0), (1.0, 1.0)]
    cache: dict = {}
    for i in range(n):
        k, a, shine = 1.0, 1.0, None
        if i < len(pop):
            k, a = pop[i]
        elif 9 <= i < 21:
            shine = (i - 9) / 11
        elif i >= 45 and (i - 45) % 45 < 8:
            k = 1.0 + 0.06 * np.sin(np.pi * ((i - 45) % 45) / 8)
        if i >= n - 4:
            j = i - (n - 4) + 1
            k, a = 1.0 - 0.06 * j, 1.0 - 0.24 * j
        key = (round(k, 3), round(a, 3), None if shine is None else round(shine, 3))
        if key not in cache:
            cache[key] = place(*key)
        cache[key].save(tmp / f"p_{i:03d}.png", compress_level=1)
    (tmp / "ok").write_text("1")
    try:
        os.replace(tmp, dd)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
    return dd, y


def meme_imgs(e: dict, wy: int) -> list[Image.Image]:
    """Мем-картинка: белая рамка, скругление, тень, наклон; 3 кадра появления (0.6 → 1.1 → 1)."""
    src = Image.open(MEMES / e["mood"] / e["file"]).convert("RGB")
    g = np.asarray(src.convert("L"))
    rows, cols = np.where(g > 12)
    if len(rows):
        src = src.crop((cols.min(), rows.min(), cols.max() + 1, rows.max() + 1))
    L = e["L"]
    k = L / max(src.size)
    src = src.resize((max(2, round(src.width * k)), max(2, round(src.height * k))), Image.Resampling.LANCZOS)
    bd = 8
    card = Image.new("RGBA", (src.width + 2 * bd, src.height + 2 * bd), (0, 0, 0, 0))
    mk = Image.new("L", card.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, card.width - 1, card.height - 1), radius=18, fill=255)
    card.paste(Image.new("RGBA", card.size, (255, 255, 255, 255)), (0, 0), mk)
    m2 = Image.new("L", src.size, 0)
    ImageDraw.Draw(m2).rounded_rectangle((0, 0, src.width - 1, src.height - 1), radius=12, fill=255)
    card.paste(src, (bd, bd), m2)
    pad = 30
    big = Image.new("RGBA", (card.width + 2 * pad, card.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", big.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad + 4, pad + 10, pad + card.width + 4, pad + card.height + 10), radius=18,
                                         fill=(0, 0, 0, 140))
    big.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))
    big.alpha_composite(card, (pad, pad))
    big = big.rotate(e["tilt"], resample=Image.Resampling.BICUBIC, expand=True)
    big = big.crop(big.getbbox())
    hw = big.width * 1.1 / 2                                # самый крупный кадр появления — в безопасной рамке
    cx = min(max(e["cx"], 146 + hw), 934 - hw)
    out = []
    for s in (0.6, 1.1, 1.0):
        im = big.resize((max(2, round(big.width * s)), max(2, round(big.height * s))), Image.Resampling.BILINEAR)
        fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fr.alpha_composite(im, (round(cx - im.width / 2), round(wy + e["cy"] - im.height / 2)))
        out.append(fr)
    return out


# ---------------- план ----------------
_CUTS: dict = {}


def cuts_of(m: dict) -> list[float]:
    """Склейки исходника внутри куска (время в куске): одиночный скачок кадра (1–2 кадра подряд; длинные ряды — это
    движение камеры). Начало/конец ролика у склейки = вспышка чужого кадра («25 кадр»)."""
    key = m.get("proxy", m["id"])
    if key in _CUTS:
        return _CUTS[key]
    cf = WORK / "cuts" / f"{key}.json"
    if cf.exists():
        _CUTS[key] = json.loads(cf.read_text())
        return _CUTS[key]
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(proxy_path(m)), "-vf", "scale=64:36,format=gray", "-f",
                        "rawvideo", "-"], capture_output=True).stdout
    f = np.frombuffer(r, np.uint8).reshape(-1, 36, 64).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    hi = d > max(18.0, 6 * float(np.median(d)))
    out = []
    i = 0
    while i < len(hi):
        if hi[i]:
            j = i
            while j + 1 < len(hi) and hi[j + 1]:
                j += 1
            if j - i < 2:
                out.append(round((i + 1) / FPS, 3))
            i = j + 1
        else:
            i += 1
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(out))
    _CUTS[key] = out
    return out


_ENV: dict = {}


def voice_env(m: dict) -> tuple[np.ndarray, float]:
    """Громкость куска (60–7000 Гц, окно 30 мс, шаг 10 мс, дБ) и «тишина» (10-й процентиль)."""
    key = m.get("proxy", m["id"])
    if key not in _ENV:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(proxy_path(m)), "-vn", "-ac", "1", "-ar", "16000", "-f",
                              "f32le", "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32)
        n = (len(a) - 480) // 160
        fr = np.lib.stride_tricks.as_strided(a, (n, 480), (a.strides[0] * 160, a.strides[0])) * np.hanning(480)
        sp = np.abs(np.fft.rfft(fr, 512)) ** 2
        f = np.fft.rfftfreq(512, 1 / 16000)
        e = 10 * np.log10(sp[:, (f >= 60) & (f <= 7000)].sum(1) + 1e-9)   # вся слышимая полоса: обрывать нельзя ничего
        e = np.convolve(e, np.ones(5) / 5, mode="same")
        _ENV[key] = (e, float(np.percentile(e, 10)))
    return _ENV[key]


def snap_edit(m: dict, ed: list) -> list:
    """11.12 юзер: «джамкаты неудачные — слова не выговариваются до конца». Каждая склейка — в самой тихой точке
    рядом с задуманной (начало куска −0.25…+0.1 с, конец −0.1…+0.3 с), не в запретных местах (bad — смайлики
    монтажёра) и не ближе 0.3 с к склейкам исходника. Начало ролика — в провале прямо перед первым словом (задано
    в моментах по замеру, тут ±0.05), конец последнего куска — как задан."""
    e, _fl = voice_env(m)
    ra = m["ra"]
    cuts = [c + ra for c in cuts_of(m)]
    bad = m.get("bad", [])

    def pick(t, lo, hi, start):
        best, bs = t, 1e9
        for x in np.arange(t + lo, t + hi + 1e-6, 0.01):
            if any(a <= x <= b for a, b in bad) or any((x < c < x + 0.3) if start else (x - 0.3 < c < x) for c in cuts):
                continue
            i = int(round((x - ra) * 100))
            if not 0 <= i < len(e):
                continue
            sc = float(e[max(0, i - 3):i + 4].mean()) + 4 * abs(x - t)
            if sc < bs:
                best, bs = float(x), sc
        return round(best, 3)
    out = [list(x) for x in ed]
    for i in range(len(out)):
        out[i][0] = pick(out[i][0], -0.25, 0.10, True) if i else pick(out[i][0], -0.06, 0.03, True)
        if i < len(out) - 1:
            out[i][1] = pick(out[i][1], -0.10, 0.30, False)
    return out


def plan_one(m: dict, hook_i: int, seed) -> dict:
    """v4 (11.12, юзер: «срезать смешнее, скучное убрать, не резко заканчивать»): ролик — монтаж кусков момента
    (паузы и скучные реплики вырезаны), на склейках чередуется общий/крупный план (зум 1.05–1.15 / 1.27–1.35),
    на панче — наезд камеры (крупный план с того же места). Конец — «кнопка»: после смеха мем со звуком,
    голос стихает, видео доигрывает ~0.8 с. Промо — наклейка 5.5 с со звуком, в паузе между словами."""
    rng = random.Random(str(seed))
    cuts = cuts_of(m)
    ra = m["ra"]
    for _ in range(80):
        ed = snap_edit(m, rng.choice(m["edits"]))
        pcs = []                                            # [начало (с в куске), конец, склейка перед]
        for i, (a, b) in enumerate(ed):                     # склейки — точно в тишине; меняется только начало ролика
            a_ = a
            b_ = b - (rng.uniform(0.0, 0.06) if i == len(ed) - 1 else 0.0)
            pcs.append([a_ - ra, b_ - ra, True])
        z = m["zin"] - ra
        for i, (a, b, _j) in enumerate(pcs):
            if a + 0.5 <= z <= b - 0.5:
                pcs[i:i + 1] = [[a, z, pcs[i][2]], [z, b, False]]
                break
        ok = all(not any(a < c < a + 0.3 for c in cuts) for a, b, j in pcs if j) and \
            all(not any(b - 0.3 < c < b for c in cuts) for k, (a, b, j) in enumerate(pcs)
                if k + 1 == len(pcs) or pcs[k + 1][2])
        # кадры: начало куска — на сетке 30 к/с; продолжение после наезда — ровно со следующего кадра
        segs, N = [], 0
        for k, (a, b, j) in enumerate(pcs):
            f0 = round(a * FPS) if j else segs[-1][0] + segs[-1][1]
            n = round(b * FPS) - f0
            segs.append([f0, n, j])
            N += n
        if ok and 9.9 * FPS <= N <= 12.1 * FPS and all(n >= 8 for _f, n, _j in segs):
            break
    else:
        raise SystemExit(f"{m['id']}: монтаж не собрался (склейки исходника / длина)")
    # общий / крупный план: крупный — на наезде (кусок с панчем), назад от него — через раз
    iz = next((k for k, (_f, _n, j) in enumerate(segs) if not j), None)
    if iz is None:
        p = m["p"] - ra
        iz = next(k for k, (f0, n, _j) in enumerate(segs) if f0 / FPS <= p < (f0 + n) / FPS)
    out = []
    zc = rng.uniform(1.27, 1.35)
    zw = rng.uniform(1.05, 1.15)
    for k, (f0, n, j) in enumerate(segs):
        close = (iz - k) % 2 == 0
        if not j and k != iz:                               # продолжение без склейки — тот же план
            close = out[-1][3]
        zz = (zc if close else zw) * rng.uniform(0.985, 1.0)
        s = int(1080 / zz) // 2 * 2
        s = min(s, m.get("ybot", 1080) // 2 * 2)
        cx = m["hx"] * 1920 + rng.uniform(-0.04, 0.04) * s
        cy = m["hy"] * 1080 + rng.uniform(-0.02, 0.02) * 1080
        x0 = int(min(max(cx - s / 2, 0), 1920 - s)) // 2 * 2
        y0 = int(min(max(cy - s / 2, 0), m.get("ybot", 1080) - s)) // 2 * 2
        out.append([round(f0 / FPS, 4), n, [x0, y0, s, s], close, j])
    Dv = N / FPS
    # «кнопка» — время btn в ролике (по последнему куску)
    o = sum(n for _f, n, _j in segs[:-1]) / FPS
    btn = round(o + (m["btn"] - ra) - segs[-1][0] / FPS, 3)
    tag = rng.random() < 0.5
    wy = rng.choice(WYS_TAG if tag else WYS)
    L = rng.randrange(300, 352, 2)
    side = rng.choice("lr")
    mood = rng.choice(MOODS)
    memes = [dict(t=btn, ln=round(Dv - btn, 3), mood=mood,
                  file=rng.choice(sorted(p_.name for p_ in (MEMES / mood).glob("*.jpg")
                                         if f"{mood}/{p_.name}" not in MEME_BAD)), L=L,
                  cx=round(rng.uniform(150 + L / 2 + 20, 380) if side == "l" else rng.uniform(700, 930 - L / 2 - 20)),
                  cy=round(rng.uniform(40 + L / 2, 330 - L / 2 + 60)), tilt=round(rng.uniform(-6, 6), 1),
                  sfx=rng.choice(SFX), g=round(rng.uniform(-11, -8), 1))]
    # промо: ~середина, в паузе между словами (звук наклейки не поверх голоса), до «кнопки» не уходит
    starts = []
    oo = 0.0
    for S, n, _c, _cl, _j in out:
        starts += [oo + w[0] - S for w in words_of(m) if S <= w[0] < S + n / FPS]
        oo += n / FPS
    hi_ = Dv - PLEN - 0.05
    lo_ = Dv * 0.40
    if "promo_from" in m:                                  # промо не поверх надписей монтажёра в исходнике
        oo = 0.0
        for S, n, _c, _cl, _j in out:
            if S <= m["promo_from"] - ra < S + n / FPS:
                lo_ = max(lo_, oo + m["promo_from"] - ra - S)
            oo += n / FPS
    cand = [t / 100 for t in range(int(lo_ * 100), int(hi_ * 100) + 1)]
    cand = [t for t in cand if all(abs(t - s_) > 0.12 for s_ in starts)] or [hi_]
    P0 = round(min(cand, key=lambda t: abs(t - Dv * rng.uniform(0.44, 0.52))), 3)
    hooks = m["hooks"]
    return dict(mid=m["id"], N=N, dur=round(Dv, 3), segs=[[S, n, c] for S, n, c, _cl, _j in out],
                jumps=[j for *_x, j in out], closes=[cl for *_x, cl, _j in out], btn=btn,
                hook=hooks[hook_i % len(hooks)], tag=tag, wy=wy,
                sub_y=min(wy + rng.randrange(790, 822, 2) + m.get("sub_dy", 0), 1250),
                sub_px=rng.choice([50, 52, 54]), memes=memes, P0=P0, pvar=rng.randrange(2),
                ptilt=rng.choice([-4, -3, -2, 2, 3, 4]), pbottom=min(rng.randrange(1480, 1500, 2), wy + 1080 - 14),
                pdx=0, psfx=rng.choice(PROMO_SFX), fps=FPS)


def plan() -> list[dict]:
    ms = moments()
    rng = random.Random(2195)
    rows = []
    for plat in ("TT", "YT"):
        order = []
        while len(order) < COUNTS[plat]:
            blk = list(range(len(ms)))
            rng.shuffle(blk)
            order += blk
        used: dict = {}
        for n in range(min(UPTO, COUNTS[plat])):
            mi = order[n]
            hi = used.get(mi, 0)
            used[mi] = hi + 1
            v = plan_one(ms[mi], hi + (1 if plat == "YT" else 0), (2195, plat, n))
            v.update(plat=plat, n=n)
            rows.append(v)
    out, k = [], {"TT": 0, "YT": 0}
    lim = {p: min(UPTO, COUNTS[p]) for p in COUNTS}
    while k["TT"] < lim["TT"] or k["YT"] < lim["YT"]:         # вперемешку, чтобы обе площадки шли ровно
        for p in ("TT", "YT"):
            if k[p] < lim[p]:
                out.append(next(v for v in rows if v["plat"] == p and v["n"] == k[p]))
                k[p] += 1
    return out


def out_path(v: dict) -> Path:
    i = v["n"] // 200 + 1
    size = min(200, min(UPTO, COUNTS[v["plat"]]) - (i - 1) * 200)   # последняя папка — остаток до --upto
    return ROOT / "output" / f"2195_matreshka_{CODE}_{v['plat']}_{size}_p{i}" / \
        f"2195_mat_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4"


# ---------------- звук ----------------
_SFX: dict = {}


def sfx(name: str) -> np.ndarray:
    if name not in _SFX:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SFXM / name), "-ac", "2", "-ar", str(SR), "-f", "f32le",
                              "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
        nz = np.where(np.abs(a).max(1) > 0.01)[0]
        a = a[nz[0]:] if len(nz) else a
        a = a[: int(1.4 * SR)]
        fo = min(len(a), int(0.25 * SR))
        a[len(a) - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
        _SFX[name] = a * 10 ** ((-20 - R.lufs(a)) / 20)     # мем-звук −20 LUFS, дальше gain ролика
    return _SFX[name]


_PSFX: dict = {}


def psfx(name: str) -> np.ndarray:
    if name not in _PSFX:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(PSFX_DIR / name), "-ac", "2", "-ar", str(SR), "-f", "f32le",
                              "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
        nz = np.where(np.abs(a).max(1) > 0.01)[0]
        a = a[nz[0]:] if len(nz) else a
        a = a[: int(0.8 * SR)]
        fo = min(len(a), int(0.1 * SR))
        a[len(a) - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
        _PSFX[name] = a * 10 ** ((-19 - R.lufs(a)) / 20)
    return _PSFX[name]


def audio(v: dict, dest: Path) -> None:
    """Звук кусков подряд (на склейках 6 мс затухание/нарастание), −15 LUFS; с «кнопки» голос стихает до 25 % за 0.2 с,
    мем-звук; звук наклейки промо; в конце мягкое затухание 0.25 с."""
    m = MOM[v["mid"]]
    parts = []
    for (S, n, _c), j in zip(v["segs"], v["jumps"]):
        a = R.load_audio(proxy_path(m), S, n / FPS)[: round(n / FPS * SR)]
        if j and parts:                                     # склейка в тишине + затухание/нарастание
            pr = parts[-1]
            rms = lambda x: float(np.sqrt((x ** 2).mean()) + 1e-9)  # noqa: E731
            loud_end = rms(pr[-int(0.1 * SR):]) > 0.5 * rms(pr)     # конец куска не тихий (склейка у смайлика)
            fo = int((0.2 if loud_end else 0.025) * SR)
            pr[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            fi = int((0.06 if rms(a[:int(0.1 * SR)]) > 0.5 * rms(a) else 0.025) * SR)
            a[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
        parts.append(a)
    a = np.concatenate(parts)
    n_all = int(round(v["N"] / FPS * SR))
    a = np.concatenate([a, np.zeros((max(0, n_all - len(a)), 2), np.float32)])[:n_all]
    a = a * 10 ** ((-15 - R.lufs(a[: int(v["btn"] * SR)])) / 20)
    fi = int(0.06 * SR)
    a[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    b0 = int(v["btn"] * SR)
    g = np.ones(len(a), np.float32)
    rmp = int(0.2 * SR)
    g[b0:b0 + rmp] = np.linspace(1, 0.25, len(g[b0:b0 + rmp]), dtype=np.float32)
    g[b0 + rmp:] = 0.25
    a *= g[:, None]
    for e in v["memes"]:
        s_ = sfx(e["sfx"]) * 10 ** ((e["g"] + 8) / 20)
        i0 = int(e["t"] * SR)
        k = min(len(s_), len(a) - i0)
        if k > 0:
            a[i0:i0 + k] += s_[:k]
    s_ = psfx(v["psfx"])
    i0 = int(v["P0"] * SR)
    k = min(len(s_), len(a) - i0)
    a[i0:i0 + k] += s_[:k]
    fo = int(0.25 * SR)
    a[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(a), dest)


MOM: dict = {}


# ---------------- сборка ----------------
NV = [("p2" if x == "p5" else x) for x in G.NVENC]   # 11.12: при 7 сборках NVENC 98 % на p5 — p2 почти вдвое быстрее


def render(v: dict, dest: Path) -> None:
    if not MOM:
        MOM.update({m["id"]: m for m in moments()})
    m = MOM[v["mid"]]
    N, Dv = v["N"], v["N"] / FPS
    keep = LOCAL / f"{dest.stem}_{os.getpid()}_{threading.get_ident()}"
    keep.mkdir(parents=True, exist_ok=True)
    try:
        ovs = []
        hk = f"hook|{v['hook']}|{v['tag']}|{v['wy']}"
        ovs.append((*R.save_layer(hook_layer(v), LAYERS / f"h_{hashlib.md5(hk.encode()).hexdigest()[:14]}.png",
                                  f"хук {v['hook']}"), None, None))
        n = 0

        def add(img, t0, t1, what):
            nonlocal n
            n += 1
            ovs.append((*R.save_layer(img, keep / f"l{n:03d}.png", what), t0, t1))
        for a, b, wd, wt in sub_items(m, v):
            ims = R.karaoke_imgs(" ".join(wd), v["sub_y"], v["sub_px"])
            for i, im in enumerate(ims):
                add(im, wt[i], wt[i + 1] if i + 1 < len(wt) else b, f"субтитр {' '.join(wd)}")
        for e in v["memes"]:
            ims = meme_imgs(e, v["wy"])
            t = e["t"]
            add(ims[0], t, t + 1 / FPS, "мем")
            add(ims[1], t + 1 / FPS, t + 2 / FPS, "мем")
            add(ims[2], t + 2 / FPS, min(Dv, t + e["ln"]), "мем")
        pdir, py = promo_seq(v["pvar"], v["pbottom"], v["ptilt"], v["pdx"])
        K = len(v["segs"])
        cmd = ["ffmpeg", "-v", "error", "-y"]
        fc = ""
        for i, (S, n_, crop) in enumerate(v["segs"]):
            vin, sc_ = R.win_input(proxy_path(m), crop)
            cmd += ["-ss", f"{S:.4f}", "-t", f"{n_ / FPS + 0.4:.3f}", *vin]
            fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={n_},setpts=PTS-STARTPTS,{sc_}setsar=1,"
                   f"format=yuv420p[s{i}];")
        fc += "".join(f"[s{i}]" for i in range(K)) + f"concat=n={K}:v=1:a=0,pad={W}:{H}:0:{v['wy']}:black[b0];"
        last = "b0"
        for j, (p, ox, oy, t0, t1) in enumerate(ovs):
            en = ""
            if t0 is not None:
                hi = Dv if t1 is None else t1
                en = f":enable='between(t,{t0:.3f},{hi - 0.001:.3f})'"
            fc += f"[{last}][{K + j}:v]overlay={ox}:{oy}{en}[o{j}];"
            last = f"o{j}"
        pi = K + len(ovs)
        fc += (f"[{pi}:v]setpts=PTS-STARTPTS+{v['P0']:.3f}/TB[pr];[{last}][pr]overlay=0:{py}:eof_action=pass,"
               f"format=yuv420p[v];")
        audio(v, keep / "a.wav")
        fcf = keep / "fc.txt"
        fcf.write_text(fc.rstrip(";"), encoding="utf-8")
        for p, *_ in ovs:
            cmd += ["-i", str(p)]
        cmd += ["-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"), "-i", str(keep / "a.wav"),
                "-filter_complex_script", str(fcf), "-map", "[v]", "-map", f"{pi + 1}:a", "-frames:v", str(N),
                "-r", str(FPS), *NV, *R.LOUD, "-t", f"{Dv:.4f}", *G.CLEAN]
        tmp = dest.with_name(dest.stem + ".part.mp4")
        R.run_ff(cmd + [str(tmp)])
        res = check(v, tmp)
        if not res["ok"]:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"проверка: {res}")
        tmp.replace(dest)
    finally:
        shutil.rmtree(keep, ignore_errors=True)


HWD = ["-threads", "4"]   # 11.12: -hwaccel cuda в проверке тут медленнее (19 с против 14 с на ролик при идущей партии)


def check(v: dict, f: Path) -> dict:
    """Одна распаковка готового ролика на обе проверки (split: полоса окна 64×40 серым, кадр 54×96 RGB):
    каждый кадр полосы = кадр своего куска по плану (±3), bad_frames без повторов самой записи.
    Эталон — те же куски исходника подряд с тем же кропом."""
    m = MOM[v["mid"]]
    N = v["N"]
    b0, b1 = BAND
    band = f.with_suffix(".band.raw")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *HWD, "-i", str(f), "-filter_complex",
                        f"[0:v]split[a][b];[a]crop={WS}:{b1 - b0}:0:{v['wy'] + b0},scale=64:40:flags=area,format=gray[g];"
                        f"[b]scale=54:96,format=rgb24[c]", "-map", "[g]", "-f", "rawvideo", str(band),
                        "-map", "[c]", "-f", "rawvideo", "-"], capture_output=True)
    rgb = np.frombuffer(r.stdout, np.uint8).reshape(-1, 96, 54, 3)
    out = np.fromfile(band, np.uint8).reshape(-1, 40, 64).astype(np.float32)
    band.unlink(missing_ok=True)
    refs = []
    for S, n_, (x, y, s, _) in v["segs"]:
        base = [*HWD, "-ss", f"{S:.4f}", "-t", f"{n_ / FPS + 0.4:.3f}", "-i", str(proxy_path(m)), "-vf",
                f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={n_},crop={s}:{s}:{x}:{y},scale={WS}:{WS}:flags=area,"]
        refs.append(R._gray(base[:-1] + [base[-1] + f"crop={WS}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], BAND)[:n_])
    ref = np.concatenate(refs)
    res = dict(frames=len(out), shifts=[], junk=[], own_rep=[])
    if len(out) != N or len(ref) != N or len(rgb) != N:
        res.update(error=f"кадров {len(out)}/{len(rgb)} / эталон {len(ref)} / план {N}", ok=False)
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    skip = set()
    for me in v["memes"]:                                  # мем может заходить в полосу — эти кадры не сверяем
        skip.update(range(max(0, int(me["t"] * FPS) - 1), min(N, int((me["t"] + me["ln"]) * FPS) + 2)))
    for k in range(N):
        if k in skip:
            continue
        d = {j: float(np.abs(o[k] - e[k + j]).mean()) for j in range(-3, 4) if 0 <= k + j < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            res["junk"].append(k)
        elif best != 0 and d[0] - d[best] > 0.8:
            res["shifts"].append((k, best))
    dr = np.abs(np.diff(ref, axis=0)).mean(axis=(1, 2))
    do = np.abs(np.diff(out, axis=0)).mean(axis=(1, 2))
    n_ = len(dr)
    src_rep = {i + 1 for i, x_ in enumerate(dr)
               if x_ < 0.35 or x_ < 0.25 * min(dr[max(0, i - 1)] if i else 99.0, dr[i + 1] if i + 1 < n_ else 99.0)}
    res["own_rep"] = [i + 1 for i, x_ in enumerate(do) if x_ < 0.35 and dr[i] > max(1.0, 4 * x_) and (i + 1) not in skip]
    bad = G.bad_frames_arr(rgb)
    if bad:                                                # повтор кадра в самой записи вне полосы
        parts = []
        for S, n2, (x, y, s, _) in v["segs"]:
            rs = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{S:.4f}", "-t", f"{n2 / FPS + 0.4:.3f}", "-threads", "4",
                                 "-i", str(proxy_path(m)), "-vf", f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={n2},"
                                 f"crop={s}:{s}:{x}:{y},scale=54:54:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                                capture_output=True).stdout
            parts.append(np.frombuffer(rs, np.uint8).reshape(-1, 54, 54, 3).astype(np.int16)[:n2])
        src = np.concatenate(parts)
        ds = np.abs(np.diff(src.mean(axis=3), axis=0)).mean(axis=(1, 2))
        src_rep |= {i + 1 for i, x_ in enumerate(ds) if x_ < 0.15}
    res["bad_own"] = [i for i in bad if i not in src_rep]
    res["ok"] = not res["shifts"] and not res["junk"] and not res["own_rep"] and not res["bad_own"]
    return res


# ---------------- тесты / партия ----------------
def test(picks: int = 8) -> int:
    ms = moments()
    MOM.update({m["id"]: m for m in ms})
    rows = []
    rng = random.Random(21951)
    for k, m in enumerate(ms[:picks]):
        v = plan_one(m, 0, (2195, "test", k))
        rows.append(v)
    od = WORK / "test_v4"
    od.mkdir(parents=True, exist_ok=True)

    def one(kv):
        k, v = kv
        dest = od / f"2195_test_{k + 1}_{v['mid']}.mp4"
        t0 = time.time()
        try:
            render(v, dest)
        except (Exception, SystemExit) as e:  # noqa: BLE001
            print(f"  ОШИБКА {dest.name}: {str(e)[-300:]}", flush=True)
            return
        print(f"  {dest.name}: {v['dur']} с, хук «{v['hook']}», мемы {[e['mood'] for e in v['memes']]}, "
              f"промо {v['P0']} с, {time.time() - t0:.1f} с", flush=True)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, enumerate(rows)))
    (od / "plan.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    del rng
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    MOM.update({m["id"]: m for m in moments()})
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2195_matreshka.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = None
        for k in range(3):
            try:
                render(v, dest)
                err = None
                break
            except Exception as e:  # noqa: BLE001
                err = e
                if k < 2:                                   # другой старт/кроп того же момента
                    v2 = plan_one(MOM[v["mid"]], v["n"], (2195, v["plat"], v["n"], "re", k))
                    v2.update(plat=v["plat"], n=v["n"])
                    v = v2
        if err is not None:
            cl.drop(key)
            print("ошибка", key, str(err)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2195 Матрёшка: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--upto", type=int, default=1000, help="собрать первые N на площадку (остальное — потом)")
    a = ap.parse_args()
    global UPTO
    UPTO = a.upto
    if a.prep:
        return prep()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
