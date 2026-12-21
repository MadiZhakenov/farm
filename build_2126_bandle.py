#!/usr/bin/env python3
"""2126 Bandle, концепт 2 «me vs my boyfriend» (направление [B] ТЗ клиента) — 200 TT + 200 YT + 50 IG.

Формат повторяет готовые ролики клиента по [B] (downloads/2126/ref_B), но из исходников пары (Marinna pt B):
  вступление — пара на весь экран, хук ТЗ сверху (TikTok classic), субтитры её фразы («me versus my boyfriend…»);
  3 раунда — пара сверху / игра снизу (ряды Bandle, играют барабаны), счёт «bf 0 : me 0» на стыке;
    ответ — размытая игра + рамка «You got it! The song was: …» (как у клиента), счёт +1, реакция пары с субтитрами;
  финал — реакция проигравшей на весь экран («rematch!», «I'm not playing anymore»), итоговый счёт.
Звук: только песня из игры + голоса пары (ТЗ: другой музыки нет). Переходы — короткое размытие, как у клиента.
Субтитры — по словам whisper (asr_2126.py), фразы и время сверены с громкостью голоса.
Раунды-победы — analyze_2126_wins.py (момент «You got it!» в записях игры), названия песен — OCR (titles.json).

  python build_2126_bandle.py --test          # 6 тестов (все 6 хуков) → output/_work/2126/test
  python build_2126_bandle.py --batch --jobs 6 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple, ширина строк)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
HALF = 960
D25 = ROOT / "downloads" / "2125"
PX = D25 / "proxy"
D26 = ROOT / "downloads" / "2126"
WORK = ROOT / "output" / "_work" / "2126"
LAY = WORK / "layers"
COUNTS = {"TT": 200, "YT": 200, "IG": 50}
FOLDER = {"TT": "2126_bandle_TT_200", "YT": "2126_bandle_YT_200", "IG": "2126_bandle_INSTA_50"}
# POST-2171 (10.12): добивка до 500 TT / 500 YT / 100 IG — новые ролики 201–500 / 51–100 в новые папки, старые не трогаем
TOPUP = "--topup" in sys.argv
BASE = {"TT": 200, "YT": 200, "IG": 50}
if TOPUP:
    COUNTS = {"TT": 300, "YT": 300, "IG": 50}


def topup_folder(plat: str, n_abs: int) -> str:
    if plat == "IG":
        return "2126_bandle_INSTA_50_p2"
    return f"2126_bandle_{plat}_200_p2" if n_abs < 400 else f"2126_bandle_{plat}_100_p3"
GW, GH = 1080, 2336                     # кадр записи игры (копия 1080p)
G_Y0 = 470                              # окно игры: ряды 1–6 (538…1420) во всю ширину, 1:1
TEXT_X0, TEXT_X1 = 145, 935
BTW = "btw the game is called Bandle"

HOOKS = [   # ТЗ дословно
    "me vs my boyfriend guessing songs from just the drums. chat can you beat us both?",
    "my girlfriend said she could name any song from the drums. guess who picked the first song",
    "pov you found a song guessing game and now date night has a scoreboard",
    "we’ve been together for years and apparently we’ve been hearing completely different songs in the car",
    "couples game night but you have to guess the song before the vocals come in. chat who’s getting this one first?",
    "me vs my partner on Bandle. loser officially loses aux privileges",
]
HOOK_LINES = [   # перенос по смыслу (фраза на строку)
    ["me vs my boyfriend", "guessing songs", "from just the drums.", "chat can you beat us both?"],
    ["my girlfriend said", "she could name any song", "from the drums.", "guess who picked", "the first song"],
    ["pov you found", "a song guessing game", "and now date night", "has a scoreboard"],
    ["we’ve been together for years", "and apparently", "we’ve been hearing", "completely different songs", "in the car"],
    ["couples game night", "but you have to guess the song", "before the vocals come in.", "chat who’s getting",
     "this one first?"],
    ["me vs my partner on Bandle.", "loser officially loses", "aux privileges"],
]
assert [" ".join(x) for x in HOOK_LINES] == HOOKS
HIS_POV = {1}                           # хук от лица парня: «me» = он, счёт «gf : me»

# ---------------- моменты пары (pt B, время в клипе; субтитры — whisper + громкость голоса) ----------------
CLIP = "ptB_IMG_{}_Marinna.mp4"
INTRO = [  # её фраза в камеру (время слов — whisper по короткому окну + громкость голоса)
    ("0139", 1.0, 6.6, [("me versus my boyfriend", 1.3, 2.52), ("who actually knows music?", 2.52, 4.8)]),
    ("0140", 0.8, 6.1, [("me versus my boyfriend", 1.1, 2.48), ("who actually knows music?", 2.48, 4.6)]),
]
INTRO_SILENT = [("0142", 1.6, 7.0, []), ("0141", 5.4, 10.8, [])]      # для хука от лица парня — без её фразы
# Раунд = один дубль пары: слушают (играет игра) → кто-то угадал: музыка обрывается, ответ на экране, реакция.
# (клип, окно «слушают», окно «угадал», субтитры, кто угадал: B — парень, G — она). Окна подряд — сплошной дубль;
# названий песен/групп в репликах нет (юзер 09.12: «сказал kiss, а выходит песня не kiss»).
# Окно «угадал» начинается за ~0,1 с до первой реакции (кадры 5 к/с + голос, юзер 09.12: «you got it опаздывает —
# сверху реакция уже есть, а внизу нету»).
TAKES_B = [
    ("0148", (1.4, 4.3), (4.3, 7.0), [], "B"),                                            # реакция 4,35: он вскрикнул
    ("0148", (1.4, 4.3), (8.0, 10.6), [("I got it first!", 8.3, 9.8), ("we got it!", 9.8, 10.6)], "B"),
    ("0149", (2.2, 5.6), (9.0, 11.6), [("I got it!", 9.3, 10.6)], "B"),                  # склейка = момент ответа
    ("0145", (0.9, 3.5), (8.1, 11.5), [("no, no", 10.0, 11.4)], "B"),                    # реакция 8,2: «о!»
    ("0144", (2.9, 6.1), (6.1, 9.0), [], "B"),                                            # реакция 6,2, кулак 7,6
]
TAKES_G = [
    ("0146", (0.0, 1.25), (1.25, 4.1), [("oh my god", 2.9, 3.9)], "G"),                  # реакция 1,3: хохочет
    ("0143", (0.0, 1.7), (1.7, 4.4), [], "G"),                                            # реакция 1,75: ахнула, тычет в него
]
FINALS = [  # последний раунд (угадал он) + финал того же дубля на весь экран
    (("0150", (4.0, 7.2), (7.2, 9.3), [], "B"),                                           # реакция 7,25: кулак
     [(9.3, 12.9, [("rematch!", 9.5, 10.2), ("rematch!", 10.2, 10.9), ("no, no, no, no", 10.9, 11.9),
                   ("rematch!", 11.9, 12.9)])]),
    (("0145", (0.9, 3.5), (8.1, 11.5), [("no, no", 10.0, 11.4)], "B"),
     [(17.0, 20.2, [("how did you do it?", 17.3, 18.4), ("I think you're stealing", 18.45, 19.6), ("no.", 19.65, 20.2)]),
      (19.5, 23.0, [("no.", 19.65, 20.6), ("I'm not playing anymore", 20.8, 21.9), ("I'm not.", 21.9, 23.0)])]),
]


# ---------------- текст ----------------
@functools.lru_cache(maxsize=None)
def font(px: int):
    return R._load_font(px)


def tw(s: str, px: int) -> float:
    return A._line_width_mixed(s, font(px), px, 0)


def wrap_bal(text: str, px: int, maxw: float) -> list[str]:
    def wrap(mw):
        out, cur = [], ""
        for w in text.split():
            c = (cur + " " + w).strip()
            if cur and tw(c, px) > mw:
                out.append(cur)
                cur = w
            else:
                cur = c
        return out + ([cur] if cur else [])
    n = len(wrap(maxw))
    lo, hi = maxw * 0.5, maxw
    for _ in range(14):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if len(wrap(mid)) <= n else (mid, hi)
    return wrap(hi)


_LOCK = threading.RLock()


def locked(fn):
    @functools.wraps(fn)
    def w(*a, **k):
        with _LOCK:                                       # слои рисуются по одному (потоки сборки делят кэш)
            return fn(*a, **k)
    return w


def save_layer(img: Image.Image, key: str) -> tuple[Path, int, int]:
    """PNG слоя во весь кадр → обрезка по содержимому; проверка безопасной зоны. Имя по содержимому."""
    png = LAY / f"{key}.png"
    meta = png.with_suffix(".json")
    if png.exists() and meta.exists():
        m = json.loads(meta.read_text())
        return png, m["x"], m["y"]
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad} — {key}")
    LAY.mkdir(parents=True, exist_ok=True)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_suffix(f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        meta.write_text(json.dumps(dict(x=x0, y=y0)))
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


def _key(*a) -> str:
    return hashlib.md5("|".join(map(str, a)).encode()).hexdigest()[:12]


@locked
def hook_layer(k: int, y_top: int) -> tuple[Path, int, int]:
    """TikTok classic: чёрный текст на белых плашках строк, перенос — HOOK_LINES."""
    key = "h_" + _key(HOOKS[k], y_top, "v1")
    if (LAY / f"{key}.png").exists():
        return save_layer(None, key)  # type: ignore[arg-type]
    lines = HOOK_LINES[k]
    px = next(p for p in range(54, 33, -1)
              if max(tw(ln, p) for ln in lines) <= TEXT_X1 - TEXT_X0 - 2 * round(p * 0.40)
              and round(p * 1.30) * len(lines) <= 380)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh, padx, pady, r = round(px * 1.30), round(px * 0.40), round(px * 0.17), round(px * 0.42)
    y, rects = y_top + pady, []
    for ln in lines:
        w = tw(ln, px)
        x0 = (W - w) / 2
        rects.append((x0 - padx, y - pady, x0 + w + padx, y + lh + pady, x0, ln, y))
        y += lh
    for x0, y0, x1, y1, *_ in rects:
        d.rounded_rectangle((round(x0), round(y0), round(x1), round(y1)), radius=r, fill=(255, 255, 255, 255))
    f = font(px)
    for *_, tx, ln, ty in rects:
        d.text((tx, ty + round(px * 0.08) + f.getmetrics()[0]), ln, font=f, anchor="ls", fill=(0, 0, 0, 255))
    return save_layer(img, key)


@locked
def sub_layer(text: str, cy: int, px: int = 62) -> tuple[Path, int, int]:
    """Субтитры как у клиента: жёлтый текст с чёрной обводкой и мягкой тенью, по центру."""
    key = "s_" + _key(text, cy, px, "v2")
    if (LAY / f"{key}.png").exists():
        return save_layer(None, key)  # type: ignore[arg-type]
    f = font(px)
    lines = wrap_bal(text, px, 760)
    lh = round(px * 1.18)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    y = cy - lh * len(lines) // 2
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds, d = ImageDraw.Draw(sh), ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        x = (W - tw(ln, px)) / 2
        base = y + i * lh + f.getmetrics()[0]
        ds.text((x + 3, base + 5), ln, font=f, anchor="ls", fill=(0, 0, 0, 150), stroke_width=8, stroke_fill=(0, 0, 0, 150))
        d.text((x, base), ln, font=f, anchor="ls", fill=(255, 228, 20, 255), stroke_width=7, stroke_fill=(0, 0, 0, 255))
    sh = sh.filter(ImageFilter.GaussianBlur(6))
    sh.alpha_composite(img)
    return save_layer(sh, key)


@locked
def score_layer(text: str, cy: int, px: int = 50) -> tuple[Path, int, int]:
    key = "c_" + _key(text, cy, px, "v1")
    if (LAY / f"{key}.png").exists():
        return save_layer(None, key)  # type: ignore[arg-type]
    f = font(px)
    w = tw(text, px)
    padx, h = round(px * 0.45), round(px * 1.35)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, y0 = (W - w) / 2 - padx, cy - h // 2
    d.rounded_rectangle((round(x0), y0, round(x0 + w + 2 * padx), y0 + h), radius=round(px * 0.30), fill=(255, 255, 255, 255))
    d.text((W / 2, cy + round(px * 0.04)), text, font=f, anchor="mm", fill=(0, 0, 0, 255))
    return save_layer(img, key)


@locked
def winbox_layer(title: str, cy: int) -> tuple[Path, int, int]:
    """Рамка ответа как у клиента: «You got it! The song was:» + песня, белый текст, золотая рамка."""
    key = "w_" + _key(title, cy, "v2")
    if (LAY / f"{key}.png").exists():
        return save_layer(None, key)  # type: ignore[arg-type]
    px1, px2 = 48, 48
    parts = [x.strip() for x in title.split(" - ", 1)] if " - " in title else [title]
    t_lines = [ln for part in parts for ln in wrap_bal(part, px2, 700)]     # исполнитель / песня — по строкам
    lines = [("You got it! The song was:", px1)] + [(ln, px2) for ln in t_lines]
    lh = [round(p * 1.25) for _, p in lines]
    bw = max(tw(t, p) for t, p in lines) + 64
    bh = sum(lh) + 44
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x0, y0 = round((W - bw) / 2), cy - bh // 2
    d.rounded_rectangle((x0, y0, x0 + round(bw), y0 + bh), radius=26, fill=(12, 20, 52, 238), outline=(246, 196, 48, 255), width=6)
    y = y0 + 22
    for (t, p), h in zip(lines, lh):
        d.text((W / 2, y + h / 2), t, font=font(p), anchor="mm", fill=(255, 255, 255, 255))
        y += h
    return save_layer(img, key)


# ---------------- раунды-победы ----------------
BANNED = re.compile(r"queen|michael jackson|jackson 5|disney|frozen|halloween|bohemian|billie jean|thriller|beat it", re.I)


@functools.lru_cache(maxsize=None)
def orig() -> dict:
    """Оригинал песни для «You got it!» (fetch_2126_orig.py): превью 30 с + место строки с названием (припев)."""
    return json.loads((D26 / "orig.json").read_text(encoding="utf-8"))


def song_at(title: str, need: float) -> tuple[str, float]:
    """Файл оригинала и откуда играть: за 0,5 с до строки с названием, иначе самый громкий кусок (припев)."""
    o = orig()[title]
    if o["hook"] is not None:
        st = o["hook"] - 0.5
    else:
        lo = o["loud"]
        st = float(max(range(len(lo) - 2), key=lambda i: sum(lo[i:i + 3])))
    return str(ROOT / o["file"]), round(max(0.0, min(st, o["dur"] - need - 0.2)), 2)


def wins() -> list[dict]:
    ww = json.loads((D26 / "wins.json").read_text(encoding="utf-8"))
    tt = json.loads((D26 / "titles.json").read_text(encoding="utf-8")) if (D26 / "titles.json").exists() else {}
    runs = {}
    for f in (D25 / "rounds").glob("*.json"):
        for r in json.loads(f.read_text(encoding="utf-8")):
            runs[(r["clip"], r["t0"])] = r["run"]
    out = []
    for w in ww:
        w = dict(w, run=runs.get((w["clip"], w["t0"]), 0.0))
        t = tt.get(f"{w['clip']}@{w['t_win']}", "")
        if w["banned"] or not t or BANNED.search(t) or w["clean"] < 3.0 or w["run"] < 6.0:
            continue
        if t not in orig():                               # без оригинала (саундтреки игр) — не берём
            continue
        out.append(dict(w, title=t))
    return out


def ocr_lines(ocr, img: np.ndarray) -> list[str]:
    res = ocr.readtext(img, detail=1, paragraph=False)
    items = sorted(((sum(p[1] for p in b) / 4, min(p[0] for p in b), t) for b, t, _ in res))
    lines: list[list] = []
    for cy, x, t in items:
        if lines and abs(lines[-1][0] - cy) < 14:
            lines[-1][1].append((x, t))
        else:
            lines.append([cy, [(x, t)]])
    return [" ".join(t for _, t in sorted(ws)) for _, ws in lines]


def make_titles() -> None:
    """Название песни с экрана победы: строки после «The song was:» (до значков/кнопок)."""
    import easyocr
    ocr = easyocr.Reader(["en"], gpu=True, verbose=False)
    ww = json.loads((D26 / "wins.json").read_text(encoding="utf-8"))
    dst = D26 / "titles.json"
    tt = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else {}
    for w in ww:
        key = f"{w['clip']}@{w['t_win']}"
        if key in tt:
            continue
        title = ""
        for dt in (0.15, 0.45, 0.8):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{w['t_win'] + dt:.2f}", "-i", str(PX / "game" / f"{w['clip']}.mp4"),
                                  "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            if len(raw) != GW * GH * 3:
                continue
            lines = ocr_lines(ocr, np.frombuffer(raw, np.uint8).reshape(GH, GW, 3)[1250:1850])
            for i, ln in enumerate(lines):
                if "song was" in ln.lower():
                    tail = [ln.split(":", 1)[1].strip()] if ":" in ln else []
                    for nx in lines[i + 1:i + 3]:
                        if re.search(r"top wrong|guesses|view", nx, re.I) or len(nx) < 3:
                            break
                        tail.append(nx)
                    title = " ".join(x for x in tail if x).strip()
                    break
            if title:
                break
        tt[key] = title
        print(f"{key:18s} {title}", flush=True)
    dst.write_text(json.dumps(tt, ensure_ascii=False, indent=1), encoding="utf-8")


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
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


@functools.lru_cache(maxsize=None)
def gain(path: str, ss: float, dur: float, target: float) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur:.3f}", "-i", path,
                          "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.float32) / 32768
    return float(np.clip(target - lufs(a), -12, 18))


# ---------------- план ----------------
def plan(seed: int = 2126) -> list[dict]:
    rng = random.Random(seed + (1000 if TOPUP else 0))
    ww = wins()
    assert len(ww) >= 6, f"мало раундов-побед: {len(ww)}"
    drums = [w for w in ww if re.fullmatch(r"1\s*Drums", w["row1"].strip(), re.I)]
    rows, rq, rqd = [], [], []
    for plat in ("TT", "YT", "IG"):
        hooks = []
        while len(hooks) < COUNTS[plat]:
            hk = list(range(len(HOOKS)))
            rng.shuffle(hk)
            hooks += hk
        for n in range(COUNTS[plat]):
            k = hooks[n]
            his = k in HIS_POV
            words = len(HOOKS[k].split())
            I = round(min(5.4, max(4.0, 0.7 + words / 4.2)) * FPS) / FPS
            intro = rng.choice(INTRO_SILENT if his else INTRO)
            final, ends = rng.choice(FINALS)
            es, ee, esubs = rng.choice(ends)
            mid_b = rng.choice([tk for tk in TAKES_B if tk[0] != final[0]])
            takes = [mid_b, rng.choice(TAKES_G)]
            rng.shuffle(takes)
            takes.append(final)                                   # парень 2 : она 1 — финал: реакция проигравшей
            rnds, used = [], set()
            for ti, tk in enumerate(takes):
                clip, (la, lb), (wa, wb), wsubs, who = tk
                # барабаны раунда 1 — с первого кадра немого вступления / сразу после её фразы (без тишины)
                pre = 0.0
                if ti == 0:
                    pre = I if not intro[3] else round(max(0.0, I - (intro[3][-1][2] - intro[1]) - 0.1) * FPS) / FPS
                    pre = pre if pre >= 0.3 else 0.0
                L = round(min(lb - la, rng.choice([2.4, 2.6, 2.8, 3.0])) * FPS) / FPS
                R = round((wb - wa) * FPS) / FPS
                src = rqd if (k == 0 and drums) else rq
                if not src:
                    src.extend(drums if (k == 0 and drums) else ww)
                    rng.shuffle(src)
                # YouTube: без оригинала — партии игры звучат и на ответе, и под финалом (нужен длинный кусок записи)
                tail = (R + ((ee - es) if ti == 2 else 0.25)) if plat == "YT" else 0.0
                pool = [j for j, g in enumerate(src) if g["run"] >= pre + L + tail + 0.3 and g["clean"] >= pre + L + 0.1
                        and (g["clip"], g["t0"]) not in used]
                if pool:
                    g = src.pop(pool[-1])
                else:
                    g = max((g for g in ww if (g["clip"], g["t0"]) not in used and g["clean"] >= pre + L + 0.1),
                            key=lambda g: (g["run"] >= pre + L + tail + 0.3, rng.random()))
                used.add((g["clip"], g["t0"]))
                goff = round(rng.uniform(0.0, max(0.0, min(0.6, g["clean"] - pre - L - 0.1, g["run"] - pre - L - tail - 0.3))), 2)
                rnds.append(dict(who=who, clip=clip, ls=round(lb - L, 3), L=L, ws=wa, R=R, wsubs=wsubs,
                                 gclip=g["clip"], gt=round(g["t0"] + goff + pre, 2), pre=pre, gwin=g["t_win"], title=g["title"]))
            other = rng.choice(["gf", "her"]) if his else rng.choice(["bf", "bf", "him"])
            E = round((ee - es) * FPS) / FPS
            rows.append(dict(plat=plat, n=n, k=k, his=his, other=other, I=I, iclip=intro[0], is_=intro[1], isubs=intro[3],
                             iz=rng.choice([1.04, 1.08, 1.12]), ix=rng.random(), rounds=rnds,
                             tz=rng.choice([1.0, 1.08]), tx=rng.random(), tyf=rng.random(), zg=rng.choice([1.0, 1.05]),
                             eclip=final[0], es=es, E=E, esubs=esubs, ez=rng.choice([1.0, 1.06]), ex=rng.random(),
                             mir=rng.random() < 0.5, bri=round(rng.uniform(-0.02, 0.025), 3), sat=round(rng.uniform(0.96, 1.08), 3),
                             ty=rng.choice([226, 250]), btw_r=rng.choice([1, 2])))
    return rows


def out_path(v: dict) -> Path:
    if TOPUP:
        na = v["n"] + BASE[v["plat"]]
        return ROOT / "output" / topup_folder(v["plat"], na) / f"2126_bandle_{v['plat'].lower()}_{na + 1:03d}_1.mp4"
    return ROOT / "output" / FOLDER[v["plat"]] / f"2126_bandle_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def fr(t: float) -> int:
    return int(round(t * FPS))


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    ins: list[str] = []
    vf: list[str] = []
    segs: list[str] = []
    apieces: list[tuple] = []            # (вход, начало во входе, длительность, позиция, усиление дБ, затухание в конце)
    ovs: list[tuple] = []                # (png, x, y, t0, t1)
    cuts: list[float] = []
    n_in = [0]
    hf = ",hflip" if v["mir"] else ""
    eq = f"eq=brightness={v['bri']}:saturation={v['sat']}"

    def add_in(args: list[str]) -> int:
        ins.extend(args)
        n_in[0] += 1
        return n_in[0] - 1

    def face_in(clip: str, ss: float, dur: float, z: float, fx: float, fy: float, oh: int) -> int:
        """Кроп-зум пары в распаковщике: oh=1920 — весь экран, oh=960 — верхняя половина (окно 9:8)."""
        fw = G._even(W / z)
        fh = G._even(fw * oh / W)
        x0 = G._even((W - fw) * fx)
        if oh == H:
            y0 = G._even((H - fh) * 0.0)                   # сверху: лица ниже хука
        else:
            ylo, yhi = (140, 260) if z == 1.0 else (200, 330)
            y0 = G._even(min(H - fh, ylo + (yhi - ylo) * fy))
        p = PX / "marinna" / CLIP.format(clip)
        return add_in(["-c:v", "h264_cuvid", "-surfaces", "5", "-crop", f"{y0}x{H - y0 - fh}x{x0}x{W - x0 - fw}",
                       "-resize", f"{W}x{oh}", "-ss", f"{ss:.3f}", "-t", f"{dur + 0.4:.2f}", "-i", str(p)])

    def game_in(clip: str, ss: float, dur: float, zg: float) -> int:
        cw, ch = G._even(GW / zg), G._even(HALF / zg)
        x0, y0 = G._even((GW - cw) / 2), G._even(G_Y0 + (HALF - ch) * 0.35)
        p = PX / "game" / f"{clip}.mp4"
        return add_in(["-c:v", "h264_cuvid", "-surfaces", "5", "-crop", f"{y0}x{GH - y0 - ch}x{x0}x{GW - x0 - cw}",
                       "-resize", f"{W}x{HALF}", "-ss", f"{ss:.3f}", "-t", f"{dur + 0.4:.2f}", "-i", str(p)])

    def vprep(i: int, n: int, face: bool, blur: bool = False) -> str:
        lab = f"p{len(vf)}"
        extra = (hf + "," + eq) if face else (",gblur=sigma=18" if blur else "")
        vf.append(f"[{i}:v]settb=1/{FPS},setpts=N,setsar=1{extra},format=yuv420p,"
                  f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={n},setpts=PTS-STARTPTS[{lab}]")
        return lab

    t = 0.0
    me_s, ot_s = 0, 0
    lab_other = v["other"]

    def score_txt() -> str:
        return f"{lab_other} {ot_s} : me {me_s}"

    # 1) вступление
    nI = fr(v["I"])
    fi = face_in(v["iclip"], v["is_"], v["I"], v["iz"], v["ix"], 0, H)
    segs.append(vprep(fi, nI, True))
    vg = gain(str(PX / "marinna" / CLIP.format(v["iclip"])), v["is_"], v["I"], -15.0 if v["isubs"] else -24.0)
    apieces.append((fi, 0.0, v["I"], 0.0, vg, 0.05))
    ph, hx, hy = hook_layer(v["k"], v["ty"])
    ovs.append((ph, hx, hy, 0.0, v["I"]))
    for txt, a, b in v["isubs"]:
        a2, b2 = max(0.0, a - v["is_"]), min(v["I"], b - v["is_"])
        if b2 - a2 > 0.2:
            ovs.append((*sub_layer(txt, 1240), a2, b2))
    t = nI / FPS
    # 2) раунды
    for ri, r in enumerate(v["rounds"]):
        cuts.append(t)
        nL, nR = fr(r["L"]), fr(r["R"])
        # один дубль пары: слушают (пара сверху, ряды игры снизу, играет музыка) → угадал: музыка обрывается,
        # игра — экран ответа (размыт) + рамка с песней, реакция того же дубля
        fp = str(PX / "marinna" / CLIP.format(r["clip"]))
        fa = face_in(r["clip"], r["ls"], r["L"], v["tz"], v["tx"], v["tyf"], HALF)
        fw_ = face_in(r["clip"], r["ws"], r["R"], v["tz"], v["tx"], v["tyf"], HALF)
        ga = game_in(r["gclip"], r["gt"], r["L"], v["zg"])
        gw_ = game_in(r["gclip"], r["gwin"] - 0.05, r["R"], v["zg"])
        a_, b_ = vprep(fa, nL, True), vprep(ga, nL, False)
        vf.append(f"[{a_}][{b_}]vstack=2[q{ri}l]")
        a_, b_ = vprep(fw_, nR, True), vprep(gw_, nR, False, blur=True)
        vf.append(f"[{a_}][{b_}]vstack=2[q{ri}w]")
        vf.append(f"[q{ri}l][q{ri}w]concat=n=2:v=1:a=0[q{ri}]")
        segs.append(f"q{ri}")
        fgain = gain(fp, r["ws"], r["R"], -15.0)                               # один уровень на весь дубль
        # музыка игры: с барабанов раунда (у раунда 1 — ещё под вступлением); TT/IG — только пока слушают,
        # YouTube — и под ответом, и под финалом (оригинал песни на YouTube не включаем, юзер 09.12)
        last = ri == len(v["rounds"]) - 1
        yt = v["plat"] == "YT"
        gp = str(PX / "game" / f"{r['gclip']}.mp4")
        pre = r.get("pre", 0.0)
        main = pre + nL / FPS + (nR / FPS + (0.0 if last else 0.25) if yt else 0.0)
        tot = main + (v["E"] if (yt and last) else 0.0)
        ain = add_in(["-vn", "-ss", f"{r['gt'] - pre:.3f}", "-t", f"{tot + 0.5:.2f}", "-i", gp])
        gg = gain(gp, r["gt"] - pre, pre + r["L"], -14.0)
        apieces.append((ain, 0.0, main, t - pre, gg, 0.0 if (yt and last) else (0.25 if yt else 0.04)))
        if yt and last:
            apieces.append((ain, main, v["E"], t - pre + main, gg - 7.0, 0.9))
        apieces.append((fa, 0.0, nL / FPS, t, fgain, 0.0))
        apieces.append((fw_, 0.0, nR / FPS, t + nL / FPS, fgain + 0.5, 0.05))
        # угадали → барабаны обрываются, играет оригинал песни; в последнем раунде — дальше под финалом (тише)
        last = ri == len(v["rounds"]) - 1
        sd = nR / FPS + (v["E"] if last else 0.25)
        sp, ss_ = song_at(r["title"], sd) if not yt else ("", 0.0)
        if yt:
            pass
        elif last:
            si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
            sg = gain(sp, ss_, nR / FPS, -16.5)
            apieces.append((si, 0.0, nR / FPS, t + nL / FPS, sg, 0.0))
            ui = add_in(["-vn", "-ss", f"{ss_ + nR / FPS:.3f}", "-t", f"{v['E'] + 0.5:.2f}", "-i", sp])
            apieces.append((ui, 0.0, v["E"], t + (nL + nR) / FPS, sg - 7.0, 0.9))
        else:
            si = add_in(["-vn", "-ss", f"{ss_:.3f}", "-t", f"{sd + 0.5:.2f}", "-i", sp])
            sg = gain(sp, ss_, nR / FPS, -16.5)
            apieces.append((si, 0.0, sd, t + nL / FPS, sg, 0.25))
        if ri + 1 == v["btw_r"]:
            ovs.append((*sub_layer(BTW, 846, 52), t + 0.3, t + nL / FPS))
        ovs.append((*score_layer(score_txt(), HALF), t, t + nL / FPS))
        t += nL / FPS
        if r["who"] == "B":
            if v["his"]:
                me_s += 1
            else:
                ot_s += 1
        else:
            if v["his"]:
                ot_s += 1
            else:
                me_s += 1
        ovs.append((*winbox_layer(r["title"], 1240), t, t + nR / FPS))
        ovs.append((*score_layer(score_txt(), HALF), t, t + nR / FPS))
        for txt, a, b in r["wsubs"]:
            a2, b2 = max(0.0, a - r["ws"]), min(r["R"], b - r["ws"])
            if b2 - a2 > 0.25:
                ovs.append((*sub_layer(txt, 846), t + a2, t + b2))
        t += nR / FPS
    # 3) финал: реакция проигравшей на весь экран, итоговый счёт (продолжение дубля — без размытия)
    nE = fr(v["E"])
    fe = face_in(v["eclip"], v["es"], v["E"], v["ez"], v["ex"], 0, H)            # тот же дубль, что последний раунд
    segs.append(vprep(fe, nE, True))
    apieces.append((fe, 0.0, v["E"], t, gain(str(PX / "marinna" / CLIP.format(v["eclip"])), v["es"], v["E"], -14.5), 0.25))
    for txt, a, b in v["esubs"]:
        a2, b2 = max(0.0, a - v["es"]), min(v["E"], b - v["es"])
        if b2 - a2 > 0.2:
            ovs.append((*sub_layer(txt, 1200), t + a2, t + b2))
    ovs.append((*score_layer(score_txt(), 1350), t, t + nE / FPS))
    t += nE / FPS
    NF = nI + sum(fr(r["L"]) + fr(r["R"]) for r in v["rounds"]) + nE
    DUR = NF / FPS
    # граф
    k0 = n_in[0]
    for p, *_ in ovs:
        ins.extend(["-i", str(p)])
    blur_en = "+".join(f"between(t,{c - 0.12:.3f},{c + 0.18:.3f})" for c in cuts)
    vf.append("".join(f"[{s}]" for s in segs) + f"concat=n={len(segs)}:v=1:a=0,settb=1/{FPS},setpts=N,"
              f"gblur=sigma=26:steps=2:enable='{blur_en}'[b0]")
    cur = "b0"
    for j, (p, x, y, a, b) in enumerate(ovs):
        vf.append(f"[{cur}][{k0 + j}:v]overlay={x}:{y}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[o{j}]")
        cur = f"o{j}"
    vf.append(f"[{cur}]format=yuv420p[v]")
    am, uses, k_use = [], {}, {}
    for i, *_ in apieces:
        uses[i] = uses.get(i, 0) + 1
    for i, n in uses.items():
        if n > 1:
            vf.append(f"[{i}:a]asplit={n}" + "".join(f"[s{i}_{u}]" for u in range(n)))
    for j, (i, s0, d, pos, gdb, fo) in enumerate(apieces):
        ms = int(round(pos * 1000))
        if uses[i] > 1:
            src = f"[s{i}_{k_use.get(i, 0)}]"
            k_use[i] = k_use.get(i, 0) + 1
        else:
            src = f"[{i}:a]"
        vf.append(f"{src}atrim={s0:.3f}:{s0 + d:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
                  f"volume={gdb:.2f}dB,afade=t=in:d={0.03 if s0 == 0 else 0.005},afade=t=out:st={max(0.0, d - max(fo, 0.005)):.3f}:d={max(fo, 0.005):.3f},"
                  f"adelay={ms}|{ms}[a{j}]")
        am.append(f"[a{j}]")
    vf.append("".join(am) + f"amix=inputs={len(am)}:normalize=0:dropout_transition=0,atrim=0:{DUR:.3f},"
              f"afade=t=out:st={DUR - 0.2:.3f}:d=0.2,alimiter=limit=0.84:level=0,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(vf), "-map", "[v]", "-map", "[aud]",
           "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        rr = subprocess.run(cmd, capture_output=True, text=True)
        err = rr.stderr[-600:]
        if rr.returncode == 0 and nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


def sheet(files: list[Path], dest: Path, n: int = 10) -> None:
    rows = []
    for f in files:
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                 capture_output=True, text=True).stdout or 0)
        rows.append((f, [round(d * (i + 0.5) / n, 2) for i in range(n)]))
    ins, fl = [], []
    for f, ts in rows:
        for tt in ts:
            ins += ["-ss", str(tt), "-i", str(f)]
            fl.append(f"[{len(fl)}:v]scale=162:288[x{len(fl)}]")
    lay = "|".join(f"{(i % n) * 162}_{(i // n) * 288}" for i in range(len(fl)))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(len(fl))) + f"xstack=inputs={len(fl)}:layout={lay}:fill=black",
                    "-frames:v", "1", str(dest)], check=True)


def test(n: int = 6) -> int:
    rows = plan()
    pick, seen = [], set()
    for v in rows:                                        # все 6 хуков, разные финалы
        if v["k"] in seen:
            continue
        pick.append(v)
        seen.add(v["k"])
        if len(pick) == n:
            break
    yk = set()
    for v in rows:                                        # + 3 ролика YouTube (без оригинала песни)
        if v["plat"] == "YT" and v["k"] not in yk and v["k"] in (0, 1, 3):
            pick.append(v)
            yk.add(v["k"])
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.mp4"):
        old.unlink()
    jobs = [(v, out / f"2126_t{i + 1}_hook{v['k']}_{v['plat'].lower()}.mp4") for i, v in enumerate(pick)]
    t0 = time.time()
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    print(f"{len(jobs)} тестов за {time.time() - t0:.1f} с")
    sheet([d for _, d in jobs], out / "test_sheet.jpg")
    for v, d in jobs:
        print(d.name, f"{nframes(d) / FPS:.1f} с", "| песни:", " / ".join(r["title"] for r in v["rounds"]),
              "| bad:", G.bad_frames(d))
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / ("claims_2171" if TOPUP else "claims"))
    prog = Progress("build_2126_bandle.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
            bad = G.bad_frames(dest)
            if bad:
                dest.unlink(missing_ok=True)
                raise RuntimeError(f"плохие кадры {bad[:8]}")
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2126 Bandle: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--titles", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--topup", action="store_true")
    a = ap.parse_args()
    if a.titles:
        make_titles()
        return 0
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
